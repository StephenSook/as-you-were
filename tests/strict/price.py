# What a strict machine costs on the server it runs on: how long a packet takes into it and out of it, how long a line
# and its answer, and how many answers a second it gives, beside a machine of the same server that is not strict.
#
# Nothing of the server is reached from outside. The caller is a program of the server itself, which reaches the
# two machines at their inner addresses: so no port is opened anywhere.
#
#   price.py <folder> -- <command that runs its last word as a shell line on the server>
#                                         the round. /root/price.sh has to be there (price.sh puts it)
#   price.py caller <step> ...            what the caller does, on the server; each step prints one line of JSON
#   price.py facts <folder of a round> <commit> <the command that made it>      writes facts.txt there
import json
import socket
import subprocess
import sys
import threading
import time

TCP, UDP = 8080, 8081


def middle(numbers):
    return round(sorted(numbers)[len(numbers) // 2], 3) if numbers else None


def worst(numbers):
    return round(sorted(numbers)[(len(numbers) * 99) // 100], 3) if numbers else None


# ---- the caller, on the server ----


def clock(address):
    # The other machine's clock beside this one's, from the fastest of many questions.
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    best = None
    for _ in range(300):
        udp.settimeout(1)
        sent = time.monotonic_ns()
        udp.sendto(b"Tclock", (address, UDP))
        try:
            data = udp.recv(2048)
        except socket.timeout:
            continue
        back = time.monotonic_ns()
        if data.startswith(b"Tclock ") and (best is None or back - sent < best[0]):
            best = (back - sent, int(data.split()[1]) - (sent + back) // 2)
        time.sleep(0.002)
    if best is None:
        return {"broken": "the machine does not answer at all"}
    return {"fastest_there_and_back_ms": round(best[0] / 1e6, 3), "ahead_ns": best[1]}


def measure(address, count, per_second, ahead):
    # Echoes at a pace that the machine can keep when nothing holds it, each with the machine's own clock in it,
    # and then lines on one connection, one after the other.
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    seen, sent = {}, {}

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
    started = time.monotonic()
    for number in range(count):
        sent[number] = time.monotonic_ns()
        udp.sendto(b"Tm%06d" % number, (address, UDP))
        ahead_of = started + (number + 1) / per_second - time.monotonic()
        if ahead_of > 0:
            time.sleep(ahead_of)
    listener.join()
    took = time.monotonic() - started
    into = [(seen[n][0] - sent[n]) / 1e6 for n in seen]
    out_of = [(seen[n][1] - seen[n][0]) / 1e6 for n in seen]
    there_and_back = [(seen[n][1] - sent[n]) / 1e6 for n in seen]
    waits, unanswered = [], 0
    try:
        tcp = socket.create_connection((address, TCP), timeout=30)
        tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        lines = tcp.makefile("rw")
        for number in range(200):
            asked = time.monotonic()
            try:
                lines.write(f"line {number}\n")
                lines.flush()
                lines.readline()
            except OSError:
                unanswered = 200 - number
                break
            waits.append((time.monotonic() - asked) * 1000)
    except OSError:
        unanswered = 200
    return {"sent": count, "back": len(seen), "took_s": round(took, 2),
            "into_ms_middle": middle(into), "into_ms_worst_1_in_100": worst(into),
            "out_ms_middle": middle(out_of), "out_ms_worst_1_in_100": worst(out_of),
            "echo_ms_middle": middle(there_and_back), "echo_ms_worst_1_in_100": worst(there_and_back),
            "lines_answered": len(waits), "lines_not_answered_in_30_s": unanswered,
            "line_ms_middle": middle(waits), "line_ms_worst_1_in_100": worst(waits)}


def rate(address, seconds, window):
    # As many answers a second as the machine gives: never more than `window` questions are without their answer.
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    udp.settimeout(0.5)
    asked = got = on_the_way = quiet = 0
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while on_the_way < window:
            udp.sendto(b"r%08d" % asked, (address, UDP))
            asked += 1
            on_the_way += 1
        try:
            udp.recv(2048)
            got += 1
            on_the_way -= 1
        except socket.timeout:
            # Nothing for half a second: what is on the way counts as gone, and the window is filled again.
            quiet += 1
            on_the_way = 0
    return {"seconds": seconds, "window": window, "asked": asked, "answers": got,
            "answers_a_second": round(got / seconds, 1), "half_seconds_without_any": quiet}


def bulk(address, mebibytes, at_most_s):
    # Many bytes on one connection, out of the machine: how many a second?
    try:
        tcp = socket.create_connection((address, TCP), timeout=10)
    except OSError as error:
        return {"broken": str(error)}
    tcp.sendall(b"bulk %d\n" % mebibytes)
    tcp.settimeout(5)
    wanted, got = mebibytes << 20, 0
    started = time.monotonic()
    try:
        while got < wanted and time.monotonic() - started < at_most_s:
            piece = tcp.recv(1 << 20)
            if not piece:
                break
            got += len(piece)
    except OSError:
        pass
    took = time.monotonic() - started
    tcp.close()
    return {"asked_MiB": mebibytes, "got_MiB": round(got / (1 << 20), 2), "seconds": round(took, 3),
            "MiB_a_second": round(got / (1 << 20) / took, 2) if took > 0 else None, "whole": got == wanted}


def large(address, size, times):
    # One answer of `size` bytes after the other on one connection: how long does each take?
    try:
        tcp = socket.create_connection((address, TCP), timeout=10)
    except OSError as error:
        return {"broken": str(error)}
    tcp.settimeout(30)
    took = []
    try:
        for _ in range(times):
            asked = time.monotonic()
            tcp.sendall(b"answer %d\n" % size)
            got = 0
            while got < size:
                piece = tcp.recv(1 << 20)
                if not piece:
                    break
                got += len(piece)
            if got < size:
                break
            took.append((time.monotonic() - asked) * 1000)
    except OSError:
        pass
    tcp.close()
    return {"bytes": size, "asked": times, "answered": len(took), "ms_middle": middle(took),
            "ms_worst_1_in_100": worst(took), "ms_fastest": round(min(took), 3) if took else None}


def said_setting(line):
    # What the machine answered to "tso N": two numbers, what stood and what stands. The machine's program wrote
    # this line, and what stood goes into a command of the server later: so both words are digits and nothing
    # else, and they are given on as numbers. Anything else is kept as words that are only ever printed.
    said = line.split()
    if len(said) == 2 and all(word.isascii() and word.isdigit() for word in said):
        return {"stood": int(said[0]), "stands": int(said[1])}
    return {"broken": line.strip()[:200]}


def setting(address, segments):
    # Sets the least number of segments that the machine's Linux sends as one; what stood and what stands.
    try:
        tcp = socket.create_connection((address, TCP), timeout=10)
        tcp.settimeout(30)
        tcp.sendall(b"tso %d\n" % segments)
        line = tcp.makefile("r").readline()
        tcp.close()
    except OSError as error:
        return {"broken": str(error)}
    return said_setting(line)


def one(address, number, listen_s):
    # One datagram now, and then only listening: when does its answer come?
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sent = time.monotonic()
    udp.sendto(b"Tone%02d" % number, (address, UDP))
    udp.settimeout(listen_s)
    try:
        udp.recv(2048)
        return {"number": number, "answered_ms_after_it_was_sent": round((time.monotonic() - sent) * 1000, 1)}
    except socket.timeout:
        return {"number": number, "answered_ms_after_it_was_sent": None}


def caller(step, words):
    if step == "clock":
        print(json.dumps(clock(words[0])))
    elif step == "measure":
        print(json.dumps(measure(words[0], int(words[1]), int(words[2]), int(words[3]))))
    elif step == "rate":
        print(json.dumps(rate(words[0], float(words[1]), int(words[2]))))
    elif step == "bulk":
        print(json.dumps(bulk(words[0], int(words[1]), float(words[2]))))
    elif step == "one":
        print(json.dumps(one(words[0], int(words[1]), float(words[2]))))
    elif step == "large":
        print(json.dumps(large(words[0], int(words[1]), int(words[2]))))
    elif step == "setting":
        print(json.dumps(setting(words[0], int(words[1]))))
    else:
        raise SystemExit("what is " + step)


# ---- the round ----


def main(out, remote):
    bad, missing = [], []

    def on_server(line, timeout=900):
        done = subprocess.run(remote + [line], capture_output=True, text=True, timeout=timeout)
        if done.returncode != 0:
            missing.append(line)
            print(f"INCOMPLETE  the command on the server ended with {done.returncode}: {line} ({done.stderr.strip()[-200:]})", flush=True)
        return done.stdout

    def told(line, timeout=900):
        # A line of JSON from the server, or what it said in place of it.
        text = on_server(line, timeout).strip()
        try:
            return json.loads(text.splitlines()[-1])
        except (ValueError, IndexError):
            missing.append(line)
            print(f"INCOMPLETE  no answer that can be read from: {line} ({text[-200:]!r})", flush=True)
            return {"broken": text[-200:]}

    def keep(name, rows):
        with open(f"{out}/{name}", "a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")

    with open(f"{out}/running-before.txt", "w", encoding="utf-8") as f:
        f.write(on_server("/root/price.sh running"))
    made = told("/root/price.sh make")
    keep("machines.json", [made])
    if "strict" not in made:
        raise SystemExit(3)
    strict, plain = made["strict"]["address"], made["plain"]["address"]
    print(f"     two machines on one virtax network, a strict one and one that is not strict; the caller is a program of the server ({made.get('note', '')})", flush=True)

    clocks = {}
    on_server("/root/price.sh mode pump")
    time.sleep(1)
    for name, address in (("strict", strict), ("plain", plain)):
        clocks[name] = told(f"/root/price.sh caller clock {address}")
        print(f"     the fastest question and answer, the caller to the {name} machine: {clocks[name].get('fastest_there_and_back_ms')} ms", flush=True)
    keep("clocks.json", [clocks])
    if any("ahead_ns" not in clock for clock in clocks.values()):
        # Kept before the machines are taken down: without it nothing says afterwards why they were silent.
        with open(f"{out}/evidence.txt", "w", encoding="utf-8") as f:
            f.write(on_server("/root/price.sh evidence"))
        on_server("/root/price.sh undo")
        raise SystemExit(3)

    def way(target, address, mode, what):
        if target == "strict":
            on_server("/root/price.sh mode " + mode)
            time.sleep(1)
        # The machine's clock is asked again before each mode: the two clocks do not go at the same pace, and
        # some minutes apart they differ by milliseconds. In a strict machine the question itself waits at the
        # gate, so there the split into "into" and "out of" is only as good as half its fastest answer.
        again = told(f"/root/price.sh caller clock {address}")
        if "ahead_ns" in again:
            clocks[target] = again
        on_server("/root/price.sh counted begin")
        row = told(f"/root/price.sh caller measure {address} 3000 300 {clocks[target]['ahead_ns']}")
        row["clock_known_to_ms"] = round(clocks[target]["fastest_there_and_back_ms"] / 2, 3)
        row["kvm"] = told("/root/price.sh counted end")
        row["answers"] = told(f"/root/price.sh caller rate {address} 5 16")
        # How much leaves with one instant: the bytes of the transfer by the instants during it.
        before = told("/root/price.sh went " + mode) if target == "strict" else {}
        row["bulk"] = told(f"/root/price.sh caller bulk {address} 256 20")
        if target == "strict":
            after = told("/root/price.sh went " + mode)
            instants = after.get("lines", 0) - before.get("lines", 0)
            row["bulk"]["instants"] = instants
            row["bulk"]["frames_opened"] = after.get("frames", 0) - before.get("frames", 0)
            if instants > 0 and "got_MiB" in row["bulk"]:
                row["bulk"]["KiB_an_instant"] = round(row["bulk"]["got_MiB"] * 1024 / instants, 2)
        # One large answer, as the machine is, and with its Linux told to send 64 segments as one at least:
        # another builder's notes say that a guest whose answers are held sends a large one in pieces of
        # four segments, and that this setting changes it. The setting is put back after.
        row["large"] = told(f"/root/price.sh caller large {address} 300000 20")
        was = told(f"/root/price.sh caller setting {address} 64")
        row["tso_segs"] = was
        if isinstance(was.get("stood"), int):
            row["large_with_64_segments"] = told(f"/root/price.sh caller large {address} 300000 20")
            # A number, made from digits alone: nothing that the machine wrote reaches the server's command.
            row["tso_segs_back"] = told(f"/root/price.sh caller setting {address} {int(was['stood'])}")
        row.update({"machine": target, "mode": mode, "what": what})
        if target == "strict":
            row["stopping_and_starting"] = told("/root/price.sh went " + mode)
            # Pages that the list told, in all, for the modes that ask it: the stand-in writes them down.
            row["pages_told"] = row["stopping_and_starting"].get("pages")
        keep("ways.jsonl", [row])
        print(f"     {what}:\n       {row.get('back')} of {row.get('sent')} echoes back in {row.get('took_s')} s; into the machine {row.get('into_ms_middle')} ms (worst 1 in 100: {row.get('into_ms_worst_1_in_100')}), out of it {row.get('out_ms_middle')} ms ({row.get('out_ms_worst_1_in_100')}); a line and its answer {row.get('line_ms_middle')} ms ({row.get('line_ms_worst_1_in_100')}); {row['answers'].get('answers_a_second')} answers a second with 16 questions on the way; {row['bulk'].get('MiB_a_second')} MiB a second out of it on one connection ({row['bulk'].get('got_MiB')} MiB in {row['bulk'].get('seconds')} s{', ' + str(row['bulk'].get('KiB_an_instant')) + ' KiB an instant over ' + str(row['bulk'].get('instants')) + ' instants' if 'instants' in row['bulk'] else ''}); KVM fixed {row['kvm'].get('faults_fixed')} faults", flush=True)
        print(f"       one answer of 300,000 bytes: {row['large'].get('ms_middle')} ms (worst 1 in 100: {row['large'].get('ms_worst_1_in_100')}), {row['large'].get('answered')} of {row['large'].get('asked')}; with tcp_min_tso_segs=64 in the machine (it was {row['tso_segs'].get('stood')}): {row.get('large_with_64_segments', {}).get('ms_middle')} ms ({row.get('large_with_64_segments', {}).get('ms_worst_1_in_100')})", flush=True)
        return row

    # PRICE_MODES names the modes of the strict machine to run, with ; between them, when not all are wanted.
    import os

    only = [name.strip() for name in os.environ.get("PRICE_MODES", "").split(";") if name.strip()]
    rows = [way("plain", plain, "nothing", "the machine that is not strict")]
    for mode, what in (
        ("pump", "strict: an instant when output waits, and the gate opened 1,000 us after it; the list of written pages is not asked"),
        ("pump listed", "strict: an instant when output waits, the list of written pages asked at it, the gate opened 1,000 us after it: what a saver does, without the copy"),
        ("pump listed 2000", "strict: an instant when output waits, the list of written pages asked at it, the gate opened 2,000 us after it"),
        ("pump listed 5000", "strict: an instant when output waits, the list of written pages asked at it, the gate opened 5,000 us after it"),
        ("pump listed 10000", "strict: an instant when output waits, the list of written pages asked at it, the gate opened 10,000 us after it"),
        ("pump listed 20000", "strict: an instant when output waits, the list of written pages asked at it, the gate opened 20,000 us after it"),
        ("still 2000 unlisted", "strict: an instant every 2,000 us by a clock, the list not asked"),
        ("still 2000", "strict: an instant every 2,000 us by a clock, the list asked"),
        ("still 20000", "strict: an instant every 20,000 us by a clock, the list asked"),
    ):
        if not only or mode in only:
            rows.append(way("strict", strict, mode, what))
    rows.append(way("plain", plain, "nothing", "the machine that is not strict, once more at the end"))

    # One packet that comes in while the strict machine stands.
    on_server("/root/price.sh mode pump")
    time.sleep(1)
    ones = []
    for number in range(10):
        on_server("/root/price.sh stand")
        answer = {}

        def ask(number=number, answer=answer):
            answer.update(told(f"/root/price.sh caller one {strict} {number} 4"))

        asking = threading.Thread(target=ask)
        began = time.monotonic()
        asking.start()
        time.sleep(1.5)
        on_server("/root/price.sh go")
        went = (time.monotonic() - began) * 1000
        asking.join()
        answer["order_to_go_on_returned_about_ms_after_the_caller_was_asked"] = round(went)
        ones.append(answer)
    keep("one-packet.jsonl", ones)
    came = [row for row in ones if row.get("answered_ms_after_it_was_sent") is not None]
    print(f"     one packet that came in while the strict machine stood, 10 times: answered without another packet {len(came)} times", flush=True)

    with open(f"{out}/running-after.txt", "w", encoding="utf-8") as f:
        f.write(on_server("/root/price.sh running"))
    with open(f"{out}/undone.txt", "w", encoding="utf-8") as f:
        f.write(on_server("/root/price.sh undo"))
    if rows[0].get("back") != rows[0].get("sent"):
        bad.append("echoes are lost on the machine that is not strict")
        print("NOT  each echo comes back from the machine that is not strict")
    if missing:
        print(f"INCOMPLETE  {len(missing)} things could not be asked: the round proves nothing where they are missing")
    raise SystemExit(1 if bad else 3 if missing else 0)


def facts(folder, commit, run):
    import os

    name = os.path.basename(folder)
    made = []

    def fact(which, value, unit, n, worst_of):
        made.append({"id": f"{name}-{which}", "value": value, "unit": unit, "n": n, "worst": worst_of, "commit": commit, "run": run})

    seen = {}
    with open(f"{folder}/ways.jsonl", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            key = f"{row['machine']}-{row['mode'].replace(' ', '-')}"
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > 1:
                key += f"-{seen[key]}"
            what = row["what"]
            fact(f"{key}-into", row["into_ms_middle"], f"ms into the machine, middle; {what}", row["back"], row["into_ms_worst_1_in_100"])
            fact(f"{key}-out", row["out_ms_middle"], f"ms out of the machine, middle; {what}", row["back"], row["out_ms_worst_1_in_100"])
            fact(f"{key}-echo", row["echo_ms_middle"], f"ms for an echo there and back, middle; {what}", row["back"], row["echo_ms_worst_1_in_100"])
            fact(f"{key}-line", row["line_ms_middle"], f"ms for a line and its answer, middle; {what}", row["lines_answered"], row["line_ms_worst_1_in_100"])
            fact(f"{key}-back", row["back"], f"echoes that came back; {what}", row["sent"], row["sent"] - row["back"])
            if "answers_a_second" in row.get("answers", {}):
                fact(f"{key}-answers", row["answers"]["answers_a_second"], f"answers a second with 16 questions on the way; {what}", int(row["answers"]["seconds"]), row["answers"]["half_seconds_without_any"])
            if row.get("bulk", {}).get("MiB_a_second") is not None:
                fact(f"{key}-bulk", row["bulk"]["MiB_a_second"], f"MiB a second out of the machine on one connection; {what}", row["bulk"]["got_MiB"], row["bulk"]["seconds"])
            if row.get("bulk", {}).get("KiB_an_instant") is not None:
                fact(f"{key}-bulk-instant", row["bulk"]["KiB_an_instant"], f"KiB that left with one instant of that transfer, in the mean; {what}", row["bulk"]["instants"], row["bulk"]["frames_opened"])
            for which, words in (("large", "as the machine is"), ("large_with_64_segments", "with net.ipv4.tcp_min_tso_segs=64 in the machine")):
                answers = row.get(which, {})
                if answers.get("ms_middle") is not None:
                    fact(f"{key}-{which.replace('_', '-')}", answers["ms_middle"], f"ms for one answer of 300,000 bytes on one connection, middle, {words}; {what}", answers["answered"], answers["ms_worst_1_in_100"])
            if "faults_fixed" in row.get("kvm", {}):
                fact(f"{key}-faults", row["kvm"]["faults_fixed"], f"faults that KVM fixed while 3,000 echoes and 200 lines ran; {what}", row["sent"], row["kvm"]["pages_in_them"])
            if "faults_taken" in row.get("kvm", {}):
                fact(f"{key}-faults-taken", row["kvm"]["faults_taken"], f"faults that KVM took while 3,000 echoes and 200 lines ran; {what}", row["sent"], row["kvm"]["faults_taken"])
    try:
        with open(f"{folder}/one-packet.jsonl", encoding="utf-8") as f:
            ones = [json.loads(line) for line in f if line.strip()]
        came = [row for row in ones if row.get("answered_ms_after_it_was_sent") is not None]
        fact("one-packet-answered", len(came), "times one packet that came in while the strict machine stood was answered without another packet", len(ones), len(ones) - len(came))
    except FileNotFoundError:
        pass
    with open(f"{folder}/facts.txt", "w", encoding="utf-8", newline="\n") as f:
        for one_fact in made:
            f.write("FACT " + json.dumps(one_fact) + "\n")
    print(f"{len(made)} facts")


if __name__ == "__main__":
    if sys.argv[1] == "caller":
        caller(sys.argv[2], sys.argv[3:])
    elif sys.argv[1] == "facts":
        facts(sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4])
    else:
        cut = sys.argv.index("--")
        main(sys.argv[1], sys.argv[cut + 1:])
