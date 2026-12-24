# Takes the way of a packet apart while a machine is stopped and started again and again: how long into the machine,
# how long out of it. And one packet that comes in while the machine stands: does it get its answer when the machine
# goes on, or only when another packet comes?
#
#   slow.py <address> <tcp port> <udp port> <folder> <strict or plain> -- <command that runs its last word on the server>
#   slow.py facts <folder of a round> <commit> <the command that made it>      writes facts.txt there
#
# On the server /root/slow.sh has to be there (slow.sh puts it). This script measures; it says "ok" or "NOT" only of
# what it needs to measure at all.
import json
import socket
import subprocess
import sys
import threading
import time


def main(address, tcp_port, udp_port, out, kind, remote):
    bad = []

    def on_server(line, timeout=300):
        return subprocess.run(remote + [line], capture_output=True, text=True, timeout=timeout).stdout

    def middle(numbers):
        return round(sorted(numbers)[len(numbers) // 2], 2) if numbers else None

    def worst(numbers):
        return round(sorted(numbers)[(len(numbers) * 99) // 100], 2) if numbers else None

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    where = (address, int(udp_port))

    def drain(wait=0.3):
        udp.settimeout(wait)
        try:
            while True:
                udp.recv(2048)
        except socket.timeout:
            pass

    for _ in range(600):
        try:
            tcp = socket.create_connection((address, int(tcp_port)), timeout=5)
            break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit("the machine's program does not listen")
    tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    lines = tcp.makefile("rw")

    # The machine's clock beside this computer's, from the fastest of many questions while nothing stops the machine.
    on_server("/root/slow.sh mode " + ("pump" if kind == "strict" else "nothing"))
    time.sleep(0.5)
    best = None
    for _ in range(200):
        udp.settimeout(1)
        sent = time.monotonic_ns()
        udp.sendto(b"Tclock", where)
        try:
            data = udp.recv(2048)
        except socket.timeout:
            continue
        back = time.monotonic_ns()
        if data.startswith(b"Tclock ") and (best is None or back - sent < best[0]):
            best = (back - sent, int(data.split()[1]) - (sent + back) // 2)
        time.sleep(0.005)
    if best is None:
        raise SystemExit("the machine does not answer at all")
    there_and_back, ahead = best
    print(f"     the fastest question and answer took {there_and_back / 1e6:.2f} ms: the machine's clock is known to half of that", flush=True)

    def measure(count, per_second):
        seen = {}

        def listen():
            udp.settimeout(3)
            try:
                while len(seen) < count:
                    data = udp.recv(2048)
                    back = time.monotonic_ns()
                    if data.startswith(b"Tm"):
                        number, inside = data[2:].split()
                        seen[int(number)] = (int(inside) - ahead, back)
            except socket.timeout:
                pass

        listener = threading.Thread(target=listen)
        listener.start()
        sent = {}
        started = time.monotonic()
        for number in range(count):
            sent[number] = time.monotonic_ns()
            udp.sendto(b"Tm%06d" % number, where)
            ahead_of = started + (number + 1) / per_second - time.monotonic()
            if ahead_of > 0:
                time.sleep(ahead_of)
        listener.join()
        took = time.monotonic() - started
        into = [(seen[n][0] - sent[n]) / 1e6 for n in seen]
        out_of = [(seen[n][1] - seen[n][0]) / 1e6 for n in seen]
        # A line that gets no answer in 30 s ends the lines of this mode, and is said: it is a result.
        waits, unanswered = [], 0
        tcp.settimeout(30)
        for number in range(60):
            asked = time.monotonic()
            try:
                lines.write(f"line {number}\n")
                lines.flush()
                lines.readline()
            except OSError:
                unanswered = 60 - number
                break
            waits.append((time.monotonic() - asked) * 1000)
        return {"lines_answered": len(waits), "lines_not_answered_in_30_s": unanswered, "sent": count, "back": len(seen), "took_s": round(took, 2), "into_ms_middle": middle(into), "into_ms_worst_1_in_100": worst(into),
                "out_ms_middle": middle(out_of), "out_ms_worst_1_in_100": worst(out_of), "line_ms_middle": middle(waits), "line_ms_worst_1_in_100": worst(waits)}

    if kind == "strict":
        modes = [("pump", "an instant when output waits, and the gate opened 1,000 us after it; the list of written pages is not asked"),
                 ("pump listed", "an instant when output waits, the list of written pages asked at it, and the gate opened 1,000 us after it: what a saver does, without the copy"),
                 ("still 2000", "an instant of a save every 2,000 us"),
                 ("still 2000 unlisted", "the same, but the list of written pages is never asked"),
                 ("still 20000", "an instant of a save every 20,000 us"),
                 ("still 100000", "an instant of a save every 100,000 us"),
                 ("paused 2000", "only its processors paused and resumed every 2,000 us; the gate opened as in the first line"),
                 ("saved 2000", "paused, its state taken, resumed every 2,000 us, by virtax's own orders; the gate opened as in the first line"),
                 ("paused 20000 listed", "only its processors paused and resumed every 20,000 us, and the list of written pages asked each time"),
                 ("paused 2000 listed", "only its processors paused and resumed every 2,000 us, and the list of written pages asked each time")]
    else:
        modes = [("nothing", "the machine never stands"),
                 ("paused 2000", "only its processors paused and resumed every 2,000 us"),
                 ("saved 2000", "paused, its state taken, resumed every 2,000 us"),
                 ("paused 20000 listed", "only its processors paused and resumed every 20,000 us, and the list of written pages asked each time"),
                 ("paused 2000 listed", "only its processors paused and resumed every 2,000 us, and the list of written pages asked each time")]
    # SLOW_MODES names the modes to run, with ; between them, when not all are wanted.
    import os
    only = [name.strip() for name in os.environ.get("SLOW_MODES", "").split(";") if name.strip()]
    if only:
        modes = [mode for mode in modes if mode[0] in only]
    rows = []

    def ways(some):
        for mode, what in some:
            on_server("/root/slow.sh mode " + mode)
            time.sleep(1.0)
            drain()
            on_server("/root/slow.sh counted begin")
            row = measure(1500, 150)
            row.update({"mode": mode, "what": what})
            # What KVM dropped of the machine's memory meanwhile, and how many faults it fixed: its own counts.
            counted = on_server("/root/slow.sh counted end").strip()
            try:
                row["kvm"] = json.loads(counted.splitlines()[-1])
            except (ValueError, IndexError):
                row["kvm"] = {"broken": counted[-200:]}
            with open(f"{out}/ways.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            if mode != "nothing":
                # How the stopping and starting itself went meanwhile: without this a mode that did nothing looks fast.
                went = on_server("/root/slow.sh went " + mode).strip()
                try:
                    row["stopping_and_starting"] = json.loads(went)
                except ValueError:
                    row["stopping_and_starting"] = {"broken": went[-200:]}
                    bad.append(f"how {mode} went is not known")
                    print(f"NOT  how the stopping and starting went is known ({mode}): {went[-120:]!r}")
            rows.append(row)
            if row["lines_not_answered_in_30_s"]:
                print(f"     {row['lines_not_answered_in_30_s']} of 60 lines were not answered within 30 s in the mode that follows")
            print(f"     KVM in the mode that follows: {json.dumps(row['kvm'])}")
            print(f"     {what}:\n       {row['back']} of {row['sent']} echoes back in {row['took_s']} s; into the machine {row['into_ms_middle']} ms (worst 1 in 100: {row['into_ms_worst_1_in_100']}), out of it {row['out_ms_middle']} ms ({row['out_ms_worst_1_in_100']}); a line and its answer {row['line_ms_middle']} ms ({row['line_ms_worst_1_in_100']})", flush=True)

    # The modes that ask the list of written pages while only the processors are paused make the machine very
    # slow: they come last, after everything else has been asked of the machine.
    ways([mode for mode in modes if mode[0].split()[-1] != "listed"])
    # One packet comes in while the machine stands. Nothing else is sent for a second after it goes on.
    on_server("/root/slow.sh mode " + ("pump" if kind == "strict" else "nothing"))
    time.sleep(1.0)
    drain()
    ones = []
    for number in range(20):
        stood = on_server("/root/slow.sh stand").strip()
        udp.sendto(b"Tone%02d" % number, where)
        time.sleep(0.2)
        went = time.monotonic()
        on_server("/root/slow.sh go")
        asked = time.monotonic()
        udp.settimeout(1.0)
        try:
            data = udp.recv(2048)
            row = {"number": number, "answer_ms_after_it_went_on": round((time.monotonic() - asked) * 1000, 1), "needed_another_packet": False}
        except socket.timeout:
            udp.sendto(b"Tnudge", where)
            udp.settimeout(2.0)
            got = []
            try:
                while len(got) < 2:
                    got.append(udp.recv(2048).split()[0].decode())
            except socket.timeout:
                pass
            row = {"number": number, "answer_ms_after_it_went_on": None, "needed_another_packet": True, "then_came": got}
        row["go_took_ms"] = round((asked - went) * 1000, 1)
        row["stand_said"] = stood[:60]
        ones.append(row)
        drain(0.2)
    with open(f"{out}/one-packet.jsonl", "w", encoding="utf-8") as f:
        for row in ones:
            f.write(json.dumps(row) + "\n")
    late = [row for row in ones if row["needed_another_packet"]]
    quick = [row["answer_ms_after_it_went_on"] for row in ones if not row["needed_another_packet"]]
    print(f"     one packet that came in while the machine stood, 20 times: answered without another packet {len(quick)} times (middle {middle(quick)} ms after the order to go on had returned), only after another packet {len(late)} times", flush=True)

    # The monitor's ping into the machine over vsock, on the connection that a call has made: does it land in a
    # machine whose devices are quiet? A paused machine does not answer the ping, and the monitor then gives the
    # connection up: so each look needs a call before it, and a strict machine takes no call. There only the first
    # look can see a ping at all.
    if kind == "strict":
        looks = [("-", "", "processors paused only, on the connection that the machine's start made")]
    else:
        looks = [("-", " call", "processors paused only, after a call"), ("quiet", " call", "paused and its state taken, which makes its devices quiet, after a call")]
    seen = []
    for how, call, what in looks:
        text = on_server(f"/root/slow.sh long {how}{call}", timeout=180)
        try:
            row = json.loads(text.strip().splitlines()[-1])
        except (ValueError, IndexError):
            row = {"broken": text.strip()[-300:]}
        row["what"] = what
        seen.append(row)
        print(f"     11 s, {what}, nothing sent to it: {row.get('pages_changed')} pages changed, {row.get('changed_and_not_told')} of them not in the list of written pages{'' if row.get('stood_to_the_end', True) else '; IT DID NOT STAND TO THE END'}{' ' + row['broken'] if 'broken' in row else ''}", flush=True)
        on_server("/root/slow.sh mode " + ("pump" if kind == "strict" else "nothing"))
        time.sleep(2)
        drain()
    with open(f"{out}/long.jsonl", "w", encoding="utf-8") as f:
        for row in seen:
            f.write(json.dumps(row) + "\n")
    ways([mode for mode in modes if mode[0].split()[-1] == "listed"])
    with open(f"{out}/ways-with-how-each-mode-went.jsonl", "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    if rows[0]["back"] != rows[0]["sent"]:
        bad.append("echoes are lost while nothing stops the machine")
        print("NOT  each echo comes back while nothing stops the machine")

    on_server("/root/slow.sh mode " + ("pump" if kind == "strict" else "nothing"))
    raise SystemExit(1 if bad else 0)


def facts(folder, commit, run):
    # The numbers of a round that a public text may name, from its raw lines.
    import os

    def lines(name):
        try:
            with open(f"{folder}/{name}", encoding="utf-8") as f:
                return [json.loads(line) for line in f if line.strip()]
        except FileNotFoundError:
            return []

    name = os.path.basename(folder)
    made = []

    def fact(which, value, unit, n, worst):
        made.append({"id": f"{name}-{which}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": commit, "run": run})

    for row in lines("ways.jsonl"):
        mode = row["mode"].replace(" ", "-")
        fact(f"{mode}-into", row["into_ms_middle"], f"ms into the machine, middle; {row['what']}", row["back"], row["into_ms_worst_1_in_100"])
        fact(f"{mode}-out", row["out_ms_middle"], f"ms out of the machine, middle; {row['what']}", row["back"], row["out_ms_worst_1_in_100"])
        fact(f"{mode}-line", row["line_ms_middle"], f"ms for a line and its answer, middle; {row['what']}", row.get("lines_answered", 60), row["line_ms_worst_1_in_100"])
        if "faults_fixed" in row.get("kvm", {}):
            fact(f"{mode}-faults", row["kvm"]["faults_fixed"], f"faults of the machine that KVM fixed while the echoes and lines of this mode ran; {row['what']}", row["sent"], row["kvm"]["pages_in_them"])
        fact(f"{mode}-took", row["took_s"], f"s until the echoes of 10 s of sending were back; {row['what']}", row["sent"], row["took_s"])
        fact(f"{mode}-back", row["back"], f"echoes that came back; {row['what']}", row["sent"], row["sent"] - row["back"])
    ones = lines("one-packet.jsonl")
    if ones:
        quick = sorted(row["answer_ms_after_it_went_on"] for row in ones if not row["needed_another_packet"])
        fact("one-packet-answered", len(quick), "times one packet that came in while the machine stood was answered without another packet", len(ones), len(ones) - len(quick))
        if quick:
            fact("one-packet-ms", quick[len(quick) // 2], "ms from the return of the order to go on until that answer, middle", len(quick), quick[-1])
    for number, row in enumerate(lines("long.jsonl")):
        if "pages_changed" in row:
            fact(f"long-{number}-pages", row["pages_changed"], f"pages that changed in 11 s with nothing sent to the machine; {row['what']}", 1, row["changed_and_not_told"])
    with open(f"{folder}/facts.txt", "w", encoding="utf-8", newline="\n") as f:
        for one in made:
            f.write("FACT " + json.dumps(one) + "\n")
    print(f"{len(made)} facts")


if __name__ == "__main__":
    if sys.argv[1] == "facts":
        facts(sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4])
        raise SystemExit(0)
    cut = sys.argv.index("--")
    main(*sys.argv[1:cut], sys.argv[cut + 1:])
