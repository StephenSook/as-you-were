# What a caller outside sees of a strict machine's gate. One line of JSON per step into seen.jsonl; ends with 1 when a
# step did not go as a held machine has to go. It says what it saw; it gives no verdict beyond that.
#
#   hold.py <address> <tcp port> <udp port> <folder> -- <command that runs its last word as a shell line on the server>
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ASKER = "/root/save-cost"


def main(address, tcp_port, udp_port, out, remote):
    seen = []

    def note(step, ok, **more):
        seen.append({"step": step, "ok": bool(ok), **more})
        print(("ok   " if ok else "NOT  ") + step + "  " + json.dumps(more), flush=True)

    def end():
        Path(out, "seen.jsonl").write_text("".join(json.dumps(row) + "\n" for row in seen))
        raise SystemExit(0 if all(row["ok"] for row in seen) else 1)

    def on_server(line):
        return subprocess.run(remote + [line], capture_output=True, text=True, timeout=120).stdout

    def look():
        return [json.loads(row) for row in on_server(f"{ASKER} look {monitor}").splitlines() if row.startswith("{")]

    def instant(owner):
        # One instant and no word for it: its number.
        return on_server(f"{ASKER} instant {monitor} {owner}").strip()

    def agreed(owner, number):
        # The word that the save of that instant is agreed: what the monitor held then may leave.
        on_server(f"{ASKER} open {monitor} {owner} {number}")

    def open_all():
        # An instant and the word for it, when anything waits: in the monitor's buffer or behind it in the ring.
        lanes = look()
        if any(lane["waiting_to"] > lane["next"] for lane in lanes):
            on_server(f"{ASKER} open {monitor} {lanes[0]['owner']}")

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.settimeout(0.2)

    def echoes(seconds):
        got, until = [], time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                got.append(udp.recv(2048).decode())
            except socket.timeout:
                pass
        return got

    def send(numbers):
        for number in numbers:
            udp.sendto(f"u{number:04d}".encode(), (address, int(udp_port)))
            time.sleep(0.002)

    def named(numbers):
        return [f"u{number:04d}" for number in numbers]

    # 0. While something opens the gate again and again, the machine is reached as any other.
    for _ in range(600):
        try:
            tcp = socket.create_connection((address, int(tcp_port)), timeout=5)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit("the machine's program does not listen")
    unread = b""

    def line_within(seconds):
        nonlocal unread
        until = time.monotonic() + seconds
        while b"\n" not in unread:
            wait = until - time.monotonic()
            if wait <= 0:
                return None
            tcp.settimeout(wait)
            try:
                more = tcp.recv(4096)
            except (socket.timeout, TimeoutError):
                return None
            if not more:
                return None
            unread += more
        line, unread = unread.split(b"\n", 1)
        return line.decode().strip()

    def ask(line):
        tcp.sendall((line + "\n").encode())

    def pump_until(count, seconds):
        got, until = [], time.monotonic() + seconds
        while len(got) < count and time.monotonic() < until:
            open_all()
            got += echoes(0.3)
        return got

    ask("1")
    first = line_within(5)
    udp.sendto(b"warm", (address, int(udp_port)))
    warm = echoes(1.0)
    monitor = (on_server(f"{ASKER} busy /run/virtax/vmm/*.sock").split() or [""])[0]
    note("the machine answers over TCP and UDP while the gate is opened again and again", first == "1" and warm == ["warm"],
         tcp=first, udp=warm, monitor_found=bool(monitor))

    # 1. Nothing opens the gate any more.
    name = ASKER.rsplit("/", 1)[1]
    left = on_server(f"pkill -x {name}; sleep 0.5; pgrep -x {name} | wc -l").strip()
    if look():
        open_all()
        time.sleep(0.3)
        echoes(0.3)

    # 2. Twenty datagrams in, twenty echoes made, none leaves. The monitor takes each of them off the ring into
    #    its buffer, so the machine is told at once that they are sent.
    send(range(20))
    early = echoes(2.0)
    held = look()
    taken = sum(lane["taken_to"] - lane["next"] for lane in held)
    in_the_ring = sum(lane["waiting_to"] - lane["taken_to"] for lane in held)
    note("with the gate closed no echo leaves, and the gate says that copies of the frames wait in its buffer",
         early == [] and taken >= 20,
         askers_left=left, echoes_before_any_opening=len(early), copies_in_the_buffer=taken,
         frames_waiting_in_the_ring=in_the_ring, lanes=held)
    if early or not held:
        end()

    # 3. An instant is taken, and five more datagrams come in after it. The word for that instant lets exactly
    #    what the monitor held then leave, in the order in which the machine made it; the five wait.
    owner = held[0]["owner"]
    number = instant(owner)
    send(range(20, 25))
    between = echoes(1.5)
    agreed(owner, number)
    some = echoes(1.5)
    after = look()
    behind = sum(lane["taken_to"] - lane["next"] for lane in after)
    note("the word for an instant lets leave what was held at it, in order, and nothing that was handed over after it",
         between == [] and some == named(range(20)) and behind >= 5, instant=number,
         echoes_before_the_word=len(between), echoes=some, copies_waiting_behind=behind)

    # 4. The rest follows in order with the next instant and its word.
    rest = pump_until(5, 20)
    note("with the next instant, the other echoes follow in order", some + rest == named(range(25)), echoes=len(some) + len(rest))

    # 5. The same for an answer over TCP on the connection from before.
    ask("1")
    closed = line_within(1.5)
    opened = closed
    until = time.monotonic() + 10
    while opened is None and time.monotonic() < until:
        open_all()
        opened = line_within(0.3)
    note("an answer over TCP waits for the gate and comes when it opens", closed is None and opened == "2",
         before_opening=closed, after_opening=opened)

    # 6. Closed for more than five seconds with copies waiting. The machine's driver was told "sent" for each
    #    frame when it was taken, so its queue does not time out. Then all of it leaves, in order.
    send(range(1000, 1100))
    silent = echoes(8.0)
    full = look()
    many = pump_until(100, 40)
    note("a hundred echoes wait eight seconds and then leave, all and in order",
         silent == [] and many == named(range(1000, 1100)), echoes_while_closed=len(silent),
         copies_in_the_buffer=sum(row["taken_to"] - row["next"] for row in full),
         frames_waiting_in_the_ring=sum(row["waiting_to"] - row["taken_to"] for row in full), echoes_after=len(many),
         lost_at_the_tap=sum(row["lost"] for row in look()))

    # 7. The connection from the start still carries answers, and the machine says what its kernel printed.
    ask("k")
    said = None
    until = time.monotonic() + 10
    while said is None and time.monotonic() < until:
        open_all()
        said = line_within(0.3)
    note("the first connection goes on after the long closing", said is not None, kernel_lines_with_timed_out=said)
    end()


if __name__ == "__main__":
    cut = sys.argv.index("--")
    main(*sys.argv[1:cut], sys.argv[cut + 1:])
