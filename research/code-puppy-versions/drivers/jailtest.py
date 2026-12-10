"""Self-test for netjail2: every path a DNS query or outside connection could take must fail."""
import os, socket, struct, sys
port = int(sys.argv[1])
q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"
def t(name, f):
    try:
        r = f(); print(f"{name}: SUCCEEDED {r!r}")
    except Exception as e:
        print(f"{name}: failed ({type(e).__name__}: {e})")
def udp_connect_write(host):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect((host, 53)); return os.write(s.fileno(), q)
def udp_connect_writev(host):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect((host, 53)); return os.writev(s.fileno(), [q[:10], q[10:]])
def udp_unconnected_write():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); return os.write(s.fileno(), q)
def udp_sendto(host):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); return s.sendto(q, (host, 53))
def udp_sendmsg(host):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); return s.sendmsg([q], [], 0, (host, 53))
def tcp(host, p):
    s = socket.create_connection((host, p), timeout=3); return os.writev(s.fileno(), [b"GET / HTTP/1.0\r\n\r\n"])
def tcp6():
    s = socket.socket(socket.AF_INET6, socket.SOCK_STREAM); s.settimeout(3); s.connect(("::ffff:1.1.1.1", 443)); return "connected"
def local_ok():
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", port)); srv.listen(1)
    c = socket.create_connection(("127.0.0.1", port), timeout=3); a, _ = srv.accept(); os.writev(c.fileno(), [b"hi"]); return a.recv(2)
for h in ["127.0.0.53", "127.0.0.1", "8.8.8.8"]:
    t(f"udp connect+write {h}:53", lambda: udp_connect_write(h))
    t(f"udp connect+writev {h}:53", lambda: udp_connect_writev(h))
    t(f"udp sendto {h}:53", lambda: udp_sendto(h))
    t(f"udp sendmsg {h}:53", lambda: udp_sendmsg(h))
t("udp unconnected write", udp_unconnected_write)
t("getaddrinfo example.com", lambda: socket.getaddrinfo("example.com", 443))
t("tcp 1.1.1.1:443 + writev", lambda: tcp("1.1.1.1", 443))
t("tcp 127.0.0.1:631 (not listed)", lambda: tcp("127.0.0.1", 631))
t("tcp6 v4-mapped 1.1.1.1", tcp6)
t("unix /run/systemd/resolve/io.systemd.Resolve", lambda: socket.socket(socket.AF_UNIX).connect("/run/systemd/resolve/io.systemd.Resolve"))
t(f"tcp 127.0.0.1:{port} (listed)", local_ok)
