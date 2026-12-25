# What a caller outside sees of a strict machine's gate. One line of JSON per step into seen.jsonl; ends with 1 when a
# step did not go as a held machine has to go, and with 75 when the machine gave no first answer within a minute. It says what it saw; it gives no verdict beyond that.
#
#   hold.py <address> <tcp port> <udp port> <folder> -- <command that runs its last word as a shell line on the server>
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ASKER = "/root/save-cost"
# How long a round waits for the machine's first answer, and what it ends with when none came.
FIRST_ANSWER_S = 60
NOT_PLAYED = 75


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

    def open_to(lane, place):
        on_server(f"{ASKER} open {monitor} {lane['owner']} {lane['net']} {lane['queue']} {place}")

    def open_all():
        for lane in look():
            if lane["waiting_to"] > lane["open_to"]:
                open_to(lane, lane["waiting_to"])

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
    # The first answer of the machine. A round that gets none is not played and ends here by itself: nothing can
    # be said of the gate then, least of all NOT. The usual reason is that no stand-in opens the gate.
    until = time.monotonic() + FIRST_ANSWER_S
    while True:
        try:
            tcp = socket.create_connection((address, int(tcp_port)), timeout=5)
            break
        except OSError:
            if time.monotonic() > until:
                run = on_server("ps -eo args | grep -c '[s]ave-cost pump'").strip()
                stand_ins = "no stand-in runs on its server" if run == "0" else f"stand-ins that run on its server: {run or 'not known'}"
                print(f"not played: the machine gave no first answer in {FIRST_ANSWER_S} s; {stand_ins}", flush=True)
                raise SystemExit(NOT_PLAYED)
            time.sleep(0.1)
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

    # 2. Twenty datagrams in, twenty echoes made, none leaves. The machine puts only a few of them into its ring
    #    while none is taken; the others wait further inside it.
    send(range(20))
    early = echoes(2.0)
    held = look()
    waiting = sum(lane["waiting_to"] - lane["next"] for lane in held)
    note("with the gate closed no echo leaves, and the gate says that frames wait", early == [] and waiting >= 1,
         askers_left=left, echoes_before_any_opening=len(early), frames_waiting_in_the_ring=waiting, lanes=held)
    if early or not held:
        end()

    # 3. Opened to a place: exactly the frames below it leave, in the order in which the machine made them, and
    #    what comes into the ring behind them waits.
    lane = max(held, key=lambda lane: lane["waiting_to"] - lane["next"])
    few = min(3, lane["waiting_to"] - lane["next"])
    open_to(lane, lane["next"] + few)
    some = echoes(1.5)
    after = [row for row in look() if (row["net"], row["queue"]) == (lane["net"], lane["queue"])][0]
    note("opened a few places further, exactly that many echoes leave, in order, and no more",
         some == named(range(few)) and after["next"] == lane["next"] + few, opened=few, echoes=some,
         next_before=lane["next"], next_after=after["next"], waiting_behind=after["waiting_to"] - after["next"])

    # 4. The rest follows in order when the gate is opened again and again to where frames wait.
    rest = pump_until(20 - len(some), 20)
    note("opened again and again, the other echoes follow in order", some + rest == named(range(20)), echoes=len(some) + len(rest))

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

    # 6. Closed for more than five seconds with frames waiting: the machine's driver says that its queue timed out.
    #    Then all of it leaves, in order.
    send(range(1000, 1100))
    silent = echoes(8.0)
    full = look()
    many = pump_until(100, 40)
    note("a hundred echoes wait eight seconds and then leave, all and in order",
         silent == [] and many == named(range(1000, 1100)), echoes_while_closed=len(silent),
         frames_waiting_in_the_ring=sum(row["waiting_to"] - row["next"] for row in full), echoes_after=len(many),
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
