"""Prepare and serve an ordinary APK through AutoKit, without an MTP transfer."""
import argparse
from datetime import datetime
import hashlib
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from apk_info import inspect_apk, validate_for_icc
from dns_responder import Resolver, DNSServer, DNSLogger, HOST


ROOT = Path(__file__).resolve().parent
NOVA_BASE = "https://hardware.oceanlive.org"
MAX_APK = 1024 * 1024 * 1024
USER_AGENT = "OceanLive-AutoKit-Helper/1.0"
NO_PROXY = build_opener(ProxyHandler({}))


def fetch_nova(channel="stable"):
    url = NOVA_BASE + "/api/updates?" + urlencode({"target": "app-icc", "have": 0, "channel": channel})
    with NO_PROXY.open(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Nova release metadata is unexpectedly large")
    metadata = json.loads(raw)
    release = metadata.get("update") if isinstance(metadata, dict) else None
    if not isinstance(release, dict) or release.get("target") != "app-icc":
        raise ValueError("No Nova ICC APK is published on that channel")
    digest = str(release.get("sha256", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Nova release is missing a SHA-256 checksum")
    try:
        size = int(release["size"])
    except (ValueError, TypeError):
        raise ValueError("Invalid Nova release size")
    if not 0 < size <= MAX_APK:
        raise ValueError("Invalid Nova release size")
    url = urljoin(NOVA_BASE, release["url"])
    if urlsplit(url).scheme != "https":
        raise ValueError("Nova release download must use HTTPS")
    return url, digest, size


def prepare_apk(destination, source=None, url=None, expected_sha=None, expected_size=None):
    """Copy/download an immutable serving copy; never rewrite the selected APK."""
    if expected_sha and not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha):
        raise ValueError("Expected SHA-256 must contain exactly 64 hexadecimal characters")
    if url:
        if urlsplit(url).scheme not in {"http", "https"}:
            raise ValueError("APK URL must use HTTP or HTTPS")
        stream = NO_PROXY.open(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60)
    else:
        stream = Path(source).expanduser().open("rb")
    sha, md5, count = hashlib.sha256(), hashlib.md5(), 0
    with stream, Path(destination).open("wb") as output:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            count += len(chunk)
            if count > MAX_APK:
                raise ValueError("APK exceeds the helper's 1 GiB limit")
            output.write(chunk)
            sha.update(chunk)
            md5.update(chunk)
    if expected_size is not None and count != expected_size:
        raise ValueError("APK download size does not match the release metadata")
    if expected_sha and sha.hexdigest() != expected_sha.lower():
        raise ValueError("APK SHA-256 does not match; no update will be offered")
    info = inspect_apk(destination)
    validate_for_icc(info)
    return info, sha.hexdigest(), md5.hexdigest(), count


def offer_version(client_version, today=None):
    candidate = today or datetime.now().strftime("%Y.%m.%d.9999")
    client = client_version if re.fullmatch(r"[0-9A-Za-z._-]{1,96}", client_version or "") else ""
    return client + ".local" if client >= candidate else candidate


class Session:
    def __init__(self, apk, info, sha256, md5, size, car_ips, mode):
        self.apk, self.info, self.sha256, self.md5, self.size = Path(apk), info, sha256, md5, size
        self.car_ips, self.mode = set(car_ips), mode
        self.autodiscover = mode == "proxy" and not car_ips
        self.addresses = []
        self.port = None
        self.lock, self.events = threading.Lock(), []
        self.clients = {ip: "Waiting for AutoKit" for ip in car_ips}

    def allows(self, ip, claim=False):
        with self.lock:
            if ip in self.car_ips:
                return True
            if not self.autodiscover or self.car_ips:
                return False
            try:
                address = ipaddress.IPv4Address(ip)
                if not address.is_private or address.is_multicast or address.is_unspecified:
                    return False
            except ValueError:
                return False
            if claim:
                self.car_ips.add(ip)
                self.clients = {ip: "AutoKit connected"}
            return True

    def event(self, ip, stage, message):
        item = {"time": datetime.now().isoformat(timespec="seconds"), "client": ip,
                "stage": stage, "message": message}
        with self.lock:
            self.events.append(item)
            self.events = self.events[-100:]
            self.clients[ip] = message
        print("%s %s: %s" % (item["time"], ip, message), flush=True)

    def snapshot(self):
        with self.lock:
            return {"package": self.info.package, "apk_version": self.info.version_name,
                    "sha256": self.sha256, "bytes": self.size, "mode": self.mode,
                    "clients": dict(self.clients), "events": list(self.events),
                    "waiting_for_autokit": not bool(self.car_ips), "proxy_addresses": self.addresses,
                    "port": self.port,
                    "installation_confirmed": False}


class InstallerHandler(BaseHTTPRequestHandler):
    @property
    def session(self):
        return self.server.session

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, *_):
        # No request bodies, authorization headers, URL queries or proxy destinations in logs.
        pass

    def reply(self, code, body, content_type="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        return self.session.allows(self.client_address[0])

    def is_update(self):
        parsed = urlsplit(self.path)
        host = parsed.hostname or self.headers.get("Host", "").split(":")[0]
        return host.lower() == HOST

    def do_GET(self):
        if self.is_update():
            self.reply(404, b'{"error":"Unsupported update endpoint"}')
            return
        parsed = urlsplit(self.path)
        local_hosts = {self.server.server_address[0], "localhost", "127.0.0.1"}.union(self.session.addresses)
        local = parsed.hostname in local_hosts and parsed.port == self.server.server_address[1]
        if parsed.scheme and not local:
            self.forward()
            return
        if parsed.path == "/status":
            self.reply(200, json.dumps(self.session.snapshot()).encode())
        elif parsed.path == "/":
            package = html.escape(self.session.info.package)
            if self.session.mode == "dns":
                network_help = "Configure DNS on the router or hotspot that supplies the car's network. No proxy or DNS controls on the car are required. The car must acquire the new DHCP DNS setting before its update check reaches this laptop."
                network_script = "'On the router/hotspot LAN or DHCP settings, set the car’s DNS server to '+s.proxy_addresses.join(' or ')+'. Keep the helper running. Do not change the router’s WAN/upstream DNS to this laptop.'"
                cleanup = "Restore the router/hotspot's previous DHCP DNS before closing the helper."
            else:
                network_help = "This is proxy mode and requires Manual proxy controls on the car. If those controls are unavailable, stop this helper and open Install-Nova-DNS.command (Mac) or Install-Nova-DNS.cmd (Windows), then configure the router/hotspot DNS. Sharing Wi-Fi alone does not redirect the update check."
                network_script = "'Only if the car exposes Manual proxy: use host '+s.proxy_addresses.join(' or ')+', port '+s.port+'. Otherwise restart with the DNS launcher and configure the network side instead.'"
                cleanup = "If you set a car proxy, restore it to None before closing the helper."
            page = """<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Ocean Live APK installer</title><style>body{font:17px system-ui;max-width:850px;margin:40px auto;padding:0 20px;background:#10202c;color:#ecf5ff}pre{white-space:pre-wrap;background:#193244;padding:20px;border-radius:12px}h1{font-size:30px}</style>
<h1>Ocean Live APK installer</h1><p>Ready to install <strong>""" + package + """</strong></p>
<h2>1. Network setup — on the router or laptop</h2>
<p>The car and laptop must share a reachable network. A hotspot alone does not redirect update requests.</p>
<p>""" + html.escape(network_help) + """</p><pre id="network">Loading connection details…</pre>
<h2>2. Start installation — in AutoKit on the car</h2>
<p>Open <strong>AutoKit → Settings → Recheck updates</strong>. Choose the local app offer, then confirm <strong>Install → Open</strong> on Android's installer.</p>
<p>The button on the car starts the app update check. This laptop webpage shows connection details and progress; it does not install Nova by itself.</p>
<p>""" + html.escape(cleanup) + """</p><pre id="status">Waiting for AutoKit…</pre>
<script>async function poll(){try{let s=await(await fetch('/status')).json();document.getElementById('network').textContent=""" + network_script + """;document.getElementById('status').textContent=(s.waiting_for_autokit?'Waiting for AutoKit to connect…\\n':'')+Object.entries(s.clients).map(([ip,v])=>ip+': '+v).join('\\n')+'\\n\\n'+s.events.map(e=>e.time+' '+e.message).join('\\n')+'\\n\\nAPK version: '+s.apk_version+' · '+(s.bytes/1048576).toFixed(1)+' MB'}catch(e){document.getElementById('status').textContent='Helper is no longer reachable.'}}poll();setInterval(poll,2000)</script></html>"""
            self.reply(200, page.encode(), "text/html; charset=utf-8")
        else:
            self.reply(404, b'{"error":"Not found"}')

    def do_POST(self):
        if not self.allowed():
            self.reply(403, b'{"error":"This client is not selected"}')
            return
        if not self.is_update():
            self.forward()
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 65536:
                raise ValueError()
        except ValueError:
            self.reply(400, b'{"error":"Invalid request size"}')
            return
        try:
            form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"), max_num_fields=100)
        except ValueError:
            self.reply(400, b'{"error":"Too many form fields"}')
            return
        path, ip = urlsplit(self.path).path, self.client_address[0]
        if path == "/a/upgrade/checkApp":
            if not self.session.allows(ip, claim=True):
                self.reply(403, b'{"error":"Another AutoKit client already connected"}')
                return
            version = offer_version(form.get("ver", [""])[0])
            info = self.session.info
            metadata = {"token": "local-apk-install", "ver": version, "id": self.session.md5,
                        "size": str(self.session.size), "forced": 0, "cku": 1,
                        "notes": "LOCAL APP INSTALL: %s %s. Confirm this separate app on the Android installer." % (info.package, info.version_name)}
            self.session.event(ip, "offered", "AutoKit checked; offering %s" % info.package)
            self.reply(200, json.dumps(metadata).encode())
        elif path == "/a/upgrade/down":
            if form.get("id", [self.session.md5])[0].lower() != self.session.md5:
                self.reply(400, b'{"error":"File ID does not match this APK"}')
                return
            self.session.event(ip, "downloading", "Sending APK to AutoKit")
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(self.session.size))
            self.end_headers()
            try:
                with self.session.apk.open("rb") as source:
                    shutil.copyfileobj(source, self.wfile, 256 * 1024)
                self.wfile.flush()
                self.session.event(ip, "downloaded", "APK sent. Confirm Install/Open on the car; installation is not remotely confirmed")
            except (OSError, TimeoutError):
                self.session.event(ip, "interrupted", "APK transfer interrupted; check the car and retry")
        else:
            # No dongle firmware or Fisker firmware delivery.
            self.reply(404, b'{"error":"Unsupported update endpoint"}')

    def forward(self):
        """Optional explicit HTTP proxy; keep other traffic working without decrypting HTTPS."""
        if self.session.mode != "proxy" or not self.allowed():
            self.reply(403, b'{"error":"Proxy not enabled for this client"}')
            return
        target = urlsplit(self.path)
        if target.scheme != "http" or not target.hostname or target.username or target.password:
            self.reply(400, b'{"error":"Expected an absolute HTTP proxy request"}')
            return
        local_hosts = {self.server.server_address[0], "localhost", "127.0.0.1"}.union(self.session.addresses)
        if target.hostname in local_hosts and (target.port or 80) == self.server.server_address[1]:
            self.reply(400, b'{"error":"Cannot proxy back into this helper"}')
            return
        started = False
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 1024 * 1024 or self.headers.get("Transfer-Encoding"):
                raise ValueError()
            excluded = {"host", "connection", "proxy-connection", "proxy-authorization", "transfer-encoding"}
            headers = {k: v for k, v in self.headers.items() if k.lower() not in excluded}
            data = self.rfile.read(length) if self.command == "POST" else None
            request = Request(self.path, data=data, headers=headers, method=self.command)
            try:
                response = NO_PROXY.open(request, timeout=30)
            except HTTPError as error:
                response = error
            with response:
                self.send_response(response.code)
                for key, value in response.headers.items():
                    if key.lower() not in {"connection", "transfer-encoding", "proxy-authenticate"}:
                        self.send_header(key, value)
                self.send_header("Connection", "close")
                self.end_headers()
                started = True
                self.close_connection = True
                shutil.copyfileobj(response, self.wfile, 256 * 1024)
        except (OSError, ValueError):
            if not started:
                self.reply(502, b'{"error":"HTTP proxy request failed"}')
            self.close_connection = True

    def do_CONNECT(self):
        if self.session.mode != "proxy" or not self.allowed():
            self.reply(403, b'{"error":"Proxy not enabled for this client"}')
            return
        try:
            target = urlsplit("//" + self.path)
            if not target.hostname or target.username or target.password or target.port != 443:
                raise ValueError()
            upstream = socket.create_connection((target.hostname, target.port), timeout=20)
        except (OSError, ValueError):
            self.reply(502, b'{"error":"Cannot open HTTPS tunnel"}')
            return
        self.send_response(200, "Connection established")
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        self.session.event(self.client_address[0], "proxy", "HTTPS proxy traffic observed; TLS is passed through unchanged")
        with upstream:
            try:
                deadline = time.monotonic() + 300
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([self.connection, upstream], [], [], 30)
                    if not ready:
                        return
                    for source in ready:
                        data = source.recv(65536)
                        if not data:
                            return
                        (upstream if source is self.connection else self.connection).sendall(data)
            except OSError:
                return


class InstallerServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, address, session):
        self.session = session
        self.sockets, self.socket_lock = set(), threading.Lock()
        super().__init__(address, InstallerHandler)

    def get_request(self):
        connection, address = super().get_request()
        with self.socket_lock:
            self.sockets.add(connection)
        return connection, address

    def close_request(self, request):
        with self.socket_lock:
            self.sockets.discard(request)
        super().close_request(request)

    def stop_clients(self):
        with self.socket_lock:
            connections = list(self.sockets)
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class ObservedResolver(Resolver):
    def __init__(self, session, bind, upstream):
        super().__init__(session.car_ips, bind, upstream)
        self.session = session

    def resolve(self, request, handler):
        if handler.client_address[0] in self.car_ips and str(request.q.qname).rstrip(".").lower() == HOST:
            self.session.event(handler.client_address[0], "dns", "AutoKit update hostname resolved to the helper")
        return super().resolve(request, handler)


def gateway():
    commands = (["powershell", "-NoProfile", "-Command", "(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | Select-Object -First 1).NextHop"]
                if sys.platform == "win32" else ["route", "-n", "get", "default"] if sys.platform == "darwin"
                else ["ip", "-4", "route", "show", "default"])
    try:
        text = subprocess.check_output(commands, text=True, stderr=subprocess.DEVNULL, timeout=10)
        if sys.platform == "win32":
            value = text.strip()
        else:
            match = re.search(r"(?:gateway:|via)\s+([0-9.]+)", text)
            value = match.group(1) if match else ""
        return str(ipaddress.IPv4Address(value))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def laptop_addresses():
    """List this laptop's IPv4s for the proxy screen, including hotspot interfaces."""
    addresses = set()
    try:
        if sys.platform == "win32":
            command = ["powershell", "-NoProfile", "-Command", "Get-NetIPAddress -AddressFamily IPv4 | Select-Object -ExpandProperty IPAddress"]
        elif sys.platform == "darwin":
            command = ["ifconfig"]
        else:
            command = ["ip", "-4", "address", "show"]
        text = subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL, timeout=10)
        values = text.split() if sys.platform == "win32" else re.findall(r"^\s*inet\s+([0-9.]+)", text, re.MULTILINE)
        for value in values:
            address = ipaddress.IPv4Address(value)
            if address.is_private and not address.is_loopback and not address.is_link_local and not address.is_unspecified:
                if value.startswith(("10.", "192.168.")) or address.packed[0] == 172 and 16 <= address.packed[1] <= 31:
                    addresses.add(value)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            value = item[4][0]
            address = ipaddress.IPv4Address(value)
            if address.is_private and not address.is_loopback and not address.is_link_local and not address.is_unspecified:
                addresses.add(value)
    except OSError:
        pass
    return sorted(addresses)


def ipv4(parser, value):
    try:
        address = ipaddress.IPv4Address(value)
        if address.is_unspecified or address.is_multicast:
            raise ValueError()
        return str(address)
    except ValueError:
        parser.error("Expected a usable IPv4 address, got %r" % value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--nova", action="store_true", help="Download the current Nova app-icc release and verify its published hash")
    source.add_argument("--apk", help="Local standalone APK")
    source.add_argument("--apk-url", help="Download a standalone APK")
    parser.add_argument("--sha256", help="Expected hash for a chosen APK")
    parser.add_argument("--channel", default="stable")
    parser.add_argument("--mode", choices=["proxy", "dns"], help="proxy needs the car's Wi-Fi manual proxy setting; dns needs controlled DNS")
    parser.add_argument("--car-ip", action="append", help="Car IPv4; repeat for multiple car clients")
    parser.add_argument("--bind", help="Laptop LAN/hotspot IPv4")
    parser.add_argument("--upstream", help="Existing upstream DNS/router IPv4 for DNS mode")
    parser.add_argument("--http-port", type=int)
    parser.add_argument("--dns-port", type=int, default=53)
    parser.add_argument("--check", action="store_true", help="Prepare and inspect the APK, then exit without opening ports or changing settings")
    parser.add_argument("--no-browser", action="store_true", help="Print the status address without opening a browser")
    args = parser.parse_args(argv)
    interactive = sys.stdin.isatty()
    if not any((args.nova, args.apk, args.apk_url)):
        if not interactive:
            parser.error("Choose --nova, --apk, or --apk-url")
        selected = input("APK path or URL (Enter for current Nova ICC build): ").strip().strip('"')
        args.nova = not selected
        if selected.startswith(("https://", "http://")):
            args.apk_url = selected
        elif selected:
            args.apk = selected
    if not args.check:
        if not args.mode:
            if not interactive:
                parser.error("Choose --mode proxy or --mode dns")
            choice = input("Network mode: proxy (car Wi-Fi proxy setting) or dns (controlled router/hotspot DNS) [proxy]: ").strip()
            args.mode = choice or "proxy"
        if args.mode not in {"proxy", "dns"}:
            parser.error("Mode must be proxy or dns")
        if args.mode == "dns" and not args.car_ip and interactive:
            args.car_ip = [input("Car IPv4 address(es), separated by commas: ")]
        if args.mode == "dns" and not args.car_ip:
            parser.error("Specify the car address with --car-ip")
        args.car_ip = [ipv4(parser, ip.strip()) for item in (args.car_ip or []) for ip in item.split(",") if ip.strip()]
        if args.mode == "dns" and not args.car_ip:
            parser.error("At least one car address is required")
        if args.mode == "dns":
            args.upstream = args.upstream or gateway()
        if not args.bind:
            if not args.car_ip:
                args.bind = "0.0.0.0"
            else:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                    try:
                        probe.connect((args.car_ip[0], 80))
                    except OSError as exc:
                        parser.error("Could not detect the laptop interface: %s; specify --bind" % exc)
                    args.bind = probe.getsockname()[0]
        if args.bind != "0.0.0.0":
            args.bind = ipv4(parser, args.bind)
        elif args.mode != "proxy":
            parser.error("DNS mode needs the laptop's explicit LAN/hotspot address")
        if args.mode == "dns":
            if not args.upstream:
                parser.error("DNS mode requires an existing resolver: --upstream ROUTER_IP")
            args.upstream = ipv4(parser, args.upstream)
            if args.bind == args.upstream:
                parser.error("Upstream DNS cannot point back to the helper")
        args.http_port = args.http_port or (8080 if args.mode == "proxy" else 80)
        if not (1 <= args.http_port <= 65535 and 1 <= args.dns_port <= 65535):
            parser.error("Ports must be between 1 and 65535")
        if args.mode == "dns" and args.http_port == args.dns_port:
            parser.error("HTTP and DNS TCP ports must differ")
    try:
        expected_size = None
        if args.nova:
            print("Looking up the current Nova ICC release…", flush=True)
            args.apk_url, args.sha256, expected_size = fetch_nova(args.channel)
        with tempfile.TemporaryDirectory(prefix="ocean-autokit-") as cache:
            apk = Path(cache) / "selected.apk"
            print("Preparing APK…", flush=True)
            info, sha, md5, size = prepare_apk(apk, args.apk, args.apk_url, args.sha256, expected_size)
            if args.nova and info.package != "org.oceanlive.nova":
                raise ValueError("The Nova release did not contain the expected Nova package")
            print("Package: %s\nVersion: %s\nSize: %s bytes\nSHA-256: %s" % (info.package, info.version_name, size, sha), flush=True)
            if args.check:
                print("APK checks passed. No service started and no car/network settings changed.")
                return 0
            session = Session(apk, info, sha, md5, size, args.car_ip, args.mode)
            session.addresses = laptop_addresses() if args.bind == "0.0.0.0" else [args.bind]
            session.port = args.http_port
            http = InstallerServer((args.bind, args.http_port), session)
            dns_servers = []
            try:
                threading.Thread(target=http.serve_forever, daemon=True).start()
                if args.mode == "dns":
                    resolver = ObservedResolver(session, args.bind, args.upstream)
                    for tcp in (False, True):
                        dns_servers.append(DNSServer(resolver, address=args.bind, port=args.dns_port, tcp=tcp, logger=DNSLogger(log="none")))
                    for server in dns_servers:
                        server.start_thread()
                browser_host = "127.0.0.1" if args.bind == "0.0.0.0" else args.bind
                status_url = "http://%s:%s/" % (browser_host, args.http_port)
                print("\nStatus page: " + status_url, flush=True)
                if args.mode == "proxy":
                    print("On the car's Wi-Fi network, set Manual HTTP proxy host %s, port %s." % (" or ".join(session.addresses) or "the laptop's LAN/hotspot IP", args.http_port), flush=True)
                    print("This mode needs that setting to be accessible on the car; it makes no home-router changes.", flush=True)
                else:
                    print("Set this network's DHCP DNS to %s; reconnect the car's Wi-Fi." % args.bind, flush=True)
                    print("On a laptop hotspot, its DNS must actually reach this listener. OS hotspot DNS proxy conflicts are not automatically reconfigured.", flush=True)
                print("Then open AutoKit > Settings > Recheck updates; select the local app offer and confirm Install/Open.", flush=True)
                print("Restore the car's proxy or network's DHCP DNS BEFORE stopping this terminal with Ctrl+C.", flush=True)
                if not args.no_browser:
                    webbrowser.open(status_url)
                while True:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                print("Stopping helper. Make sure the car's previous proxy/DNS settings are restored.")
            finally:
                http.shutdown()
                http.stop_clients()
                http.server_close()
                for server in dns_servers:
                    server.stop()
                    server.server.server_close()
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print("Cannot prepare/start helper: %s" % exc, file=sys.stderr)
        print("Check APK compatibility, bind IP and ports. DNS mode may need admin/sudo; hotspot services may already own port 53.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
