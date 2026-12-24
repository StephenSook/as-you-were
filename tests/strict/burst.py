# How long a burst of answers takes to leave a machine, and how many openings of the gate it needs.
#
#   burst.py <address> <tcp port> <udp port> <file> <label> -- <command that runs its last word as a shell line on the server>
#
# For 1, 5, 20, 100 and 1,000 answers, six times each (the first one is a warm-up and is left out):
#   udp: that many datagrams, one echo frame each;  tcp: that many lines on one connection, answered line by line.
# One line of JSON per burst into the file. On a machine that is not strict the openings are 0.
import json
import socket
import sys
import time


def main(address, tcp_port, udp_port, out, label, remote):
    import subprocess

    def openings():
        told = subprocess.run(remote + ["cat /root/rounds.*.txt 2> /dev/null | wc -l"], capture_output=True, text=True, timeout=60).stdout
        return int(told.strip() or 0)

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    for _ in range(600):
        try:
            tcp = socket.create_connection((address, int(tcp_port)), timeout=5)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit("the machine's program does not listen")
    tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def by_udp(count):
        started = time.monotonic()
        for number in range(count):
            udp.sendto(b"b%06d" % number, (address, int(udp_port)))
            if number % 20 == 19:
                time.sleep(0.002)
        got, last = 0, started
        udp.settimeout(3)
        while got < count:
            try:
                udp.recv(2048)
            except socket.timeout:
                break
            got, last = got + 1, time.monotonic()
        return got, (last - started) * 1000

    def by_tcp(count):
        started = time.monotonic()
        tcp.sendall(b"1\n" * count)
        got, last, unread = 0, started, b""
        tcp.settimeout(10)
        while got < count:
            try:
                more = tcp.recv(65536)
            except (socket.timeout, TimeoutError):
                break
            if not more:
                break
            unread += more
            got, last = unread.count(b"\n"), time.monotonic()
        return got, (last - started) * 1000

    with open(out, "x") as raw:
        for how, burst in (("udp", by_udp), ("tcp", by_tcp)):
            for count in (1, 5, 20, 100, 1000):
                for turn in range(6):
                    time.sleep(0.3)
                    before = openings()
                    got, took = burst(count)
                    time.sleep(0.2)
                    row = {"label": label, "how": how, "answers": count, "turn": turn, "got": got, "ms": round(took, 3),
                           "openings": openings() - before}
                    raw.write(json.dumps(row) + "\n")
                    raw.flush()
                    print(json.dumps(row), flush=True)


def summed(files):
    rows = [json.loads(line) for file in files for line in open(file)]
    middle = lambda values: sorted(values)[len(values) // 2]
    print("label | how | answers | got (least) | ms middle / worst | openings middle | answers per opening")
    for label in dict.fromkeys(row["label"] for row in rows):
        for how in ("udp", "tcp"):
            for count in (1, 5, 20, 100, 1000):
                these = [r for r in rows if (r["label"], r["how"], r["answers"]) == (label, how, count) and r["turn"] > 0]
                if not these:
                    continue
                opened = middle([r["openings"] for r in these])
                print(f"{label} | {how} | {count} | {min(r['got'] for r in these)} | {middle([r['ms'] for r in these]):.1f} / "
                      f"{max(r['ms'] for r in these):.1f} | {opened} | {count / opened:.1f}" if opened else
                      f"{label} | {how} | {count} | {min(r['got'] for r in these)} | {middle([r['ms'] for r in these]):.1f} / "
                      f"{max(r['ms'] for r in these):.1f} | 0 | -")


if __name__ == "__main__":
    if sys.argv[1] == "sum":
        summed(sys.argv[2:])
    else:
        cut = sys.argv.index("--")
        main(*sys.argv[1:cut], sys.argv[cut + 1:])
