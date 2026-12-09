import contextlib
import hashlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
import zipfile

import apk_info
import install_apk as installer


ROOT = Path(__file__).resolve().parents[1]


def apk(path, sdk=26, package="org.example.app", abi=None, shared="", split=""):
    manifest = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="%s" '
                'android:versionCode="12" android:versionName="1.2" android:sharedUserId="%s" split="%s">'
                '<uses-sdk android:minSdkVersion="%s"/></manifest>') % (package, shared, split, sdk)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", manifest)
        if abi:
            archive.writestr("lib/%s/libexample.so" % abi, b"fixture, not executable")


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "app.apk"

    def test_reads_real_binary_android_manifest_without_sdk(self):
        info = apk_info.inspect_apk(ROOT / "OceanAndroidHome-1.0.apk")
        self.assertEqual(info.package, "com.justicemw.oceanandroidhome")
        self.assertEqual(info.min_sdk, 26)
        apk_info.validate_for_icc(info)

    def test_plain_manifest_and_intel_library(self):
        apk(self.path, abi="x86_64")
        info = apk_info.inspect_apk(self.path)
        self.assertEqual(info.native_abis, ("x86_64",))
        apk_info.validate_for_icc(info)

    def test_rejects_incompatible_and_system_packages(self):
        cases = [{"sdk": 30}, {"abi": "arm64-v8a"}, {"shared": "android.uid.system"},
                 {"package": "cn.manstep.phonemirrorBox"}, {"package": "com.fisker.fiskerotainstaller"}]
        for case in cases:
            with self.subTest(case=case):
                apk(self.path, **case)
                with self.assertRaises(ValueError):
                    apk_info.validate_for_icc(apk_info.inspect_apk(self.path))

    def test_rejects_firmware_and_split_apks(self):
        with zipfile.ZipFile(self.path, "w") as archive:
            archive.writestr("payload.bin", b"not an APK")
        with self.assertRaises(ValueError):
            apk_info.inspect_apk(self.path)
        apk(self.path, split="config.x86")
        with self.assertRaises(ValueError):
            apk_info.inspect_apk(self.path)

    def test_preserves_original_bytes_and_checks_hash(self):
        apk(self.path)
        original = self.path.read_bytes()
        output = Path(self.tmp.name) / "copy.apk"
        expected = hashlib.sha256(original).hexdigest()
        info, sha, md5, size = installer.prepare_apk(output, source=self.path, expected_sha=expected)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(output.read_bytes(), original)
        self.assertEqual(sha, expected)
        self.assertEqual(md5, hashlib.md5(original).hexdigest())
        self.assertEqual(size, len(original))
        with self.assertRaises(ValueError):
            installer.prepare_apk(output, source=self.path, expected_sha="0" * 64)

    def test_offer_is_newer_without_changing_apk_version(self):
        self.assertGreater(installer.offer_version("2025.11.14.1011", "2026.12.08.9999"), "2025.11.14.1011")
        self.assertGreater(installer.offer_version("2029.01.01.9999", "2026.12.08.9999"), "2029.01.01.9999")

    def test_nova_release_requires_icc_target_hash_and_https(self):
        class Reply(io.BytesIO):
            pass
        valid = {"target": "app-icc", "sha256": "a" * 64, "size": 123, "url": "/api/updates/file/5"}
        for changes, should_pass in [({}, True), ({"target": "android"}, False), ({"sha256": ""}, False),
                                     ({"url": "http://example.com/app.apk"}, False)]:
            release = dict(valid, **changes)
            with patch.object(installer.NO_PROXY, "open", return_value=Reply(json.dumps({"update": release}).encode())):
                if should_pass:
                    url, sha, size = installer.fetch_nova()
                    self.assertEqual(size, 123)
                    self.assertEqual(sha, "a" * 64)
                    self.assertTrue(url.startswith("https://"))
                else:
                    with self.assertRaises(ValueError):
                        installer.fetch_nova()

    def test_mac_interface_list_does_not_include_broadcast(self):
        text = 'en0: flags=8863\n\tinet 192.168.0.12 netmask 0xffffff00 broadcast 192.168.0.255\nbridge100: flags=8863\n\tinet 192.168.2.1 netmask 0xffffff00 broadcast 192.168.2.255\n'
        with patch.object(installer.sys, 'platform', 'darwin'), patch.object(installer.subprocess, 'check_output', return_value=text), patch.object(installer.socket, 'getaddrinfo', return_value=[]):
            self.assertEqual(installer.laptop_addresses(), ['192.168.0.12', '192.168.2.1'])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "app.apk"
        apk(path)
        contents = path.read_bytes()
        self.session = installer.Session(path, apk_info.inspect_apk(path), hashlib.sha256(contents).hexdigest(),
                                         hashlib.md5(contents).hexdigest(), len(contents), ["127.0.0.1"], "proxy")
        self.server = installer.InstallerServer(("127.0.0.1", 0), self.session)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request(self, path, data=None, method="POST", headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=4)
        connection.request(method, path, body=data, headers=headers or {})
        response = connection.getresponse()
        body = response.read()
        status = response.status
        connection.close()
        return status, body

    def update(self, path, values=None):
        return self.request("http://api.paplink.cn" + path, urlencode(values or {}).encode())

    def test_full_check_and_download_contract(self):
        status, body = self.update("/a/upgrade/checkApp", {"ver": "2025.11.14.1011"})
        self.assertEqual(status, 200)
        metadata = json.loads(body)
        self.assertEqual(metadata["id"], self.session.md5)
        self.assertEqual(metadata["forced"], 0)
        status, body = self.update("/a/upgrade/down", {"ver": metadata["ver"], "id": metadata["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(body, self.session.apk.read_bytes())
        state = self.session.snapshot()
        self.assertEqual(state["events"][-1]["stage"], "downloaded")
        self.assertFalse(state["installation_confirmed"])

    def test_wrong_file_and_dongle_requests_are_rejected(self):
        self.assertEqual(self.update("/a/upgrade/down", {"id": "not-the-selected-apk"})[0], 400)
        self.assertEqual(self.update("/a/upgrade/checkBox")[0], 404)

    def test_unselected_client_cannot_download_or_proxy(self):
        self.session.car_ips = {"192.168.0.50"}
        self.assertEqual(self.update("/a/upgrade/checkApp")[0], 403)
        self.assertEqual(self.request("http://example.test/", method="GET")[0], 403)

    def test_auto_mode_claims_only_first_autokit_client(self):
        self.session.car_ips = set()
        self.session.clients = {}
        self.session.autodiscover = True
        self.assertTrue(self.session.allows('192.168.2.20'))
        self.assertEqual(self.session.car_ips, set())
        self.assertFalse(self.session.allows('8.8.8.8'))
        self.assertTrue(self.session.allows('192.168.2.20', claim=True))
        self.assertEqual(self.session.car_ips, {'192.168.2.20'})
        self.assertFalse(self.session.allows('192.168.2.21', claim=True))

    def test_proxy_mode_serves_autokit_without_user_typing_car_ip(self):
        self.session.car_ips = set()
        self.session.clients = {}
        self.session.autodiscover = True
        self.assertEqual(self.update('/a/upgrade/checkApp')[0], 200)
        self.assertEqual(self.session.car_ips, {'127.0.0.1'})
        self.assertFalse(self.session.snapshot()['waiting_for_autokit'])

    def test_dashboard_accepts_absolute_proxy_request_without_loop(self):
        status, body = self.request("http://127.0.0.1:%s/status" % self.port, method="GET")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["package"], "org.example.app")
        self.assertEqual(self.request("http://127.0.0.1:%s/" % self.port, b"x")[0], 400)

    def test_ordinary_http_proxy_preserves_reply(self):
        class Origin(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "12")
                self.end_headers()
                self.wfile.write(b"normal reply")
            def log_message(self, *_):
                pass
        origin = ThreadingHTTPServer(("127.0.0.1", 0), Origin)
        thread = threading.Thread(target=origin.serve_forever, daemon=True)
        thread.start()
        try:
            status, body = self.request("http://127.0.0.1:%s/normal" % origin.server_address[1], method="GET")
            self.assertEqual((status, body), (200, b"normal reply"))
        finally:
            origin.shutdown()
            origin.server_close()
            thread.join(timeout=3)

    def test_https_connect_tunnel_passes_bytes_unchanged(self):
        peer, tunnel = socket.socketpair()
        client = socket.create_connection(("127.0.0.1", self.port), timeout=4)
        try:
            with patch.object(installer.socket, "create_connection", return_value=tunnel):
                client.sendall(b"CONNECT example.test:443 HTTP/1.1\r\nHost: example.test:443\r\n\r\n")
                headers = b""
                while b"\r\n\r\n" not in headers:
                    headers += client.recv(1)
                self.assertIn(b"200 Connection established", headers)
                client.sendall(b"opaque TLS bytes")
                peer.settimeout(4)
                self.assertEqual(peer.recv(100), b"opaque TLS bytes")
                peer.sendall(b"unchanged reply")
                self.assertEqual(client.recv(100), b"unchanged reply")
        finally:
            client.close()
            peer.close()
            tunnel.close()

    def test_check_mode_does_not_start_servers(self):
        with patch.object(installer, "InstallerServer") as server, contextlib.redirect_stdout(io.StringIO()):
            result = installer.main(["--apk", str(self.session.apk), "--check"])
            self.assertEqual(result, 0)
            server.assert_not_called()


if __name__ == "__main__":
    unittest.main()
