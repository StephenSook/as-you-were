"""giveup.py <tcp_rto_max_ms> <tcp_retries2>: alone in an empty network of its own (unshare -n). How long an open connection that has asked goes on when nothing arrives any more."""
import os, socket, subprocess, sys, threading, time
assert os.readlink("/proc/self/ns/net") != os.readlink("/proc/1/ns/net"), "only in a network of its own"
cap, tries = sys.argv[1:]; at = "/proc/sys/net/ipv4/"
for name, value in (("tcp_rto_max_ms", cap), ("tcp_retries2", tries)): open(at + name, "w").write(value)
subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
door = socket.create_server(("127.0.0.1", 7000))
def answer():
    s, _ = door.accept()
    while s.recv(100): s.sendall(b"yes\n")
threading.Thread(target=answer, daemon=True).start()
s = socket.create_connection(("127.0.0.1", 7000)); s.setsockopt(6, socket.TCP_NODELAY, 1)
for _ in range(20): s.sendall(b"well?\n"); assert s.recv(100) == b"yes\n"; time.sleep(0.05)
subprocess.run(["tc", "qdisc", "add", "dev", "lo", "root", "netem", "loss", "100%"], check=True)
s.sendall(b"well?\n"); begin = time.monotonic()
try: said = repr(s.recv(100))
except OSError as error: said = f"{type(error).__name__}: {error}"
print(f"tcp_rto_max_ms {cap}, tcp_retries2 {tries}: after {time.monotonic() - begin:.1f} s: {said}", flush=True)
