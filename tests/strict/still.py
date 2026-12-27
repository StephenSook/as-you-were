# One instant of a strict machine again and again, seen from outside while it answers.
#
#   still.py <address> <tcp port> <udp port> <folder> -- <command that runs its last word as a shell line on the server>
#   still.py facts <folder of a round> <commit> <the command that made it>      writes facts.txt there
#
# On the server /root/still.sh has to be there (still.sh puts it): "idle", "load", "stop", "pump", "look",
# "stands <owner or ->".
# Prints one line per step, "ok" or "NOT", and ends with 1 when a step is NOT, and with 75 when the machine gave no
# first answer within a minute: then the round was not played.
import json
import socket
import subprocess
import sys
import threading
import time

# How long a round waits for the machine's first answer, and what it ends with when none came.
FIRST_ANSWER_S = 60
NOT_PLAYED = 75


def main(address, tcp_port, udp_port, out, remote):
    bad = []

    def on_server(line, timeout=300):
        return subprocess.run(remote + [line], capture_output=True, text=True, timeout=timeout).stdout

    def step(ok, what):
        print(("ok   " if ok else "NOT  ") + what, flush=True)
        if not ok:
            bad.append(what)

    def rows(name):
        text = on_server(f"cat /root/{name}.jsonl")
        with open(f"{out}/{name}.jsonl", "w", encoding="utf-8") as f:
            f.write(text)
        found = []
        for line in text.splitlines():
            try:
                found.append(json.loads(line))
            except ValueError:
                pass  # the last line of a stand-in that was ended while it wrote
        return found

    def middle(numbers):
        return sorted(numbers)[len(numbers) // 2] if numbers else None

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    where = (address, int(udp_port))

    def clocks():
        # The machine's clocks beside this computer's, with the way there and back taken out as well as one can.
        best = None
        for _ in range(15):
            udp.settimeout(2)
            sent = time.monotonic_ns()
            udp.sendto(b"clock?", where)
            try:
                while True:
                    data = udp.recv(2048)
                    if data.startswith(b"clock "):
                        break
            except socket.timeout:
                continue
            back = time.monotonic_ns()
            _, of_day, goes_on = data.split()
            if best is None or back - sent < best[0]:
                best = (back - sent, int(of_day) - time.time_ns(), int(goes_on) - (sent + back) // 2)
            time.sleep(0.02)
        return best

    def drain():
        udp.settimeout(0.3)
        try:
            while True:
                udp.recv(2048)
        except socket.timeout:
            pass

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
    tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    lines = tcp.makefile("rw")

    def echoes(count, per_second, label):
        got = []

        def listen():
            udp.settimeout(4)
            try:
                while len(got) < count:
                    data = udp.recv(2048)
                    if data.startswith(label):
                        got.append(int(data[len(label):]))
            except socket.timeout:
                pass

        listener = threading.Thread(target=listen)
        listener.start()
        started = time.monotonic()
        for number in range(count):
            udp.sendto(label + b"%06d" % number, where)
            ahead = started + (number + 1) / per_second - time.monotonic()
            if ahead > 0:
                time.sleep(ahead)
        listener.join()
        return got

    # 0. For comparison: lines and answers while a stand-in only opens the gate 1,000 microseconds after frames wait,
    # and the machine never stands still.
    plain = []
    for number in range(200):
        asked = time.monotonic()
        lines.write(f"plain {number}\n")
        lines.flush()
        lines.readline()
        plain.append(round((time.monotonic() - asked) * 1000, 2))
    with open(f"{out}/lines-without-instants-ms.json", "w", encoding="utf-8") as f:
        json.dump(plain, f)
    print(f"     one line and its answer while the machine never stands still, in milliseconds: middle {middle(plain)}, worst 1 in 100 {sorted(plain)[197]}, longest {max(plain)}")

    # 1. No load: what one instant costs.
    on_server("/root/still.sh idle")
    idle = rows("still-idle")
    whole = [row for row in idle if "stood_us" in row]
    step(len(whole) == len(idle) == 200, f"200 instants of a machine that does nothing, each taken and let go on: {len(whole)} of {len(idle)}")
    if whole:
        print(
            "     middle, in microseconds: stood still %s, of it the processors' pause %s and the state %s; list of written pages %s; go on %s; state %s bytes"
            % tuple(middle([row[key] for row in whole]) for key in ("stood_us", "pause_us", "state_us", "written_us", "go_on_us", "state_bytes"))
        )
    step(all(row["nets_with_a_gate"] == 1 and row["state_and_gate_differ"] == 0 for row in whole), "each state holds the net's gate, and says of its queue what the gate said at that instant")

    # 2. Under load: answers leave only with the instant that holds them, in order, and none is lost.
    drain()
    on_server("/root/still.sh load")
    time.sleep(0.5)
    before = clocks()
    began = time.monotonic()
    got = echoes(5000, 500, b"s")
    echoed = time.monotonic() - began
    answers, waits = [], []
    for number in range(200):
        asked = time.monotonic()
        try:
            lines.write(f"line {number}\n")
            lines.flush()
            answers.append(int(lines.readline()))
        except (OSError, ValueError):
            # A line that gets no answer is what the steps below say, not an end of the round.
            break
        waits.append(round((time.monotonic() - asked) * 1000, 2))
    took = time.monotonic() - began
    after = clocks()
    with open(f"{out}/lines-ms.json", "w", encoding="utf-8") as f:
        json.dump({"echoes_s": round(echoed, 2), "each_line_ms": waits}, f)
    if len(waits) == 200:
        print(f"     one line and its answer, in milliseconds: middle {middle(waits)}, worst 1 in 100 {sorted(waits)[197]}, longest {max(waits)}; the echoes took {echoed:.1f} s")
    else:
        print(f"     {len(waits)} of 200 lines were answered; the echoes took {echoed:.1f} s")
    on_server("/root/still.sh stop")
    load = rows("still-load")
    whole = [row for row in load if "stood_us" in row]
    step(len(whole) == len(load) and len(load) > 0, f"instants under load: {len(whole)} whole of {len(load)} begun")
    step(got == sorted(set(got)), f"the echoes that came back came in the order they were sent ({len(got)} of 5000)")
    step(len(got) == 5000, f"each of 5,000 echoes came back, at 500 a second: {len(got)}")
    step(len(answers) == 200 and answers == list(range(answers[0], answers[0] + 200)), f"200 lines on one connection were answered in order: {len(answers)}")
    step(all(row["state_and_gate_differ"] == 0 for row in whole), "each state says of the queue what the gate said at that instant")
    let_go = sum(row["frames_let_go"] for row in whole)
    # What LEFT is counted from the gate's own places: where the queues stood in each state, and where they stand
    # now that the last opening is over. What an opening allowed is another number, and was once taken for it.
    time.sleep(1)
    unopened = on_server("/root/still.sh look")
    with open(f"{out}/look-before-the-pump.jsonl", "w", encoding="utf-8") as f:
        f.write(unopened)
    stand = [json.loads(line) for line in unopened.splitlines() if line.strip()]
    now = sum(lane["next"] for lane in stand)
    left = now - whole[0]["next"] if whole and stand else -1
    step(left >= len(got) + 200, f"the frames left with the instants that hold them: {left} left, {let_go} let go, by {len(whole)} instants in {took:.1f} s")
    step(bool(whole) and bool(stand) and now >= whole[-1]["opened_to"], f"every frame that an instant opened has left by the end: the queues stand at {now}, the last instant opened to {whole[-1]['opened_to'] if whole else None}")
    on_server("/root/still.sh pump")
    time.sleep(1)
    standing = on_server("/root/still.sh look")
    with open(f"{out}/look-after-load.jsonl", "w", encoding="utf-8") as f:
        f.write(standing)
    step(all(json.loads(line)["lost"] == 0 for line in standing.splitlines() if line.strip()) and standing.strip() != "", "no frame was lost at the tap")
    if whole:
        print(
            "     middle, in microseconds: stood still %s, pause %s, state %s, list %s, go on %s; pages written between two instants %s"
            % tuple(middle([row[key] for row in whole]) for key in ("stood_us", "pause_us", "state_us", "written_us", "go_on_us", "pages"))
        )
    stood = sum(row["stood_us"] for row in whole)
    if before and after:
        drift = (after[2] - before[2]) / 1000
        print(f"     the machine stood still for {stood} microseconds in all; its clock that only goes on moved by {drift:.0f} microseconds against this computer's (way there and back: {before[0] // 1000} and {after[0] // 1000})")
        with open(f"{out}/clock.json", "w", encoding="utf-8") as f:
            json.dump({"stood_us": stood, "before": before, "after": after, "instants": len(whole)}, f)
        # A machine that is not told and whose clock stood with it would be behind by all the time it stood.
        step(abs(drift) < max(stood / 4, 3000), "the machine's clock did not stay behind by the time it stood still")
    else:
        step(False, "the machine's clocks were read before and after")

    # 3. Does anything change while it stands? Two things write into a machine from outside: the kernel's vhost with
    # frames that come in, and the monitor's vsock device with what the worker's side of a connection sends back while
    # the machine's program writes to its output. Each is tried alone and both together, with the control: processors
    # paused only.
    def stand(owner, frames, output):
        flood = threading.Event()

        def pour():
            number = 0
            while not flood.is_set():
                udp.sendto(b"f%06d" % number, where)
                number += 1
                time.sleep(0.001)

        if output:
            udp.sendto(b"chatter on", where)
        pouring = threading.Thread(target=pour if frames else flood.wait)
        pouring.start()
        time.sleep(1.0)
        text = on_server(f"/root/still.sh stands {owner}")
        flood.set()
        pouring.join()
        on_server("/root/still.sh pump")
        time.sleep(0.5)
        udp.sendto(b"chatter off", where)
        time.sleep(1.5)
        drain()
        try:
            return json.loads(text.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"broken": text.strip()[-300:]}

    seen = []
    for frames, output, what in ((True, False, "frames come in"), (False, True, "its program writes to its output"), (True, True, "both")):
        for owner in ("1", "-"):
            row = stand(owner, frames, output)
            row.update({"frames_come_in": frames, "output_is_written": output})
            seen.append(row)
            if "broken" in row:
                step(False, f"the machine was looked at while it stood ({what}): {row['broken']}")
            elif owner == "1":
                step(row["pages_changed"] == 0 and row["stood_to_the_end"], f"while it stands still for a save and {what}, no page of it changes: {row['pages_changed']} changed")
            else:
                print(f"     the control, processors paused only, {what}: {row['pages_changed']} pages changed, {row['changed_and_not_told']} of them not in the list of written pages")
                if frames:
                    step(row["pages_changed"] > 0, f"the control sees pages change ({what}), so the look above can see a change")
                elif row["pages_changed"] == 0:
                    # Nothing here can make the worker's side send during the stand: what was on its way is in before the first copy.
                    print("     so for the output alone the look above proves nothing: that vsock writes nothing while the machine stands still rests on the code (its thread is ended when the device is made quiet)")
    with open(f"{out}/stands.jsonl", "w", encoding="utf-8") as f:
        for row in seen:
            f.write(json.dumps(row) + "\n")
    # 4. A saver that dies while the machine stands still. Who may let it run? Only its owner. The worker lets a
    # machine go on that it finds paused and did not pause itself: that tidy-up has no owner number.
    def waiting():
        text = on_server("/root/still.sh look")
        return sum(json.loads(line)["waiting_to"] for line in text.splitlines() if line.strip())

    def knock(label):
        for number in range(50):
            udp.sendto(label + b"%03d" % number, where)
        time.sleep(1.5)

    on_server("/root/still.sh stop")
    time.sleep(0.5)
    left = on_server("/root/still.sh leave").strip()
    at_first = waiting()
    time.sleep(12)
    knock(b"d")
    phase = on_server("/root/still.sh phase").strip()
    after_wait = waiting()
    step("stands still" in left and after_wait == at_first, f"12 s after its saver died the machine still stands, and 50 datagrams make it send nothing (the vmm says {phase}; frames waiting {at_first}, then {after_wait})")
    said = on_server("/root/still.sh resume").strip()
    knock(b"e")
    after_resume = waiting()
    step(said != "resumed" and after_resume == at_first, f"the order without an owner number does not let it run: {said!r} (frames waiting {after_resume})")
    went = on_server("/root/still.sh go-on").strip()
    knock(b"g")
    after_word = waiting()
    step(after_word > after_resume, f"its owner's word lets it go on: {went!r} (frames waiting {after_word})")
    with open(f"{out}/saver-died.json", "w", encoding="utf-8") as f:
        json.dump({"left": left, "phase": phase, "resume_said": said, "go_on_said": went, "waiting": [at_first, after_wait, after_resume, after_word]}, f)
    on_server("/root/still.sh pump")
    time.sleep(1)
    raise SystemExit(1 if bad else 0)


def facts(folder, commit, run):
    # The numbers of a round that a public text may name, from its raw lines.
    import os

    def lines(name):
        found = []
        try:
            with open(f"{folder}/{name}", encoding="utf-8") as f:
                for line in f:
                    try:
                        found.append(json.loads(line))
                    except ValueError:
                        pass
        except FileNotFoundError:
            pass
        return found

    def middle(numbers):
        return sorted(numbers)[len(numbers) // 2]

    name = os.path.basename(folder)
    made = []

    def fact(which, value, unit, n, worst):
        made.append({"id": f"{name}-{which}", "value": value, "unit": unit, "n": n, "worst": worst, "commit": commit, "run": run})

    for which, file in (("idle", "still-idle.jsonl"), ("load", "still-load.jsonl")):
        rows = lines(file)
        whole = [row for row in rows if "stood_us" in row]
        if not whole:
            continue
        for key, what in (("stood_us", "us the machine stood still for one instant"), ("pause_us", "us until its processors stood"), ("state_us", "us to take its state"), ("written_us", "us to ask the list of written pages"), ("go_on_us", "us to let it go on")):
            fact(f"{which}-{key[:-3]}", middle([row[key] for row in whole]), f"{what}, {which}, middle", len(whole), max(row[key] for row in whole))
        fact(f"{which}-not-whole", len(rows) - len(whole), f"instants that did not end as they began, {which}", len(rows), len(rows) - len(whole))
        fact(f"{which}-differ", sum(row["state_and_gate_differ"] for row in whole), f"queues of which a state and the gate said different places, {which}", len(whole), max(row["state_and_gate_differ"] for row in whole))
        if which == "load":
            fact("load-pages", middle([row["pages"] for row in whole]), "pages written between two instants, middle", len(whole), max(row["pages"] for row in whole))
            fact("load-frames", sum(row["frames_let_go"] for row in whole), "frames let go, each up to the place its state held", len(whole), max(row["frames_let_go"] for row in whole))
    stands = lines("stands.jsonl")
    still = [row["pages_changed"] for row in stands if row.get("how") == "still for a save"]
    paused = [row["pages_changed"] for row in stands if row.get("how") == "processors paused only" and row.get("frames_come_in", True)]
    untold = [row["changed_and_not_told"] for row in stands if "changed_and_not_told" in row]
    if still:
        fact("pages-while-still", max(still), "pages that changed while the machine stood still for a save", len(still), max(still))
    if paused:
        fact("pages-while-paused", min(paused), "pages that changed while only its processors were paused and frames came in", len(paused), max(paused))
        fact("pages-not-told", max(untold), "changed pages that were not in the list of written pages", len(untold), max(untold))
    for which, file in (("line-with-instants", "lines-ms.json"), ("line-without-instants", "lines-without-instants-ms.json")):
        try:
            with open(f"{folder}/{file}", encoding="utf-8") as f:
                waits = json.load(f)
        except FileNotFoundError:
            continue
        if isinstance(waits, dict):
            fact("echoes-took", waits["echoes_s"], "s until 5,000 echoes sent at 500 a second were back", 5000, waits["echoes_s"])
            waits = waits["each_line_ms"]
        if waits:
            fact(which, middle(waits), "ms for one line and its answer, middle", len(waits), max(waits))
    try:
        with open(f"{folder}/clock.json", encoding="utf-8") as f:
            clock = json.load(f)
        fact("stood-in-all", round(clock["stood_us"] / 1e6, 1), "s the machine stood still in all", clock["instants"], round(clock["stood_us"] / 1e6, 1))
        fact("clock-moved", round(abs(clock["after"][2] - clock["before"][2]) / 1e6, 1), "ms the machine's clock moved against the host's meanwhile, either way; worst is the way there and back", clock["instants"], round(max(clock["before"][0], clock["after"][0]) / 1e6, 1))
    except FileNotFoundError:
        pass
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
