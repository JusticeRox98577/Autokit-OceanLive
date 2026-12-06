"""Run the local AutoKit HTTP and car-specific DNS responders on macOS or Windows."""
import argparse
import ipaddress
from pathlib import Path
import socket
import subprocess
import sys
import time
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parent

def detect_address(upstream):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((upstream, 53))
        return sock.getsockname()[0]

def preflight(bind, http_port, dns_port):
    with ExitStack() as stack:
        for protocol, port in ((socket.SOCK_STREAM,http_port), (socket.SOCK_STREAM,dns_port), (socket.SOCK_DGRAM,dns_port)):
            sock = stack.enter_context(socket.socket(socket.AF_INET, protocol))
            sock.bind((bind, port))

def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill(); process.wait()

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', help='Computer LAN IPv4; auto-detected via the upstream router if omitted')
    parser.add_argument('--upstream', default='192.168.0.1', help='Existing router DNS; leave router WAN DNS unchanged')
    parser.add_argument('--car-ip', action='append', help='Repeat for each reserved car IPv4')
    parser.add_argument('--http-port', type=int, default=80)
    parser.add_argument('--dns-port', type=int, default=53)
    parser.add_argument('--check', action='store_true', help='Check files, route and port bindings, then exit without starting services')
    args = parser.parse_args(argv)
    args.car_ip = args.car_ip or ['192.168.0.217','192.168.0.85']
    try:
        ipaddress.IPv4Address(args.upstream)
        args.bind = args.bind or detect_address(args.upstream)
        for address in [args.bind,*args.car_ip]: ipaddress.IPv4Address(address)
        if args.bind == args.upstream: parser.error('Upstream cannot point back to this responder')
        if not (1 <= args.http_port <= 65535 and 1 <= args.dns_port <= 65535):
            parser.error('Ports must be between 1 and 65535')
        if args.http_port == args.dns_port: parser.error('HTTP and DNS TCP ports must differ')
        apk = ROOT/'OceanAndroidHome-1.0.apk'
        if not apk.is_file(): parser.error('Missing OceanAndroidHome-1.0.apk; build it or restore the included APK')
        if not (ROOT/'vendor/dnslib').is_dir(): parser.error('Missing vendor/dnslib; download the complete repository')
        preflight(args.bind,args.http_port,args.dns_port)
    except (OSError,ValueError) as exc:
        print(f'Cannot start test: {exc}',file=sys.stderr)
        print('Check the LAN IP and port conflicts. On macOS, binding 53/80 may require sudo.',file=sys.stderr)
        return 1
    print(f'Computer: {args.bind}; upstream/router: {args.upstream}; car clients: {", ".join(args.car_ip)}',flush=True)
    if args.check:
        print('Preflight passed. No services started and no network settings changed.')
        return 0
    children = []
    try:
        with (ROOT/'http-test.log').open('a',encoding='utf8') as log:
            http = subprocess.Popen([sys.executable,'-u',str(ROOT/'update_responder.py'),'--bind',args.bind,'--port',str(args.http_port)],stdout=log,stderr=subprocess.STDOUT)
            children.append(http)
            dns_args = [sys.executable,'-u',str(ROOT/'dns_responder.py'),'--bind',args.bind,'--port',str(args.dns_port),'--upstream',args.upstream]
            for address in args.car_ip: dns_args.extend(['--car-ip',address])
            dns = subprocess.Popen(dns_args)
            children.append(dns)
            time.sleep(0.5)
            for child in children:
                if child.poll() is not None:
                    print('A responder exited during startup. See the console and http-test.log.',file=sys.stderr)
                    return 1
            print(f'HTTP and DNS started. DHCP Primary DNS for this test is {args.bind}.',flush=True)
            print('Keep this terminal open. Restore original router DHCP DNS before stopping with Ctrl+C.',flush=True)
            print('No router, firewall, operating-system DNS, or vehicle settings changed automatically.',flush=True)
            while all(child.poll() is None for child in children): time.sleep(0.5)
            print('A responder stopped; shutting down the remaining service.',file=sys.stderr)
            return 1
    except KeyboardInterrupt:
        print('Stopping local test services.')
        return 0
    finally:
        for child in reversed(children): stop(child)

if __name__ == '__main__':
    raise SystemExit(main())
