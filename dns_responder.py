"""Temporary DNS override for selected car IPs and one update hostname."""
from pathlib import Path
import sys, argparse, ipaddress, time
from datetime import datetime
sys.path.insert(0, str(Path(__file__).with_name("vendor")))
from dnslib import DNSRecord, RR, A, QTYPE, RCODE
from dnslib.server import DNSServer, BaseResolver, DNSLogger

HOST = "api.paplink.cn"
class Resolver(BaseResolver):
    def __init__(self, car_ip, answer_ip, upstream):
        self.car_ips = {car_ip} if isinstance(car_ip, str) else set(car_ip)
        self.answer_ip, self.upstream = answer_ip, upstream
    def resolve(self, request, handler):
        name = str(request.q.qname).rstrip(".").lower()
        source = handler.client_address[0]
        if source in self.car_ips or name == HOST:
            route = 'override' if source in self.car_ips and name == HOST else 'forward'
            host_label = HOST if name == HOST else '(other hostname)'
            line = f'{datetime.now().isoformat(timespec="seconds")} DNS from {source}, {host_label}, type={request.q.qtype}, {route}'
            print(line, flush=True)
            try:
                with Path(__file__).with_name('dns-test.log').open('a', encoding='utf8') as audit:
                    audit.write(line + '\n')
            except OSError:
                pass
        if source in self.car_ips and name == HOST:
            reply = request.reply()
            reply.header.aa = 0
            reply.header.ra = 1
            if request.q.qtype == QTYPE.A:
                reply.add_answer(RR(request.q.qname, QTYPE.A, rdata=A(self.answer_ip), ttl=10))
            # Empty AAAA/HTTPS/etc responses keep this host on the test IPv4 route.
            return reply
        try:
            return DNSRecord.parse(request.send(self.upstream, 53, tcp=handler.protocol == "tcp", timeout=3))
        except Exception:
            reply = request.reply(); reply.header.rcode = RCODE.SERVFAIL
            return reply

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True, help="This computer's LAN IPv4")
    parser.add_argument("--port", default=53, type=int)
    parser.add_argument("--car-ip", required=True, action="append", help="Reserved car IPv4; repeat for multiple car clients")
    parser.add_argument("--upstream", required=True, help="Existing DNS resolver, normally the router")
    args = parser.parse_args()
    for address in (args.bind, args.upstream, *args.car_ip): ipaddress.IPv4Address(address)
    if args.upstream == args.bind: parser.error("Upstream must not be this DNS responder")
    resolver = Resolver(args.car_ip, args.bind, args.upstream)
    logger = DNSLogger(log="none")
    udp = DNSServer(resolver, address=args.bind, port=args.port, logger=logger)
    tcp = DNSServer(resolver, address=args.bind, port=args.port, tcp=True, logger=logger)
    udp.start_thread(); tcp.start_thread()
    clients = ", ".join(args.car_ip)
    print(f"DNS ready on {args.bind}:{args.port}; only {clients} gets {HOST} -> {args.bind}", flush=True)
    try:
        while udp.isAlive() and tcp.isAlive(): time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        udp.stop(); tcp.stop()
