import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import threading
import types
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import dns_responder as dns
import update_responder as http
from dnslib import DNSRecord, RR, A, QTYPE
from dnslib.server import DNSServer, DNSLogger

class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=http.ThreadingHTTPServer(('127.0.0.1',0),http.Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start();cls.base='http://127.0.0.1:'+str(cls.server.server_address[1])
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3)
    def post(self,path,headers=None):
        req=urllib.request.Request(self.base+path,data=b'code=37',headers=headers or {},method='POST')
        return urllib.request.urlopen(req,timeout=3)
    def test_metadata_matches_delivered_apk(self):
        with self.post('/a/upgrade/checkApp') as response:
            meta=json.load(response)
        with self.post('/a/upgrade/down') as response:
            data=response.read()
            self.assertEqual(int(response.headers['Content-Length']),len(data))
            self.assertEqual(response.headers.get_content_type(),'application/vnd.android.package-archive')
        self.assertEqual(data,http.APK.read_bytes())
        self.assertEqual(meta['id'],hashlib.md5(data).hexdigest())
        self.assertEqual(int(meta['size']),len(data))
        self.assertEqual(meta['forced'],0)
        manifest=ET.parse(ROOT/'launcher/AndroidManifest.xml').getroot()
        self.assertEqual(meta['ver'],manifest.get('{http://schemas.android.com/apk/res/android}versionName'))
        self.assertNotEqual(manifest.get('package'),'cn.manstep.phonemirrorBox')
    def test_dongle_and_unknown_endpoints_are_not_served(self):
        for path in ['/a/upgrade/checkBox','/unknown']:
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as error:
                self.post(path)
            self.assertEqual(error.exception.code,404)
            error.exception.close()
    def test_oversized_request_is_rejected_before_body_read(self):
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post('/a/upgrade/checkApp',{'Content-Length':'65537'})
        self.assertEqual(error.exception.code,400)
        error.exception.close()
    def test_health_endpoint(self):
        with urllib.request.urlopen(self.base,timeout=3) as response:
            self.assertIn(b'local update test responder',response.read())

class DNSTests(unittest.TestCase):
    def setUp(self):
        self.resolver=dns.Resolver(['192.168.0.217','192.168.0.85'],'192.168.0.117','192.168.0.1')
    def handler(self,ip,protocol='udp'):
        return types.SimpleNamespace(client_address=(ip,40000),protocol=protocol)
    def test_both_car_ips_receive_ipv4_override(self):
        for ip in ['192.168.0.217','192.168.0.85']:
            with self.subTest(ip=ip):
                response=self.resolver.resolve(DNSRecord.question('API.PAPLINK.CN.'),self.handler(ip))
                self.assertEqual(str(response.rr[0].rdata),'192.168.0.117')
                self.assertEqual(response.rr[0].ttl,10)
    def test_car_ipv6_and_https_do_not_escape_local_ipv4_route(self):
        for kind in ['AAAA','HTTPS']:
            with self.subTest(kind=kind):
                result=self.resolver.resolve(DNSRecord.question(dns.HOST,kind),self.handler('192.168.0.217'))
                self.assertEqual(result.header.rcode,0);self.assertEqual(len(result.rr),0)
    def test_other_clients_and_other_domains_forward_to_existing_dns(self):
        for host,ip,protocol in [(dns.HOST,'192.168.0.123','udp'),('example.com','192.168.0.217','tcp')]:
            query=DNSRecord.question(host);reply=query.reply()
            reply.add_answer(RR(query.q.qname,QTYPE.A,rdata=A('203.0.113.10')))
            with self.subTest(host=host,ip=ip),patch.object(DNSRecord,'send',return_value=reply.pack()) as send:
                result=self.resolver.resolve(query,self.handler(ip,protocol))
                send.assert_called_once_with('192.168.0.1',53,tcp=protocol=='tcp',timeout=3)
                self.assertEqual(str(result.rr[0].rdata),'203.0.113.10')
    def test_upstream_timeout_returns_servfail(self):
        with patch.object(DNSRecord,'send',side_effect=TimeoutError()):
            result=self.resolver.resolve(DNSRecord.question('example.com'),self.handler('192.168.0.217'))
        self.assertEqual(result.header.rcode,2)
    def test_log_write_failure_does_not_break_dns(self):
        with patch.object(Path,'open',side_effect=PermissionError()):
            result=self.resolver.resolve(DNSRecord.question(dns.HOST),self.handler('192.168.0.217'))
        self.assertEqual(str(result.rr[0].rdata),'192.168.0.117')
    def test_real_udp_and_tcp_dns_packets(self):
        resolver=dns.Resolver(['127.0.0.1'],'192.168.0.117','192.168.0.1')
        logger=DNSLogger(log='none')
        udp=DNSServer(resolver,address='127.0.0.1',port=0,logger=logger)
        port=udp.server.server_address[1]
        tcp=DNSServer(resolver,address='127.0.0.1',port=port,tcp=True,logger=logger)
        udp.start_thread();tcp.start_thread()
        try:
            for use_tcp in [False,True]:
                raw=DNSRecord.question(dns.HOST).send('127.0.0.1',port,tcp=use_tcp,timeout=3)
                self.assertEqual(str(DNSRecord.parse(raw).rr[0].rdata),'192.168.0.117')
        finally:
            udp.stop();tcp.stop();udp.server.server_close();tcp.server.server_close()

class RunnerTests(unittest.TestCase):
    def test_rejects_dns_forwarding_loop(self):
        result=subprocess.run([sys.executable,str(ROOT/'run_test.py'),'--bind','127.0.0.1','--upstream','127.0.0.1','--check'],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Upstream cannot point back',result.stderr)
    def test_python39_syntax(self):
        import ast
        for name in ['dns_responder.py','update_responder.py','run_test.py','build_launcher.py','install_apk.py','apk_info.py']:
            with self.subTest(file=name):
                ast.parse((ROOT/name).read_text(),feature_version=(3,9))

if __name__=='__main__':unittest.main()
