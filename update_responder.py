"""Local AutoKit installation experiment. Does not redirect DNS or update the car by itself."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
import argparse, hashlib, json

APK = Path(__file__).with_name("OceanAndroidHome-1.0.apk")
VERSION = "2026.12.05.0001"

class Handler(BaseHTTPRequestHandler):
    def send(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.send(200, b"Ocean Android Home local update test responder. No vehicle connected automatically.\n", "text/plain")
        else:
            self.send(404, b"Not found", "text/plain")

    def do_POST(self):
        # Also permits HTTP proxy requests during isolated emulator testing.
        url = urlsplit(self.path)
        if url.hostname and url.hostname.lower() != "api.paplink.cn":
            self.send(404, b"Unsupported host", "text/plain")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > 65536:
                raise ValueError()
        except ValueError:
            self.send(400, b"Invalid body length", "text/plain")
            return
        self.rfile.read(size)
        if url.path == "/a/upgrade/checkApp":
            apk = APK.read_bytes()
            reply = {"token":"local-launcher-test", "ver":VERSION,
                "id":hashlib.md5(apk).hexdigest(), "size":str(len(apk)),
                "notes":"LOCAL TEST: install Ocean Android Home as a separate app. This does not replace AutoKit or provide root.",
                "forced":0, "cku":1}
            self.send(200, json.dumps(reply).encode(), "application/json")
        elif url.path == "/a/upgrade/down":
            self.send(200, APK.read_bytes(), "application/vnd.android.package-archive")
        else:
            # Never serve dongle firmware or unrelated requests.
            self.send(404, b"Unsupported update endpoint", "text/plain")

    def log_message(self, fmt, *args):
        # Log the route, not vehicle identifiers or Authorization headers.
        print(self.client_address[0], fmt % args, flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", default=8080, type=int)
    args = parser.parse_args()
    if not APK.is_file(): parser.error("Build OceanAndroidHome-1.0.apk first")
    print(f"Serving local launcher test on {args.bind}:{args.port}; no DNS or vehicle configuration changed.", flush=True)
    ThreadingHTTPServer((args.bind,args.port), Handler).serve_forever()
