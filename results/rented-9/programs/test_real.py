# SPDX-License-Identifier: Apache-2.0
"""The steps of real.py with every call to a server replaced: does each path run to its end, and does each stop where it has to? No server is asked"""
import json, shutil, socket, struct, subprocess, sys, tempfile, time, types
from pathlib import Path
sys.argv = ["real.py"]
import real
import beacon
from elsewhere import now
ON = real.on
real.PROTECTED, real.LOOKS_FOR, real.LONGER = 2, 1, 3
SAID = {"part": "row", "what": "run", "without": "second", "server": "2", "desk": "2", "servers": ["2"], "caller": "192.0.2.1", "beacon": None, "hours": None, "seed": None}


class Conn:
    def __init__(self, name): self.NAME, self.port, self.ended, self.at, self.own, self.ident = name, 1, None, [now()], types.SimpleNamespace(wrong=None, count=5, looks=3, up=9.0, who=("a", "b")), None
    def longest(self, a, b): return 1700.0, now()
    def forget(self, p): pass


NOTE = "note: this server has no picture of its own until it is restarted: card 0000:07:00.0 (1002:13c0) could not be reset after the crash, so it is kept off the bus and gets no driver\n"
QUIET, DRIVER = "0000:07:00.0 0x1002 0x13c0 bus 0 none\n0000:07:00.2 0x1022 0x1649 bus 1 ccp\n", "0000:07:00.0 0x1002 0x13c0 bus 0 amdgpu\n"
ICE = "[    0.93] ice 0000:01:00.0: PTP init successful\n[    0.95] ice 0000:01:00.1: PTP failed -95\n[    1.0] a line of something else\n"


def play(part, rounds, says=None, falls=None, devices=lambda n: QUIET, override=lambda n: "off-until-the-restart\n", kernel=lambda n: ICE, orders="", sha="aa", last=None, mem=lambda n: (0, ["END: ok"]),
         whole=lambda n: [], load=None, unheard=False, mine="0\n"):
    folder = Path(tempfile.mkdtemp()); (folder / "looks").mkdir(); (folder / "f").mkdir()
    real.ORDERS = folder / "orders.txt"; real.ORDERS.write_text(orders)
    args = types.SimpleNamespace(**{**SAID, "part": part}, rounds=rounds, last=last or time.time() + 99)
    row = real.Real(folder / "f", args); row.asks = None
    row.caller, row.listener = Conn("asks"), Conn("listens"); row.watched = [row.caller, row.listener]
    row.facts = {"A": dict(worker="w")}; row.machine = "m"
    state = dict(crashes=0, looked=[], works=[])

    def on(n, command, seconds=60, **more):
        if command == real.DEVICES: return devices(state["crashes"])
        if command.startswith("cd /run/raise && if [ -e "): return "[]"
        if command.startswith("dmesg | grep -v"): return kernel(state["crashes"])
        if command.endswith("driver_override"): return override(state["crashes"])
        if "raise status" in command: return says(state)
        if "dmesg" in command: return "9 s after this Linux woke\nccp: tee enabled\n"
        if command.startswith("sha256sum"): return sha + "  -\n"
        if command.startswith("ls -d /usr/lib/raise"): return mine
        if command == "nproc": return "12\n"
        if "watchdog" in command or "python3 -I - restart" in command or command.startswith("python3 -I - off"): return "runs, 9 s left\n"
        if "/dev/kmsg" in command: state["mark"] = command; return ""
        if "kernel.panic" in command: state["panic"] = True; return ""
        raise AssertionError(command)
    real.on = on
    row.protected = lambda n: True
    def fell(n, processor):
        state["crashes"] += 1; row.crashed = True
        if falls and falls(state["crashes"]): raise real.Loss("the machine answers after the crash: not within 60 s")
        return now(), 1700, 1710, 1500, dict(answers=1, speaks=2, login=3)
    row.falls = fell
    row.loaded = lambda: (["yes"], True, 9.0)
    row.health = lambda w: "alive"; row.on_worker = lambda w: True; row.held = lambda *a: None; row.looked = lambda: None
    row.look = lambda number: (dict(processors=11, total_kb=20 << 20, grown=None, ways={}), whole(number), 1.0)
    row.ends = lambda n: 0; row.console = lambda n, begin: b"" if unheard else state.get("mark", "").encode()
    row.memory = lambda number, seconds, *plant: state["looked"].append(seconds); row.looked_at = lambda s: mem(state["crashes"])
    row.confirmed = lambda: (100 * (1 + len(state["works"])), 10 * (1 + len(state["works"])))
    def works(since, what):
        state["works"].append(what)
        if load and load(what): raise real.Loss(f"the connection to the loaded machine ended {what}")
    row.loaded_works = works
    said = None
    try:
        for number in range(1, rounds + 1): row.round(number, now(), 30)
    except (real.Loss, real.Incomplete) as error: said = f"{type(error).__name__}: {error}"
    return types.SimpleNamespace(said=said, state=state, orders=real.ORDERS.read_text().count("Z crash"), what=args.what, rounds=len(row.rounds), folder=folder / "f", row=row)


yes = lambda s: real.YES + "\nstatus 0\n"
no = lambda s: "protected against a crash of this server's Linux: no\nNOT PROTECTED: card x\nstatus 1\n"
noted = lambda s: real.YES + "\n" + NOTE + "status 0\n"


def port(given, fails=False):
    """The one step that opens a port, with a virtax that says whom it lets in"""
    calls, row = [], real.Real(Path(tempfile.mkdtemp()), types.SimpleNamespace(**SAID, rounds=1, last=0))
    def vx(*words, **more):
        calls.append(words[1])
        if words[1] == "release" and fails: raise RuntimeError("no answer")
        return {"id": "port-1", "from": given, "address": "192.0.2.2", "port": "7"}
    row.vx = vx
    try: said = str(row.port("m"))
    except real.Incomplete as error: said = str(error)
    return types.SimpleNamespace(said=said, calls=calls, made=row.made)


def ended(part, lost, said):
    """The end of the load: the program that asks has stopped and wrote this"""
    folder = Path(tempfile.mkdtemp()); row = real.Real(folder, types.SimpleNamespace(**{**SAID, "part": part}, rounds=1, last=0)); row.load = folder / "load"; row.load.mkdir()
    row.asks = types.SimpleNamespace(wait=lambda *a: 0, kill=lambda: None)
    if said is not None: (row.load / "ask.json").write_text(json.dumps(said))
    try: row.stop_the_load(lost)
    except real.Loss as error: return types.SimpleNamespace(said=f"Loss: {error}", left=(folder / "left.txt").exists(), word=(row.load / "word.txt").read_text())
    return types.SimpleNamespace(said=None, left=(folder / "left.txt").exists(), word=(row.load / "word.txt").read_text())


def taken_away():
    """Both machines are taken away at the end, each waited for by its own name"""
    row = real.Real(Path(tempfile.mkdtemp()), types.SimpleNamespace(**SAID, rounds=1, last=0)); row.machine, row.loaded_machine = "mch_asked", "mch_load"; phase, seen = {"mch_asked": "running", "mch_load": "running"}, []
    row.get = lambda: dict(phase=phase[row.machine])
    def vx(*words, **more):
        seen.append(words[:3])
        if words[1] == "stop": phase[words[2]] = "stopped"
    row.vx = vx; began = time.time()
    for one in ("mch_load", "mch_asked"): row.undo("machine", "remove", one)
    return types.SimpleNamespace(said=row.machine, seen=seen, took=time.time() - began)


def moment(befores):
    """Which draw is used, when the beacon says these words before the time of each round"""
    folder = Path(tempfile.mkdtemp()); (folder / "b").mkdir(); row = real.Real(folder, types.SimpleNamespace(**{**SAID, "beacon": folder / "b"}, rounds=1, last=0)); said = list(befores)
    def draw(at, number, still):
        for one in ("asks", "came"): (at / f"{number}.{one}").write_text("{}")
        return time.time() + 5, dict(crash=number, before=said.pop(0), processor=7, round=len(befores) - len(said))
    was, beacon.draw = beacon.draw, draw
    try: due, processor = row.moment(3, 0); word = processor
    except real.Incomplete as error: word = str(error)
    finally: beacon.draw = was
    lines = lambda name: [json.loads(l)["round"] for l in (folder / name).read_text().splitlines()] if (folder / name).exists() else []
    return types.SimpleNamespace(said=word, used=lines("draws.jsonl"), unused=lines("unused-draws.jsonl"), left=sorted(p.name for p in (folder / "b").iterdir()))


def at_the_end(lost, said):
    """The whole end of a part, and what the end below it is told"""
    folder = Path(tempfile.mkdtemp()); row = real.Real(folder, types.SimpleNamespace(**SAID, rounds=1, last=0)); row.load = folder / "load"; row.load.mkdir(); (row.load / "ask.json").write_text(json.dumps(said))
    row.asks, below = types.SimpleNamespace(wait=lambda *a: 0, kill=lambda: None), []
    has, was = "end" in vars(real.chain.Row), real.chain.Row.end; real.chain.Row.end = lambda self, lost: below.append(lost) or ""
    try: row.end(lost)
    finally: setattr(real.chain.Row, "end", was) if has else delattr(real.chain.Row, "end")
    return types.SimpleNamespace(said=below, stopped=(folder / "stopped.txt").read_text() if (folder / "stopped.txt").exists() else None)


def waits(step):
    row = real.Real(Path(tempfile.mkdtemp()), types.SimpleNamespace(**SAID, rounds=1, last=0))
    return row.until("something", step, 5, 0.01)


def again(failed, command, error="x on a server: exit 255: Connection reset", waiting=False):
    """An order whose login fails so many times"""
    calls = []
    def once(server, command, seconds, **more):
        calls.append(more)
        if len(calls) <= failed: raise RuntimeError(error)
        return "fine"
    its = lambda: ON("2", command, once=once, input="a program")
    try: said = waits(its) if waiting else its()
    except (RuntimeError, real.Incomplete) as wrong: said = f"RuntimeError: {wrong}"
    return types.SimpleNamespace(said=said, calls=calls)


def takes(source, target, sport, dport, protocol=6, part=0, words=5, ports=(33757,), peer="198.51.100.7"):
    """Whether the rules for Linux take this packet: they are worked through here one by one"""
    head = bytes([0x40 | words, 0]) + bytes(4) + struct.pack(">H", part) + bytes([47, protocol, 0, 0]) + socket.inet_aton(source) + socket.inet_aton(target) + bytes((words - 5) * 4)
    data = head + struct.pack(">HH", sport, dport) + bytes(16)
    code, at, a, x = real.between(int.from_bytes(socket.inet_aton(peer), "big"), list(ports)), 0, 0, 0
    code = [struct.unpack_from("HBBI", code, n) for n in range(0, len(code), 8)]
    while True:
        op, yes, no, k = code[at]; at += 1
        if op == 0x28: a = 0x800 if k == 0xFFFFF000 else int.from_bytes(data[k:k + 2], "big")
        elif op == 0x48: a = int.from_bytes(data[x + k:x + k + 2], "big")
        elif op == 0x30: a = data[k]
        elif op == 0x20: a = int.from_bytes(data[k:k + 4], "big")
        elif op == 0xB1: x = (data[k] & 15) * 4
        elif op == 0x15: at += yes if a == k else no
        elif op == 0x45: at += yes if a & k else no
        elif op == 6: return k
        else: raise ValueError(op)


def draws(*befores_of_unused, wrong=False):
    """draws.py in the place that it has in the repository"""
    root = Path(tempfile.mkdtemp()); (root / "tests/chain").mkdir(parents=True); (root / "results/r/programs").mkdir(parents=True); (root / "results/r/row").mkdir()
    shutil.copy(here.parent / "tests/chain/beacon.py", root / "tests/chain"); shutil.copy(here.parent / "draws.py", root / "results/r/programs")
    at, (pause, processor) = time.time(), beacon.drawn("ab" * 48); number = beacon.named(at)
    line = lambda before, more=0: json.dumps(dict(crash=1, named=at, due=beacon.due(number), pause=pause, processor=processor + more, round=number, signature="ab" * 48, before=before, missed=0, came=beacon.due(number) + 1)) + "\n"
    (root / "results/r/row/draws.jsonl").write_text(line(425, wrong))
    if befores_of_unused: (root / "results/r/row/unused-draws.jsonl").write_text("".join(map(line, befores_of_unused)))
    done = subprocess.run([sys.executable, "-B", "results/r/programs/draws.py", "results/r/row"], cwd=root, capture_output=True, text=True)
    return types.SimpleNamespace(said=done.stdout + done.stderr, code=done.returncode)


good = dict(end="whole", processes=1, wrong=0, confirmed=90, written=90, rows=90, direct=1, mib=7)
ours = ["192.0.2.1/32"]
here = Path(real.__file__).parent / "RAISE"; was = here.read_text() if here.exists() else None; here.write_text("aa\n")
try:
    cases = [("a row of 21 that holds", play("row", 21, yes), lambda r: r.said is None and r.orders == 21 == r.rounds),
             ("the look at the memory is the long one after 10, 20 and the last", play("row", 21, yes), lambda r: [n for n, s in enumerate(r.state["looked"], 1) if s == 3] == [10, 20, 21] and len(r.state["looked"]) == 21),
             ("the load is asked before the crash, after it and at the end of the round", play("row", 1, yes), lambda r: r.state["works"] == ["before crash 1", "after crash 1", "since crash 1"]),
             ("the card's lines are kept, both ports, nothing else", play("row", 1, yes), lambda r: (r.folder / "after-1-card.txt").read_text() == "".join(ICE.splitlines(True)[:2])),
             ("a log without a line of the card says so", play("row", 1, yes, kernel=lambda n: "x\n"), lambda r: (r.folder / "after-1-card.txt").read_text() == "(no line)\n"),
             ("not protected again", play("row", 6, no), lambda r: r.said.startswith("Loss: the server is not protected 2 s after crash 1: NOT PROTECTED: card x") and r.orders == 1),
             ("a server that is not whole ends the row, and its line is written", play("row", 6, yes, whole=lambda n: ["a drive is gone"] if n == 3 else []), lambda r: r.said == "Loss: the server is not whole after crash 3: a drive is gone" and r.orders == 3 == r.rounds + 1 and "NOT WHOLE: a drive is gone" in (r.folder / "rounds.txt").read_text()),
             ("a wrong byte in the server's memory", play("row", 6, yes, mem=lambda n: (1, ["END: 1 pieces wrong"]) if n == 2 else (0, ["END: ok"])), lambda r: "own memory after crash 2" in r.said and r.orders == 2),
             ("a look at the memory that was not made", play("row", 6, yes, mem=lambda n: (2, ["NOT LOOKED"])), lambda r: "NOT LOOKED" in r.said and r.orders == 1),
             ("the login of the look failed twice, and the third look counts", play("row", 1, yes, mem=lambda n, codes=[255, 255, 0]: (codes.pop(0), ["END: ok"])), lambda r: r.said is None and len(r.state["looked"]) == 3),
             ("the login of the look failed three times", play("row", 1, yes, mem=lambda n: (255, [])), lambda r: "own memory after crash 1: 255" in r.said and len(r.state["looked"]) == 3),
             ("the load ends with crash 2", play("row", 6, yes, load=lambda w: w == "after crash 2"), lambda r: r.said == "Loss: the connection to the loaded machine ended after crash 2" and r.orders == 2),
             ("the load is gone before crash 2: nothing more is ordered", play("row", 6, yes, load=lambda w: w == "before crash 2"), lambda r: "before crash 2" in r.said and r.orders == 1),
             ("a device kept off gets its driver in the next Linux", play("row", 6, lambda s: real.YES + "\n" + (NOTE if s["crashes"] == 1 else "") + "status 0\n", devices=lambda n: QUIET if n == 1 else DRIVER), lambda r: "after crash 2 the devices" in r.said and r.orders == 2),
             ("a device kept off comes onto the bus without a driver", play("row", 6, noted, devices=lambda n: QUIET if n < 3 else QUIET.replace("bus 0", "bus 1")), lambda r: "after crash 3 the devices" in r.said),
             ("no override after crash 1 is told only", play("row", 6, yes, override=lambda n: "(null)\n" if n == 1 else "off-until-the-restart\n"), lambda r: r.said is None and r.rounds == 6),
             ("no override after crash 2", play("row", 6, yes, override=lambda n: "(null)\n" if n == 2 else "off-until-the-restart\n"), lambda r: "after crash 2" in r.said and "driver_override" in r.said),
             ("a line of amdgpu after crash 3", play("row", 6, yes, kernel=lambda n: "[    4.9] amdgpu 0000:07:00.0: Fatal error during GPU init\n" if n == 3 else "x\n"), lambda r: "after crash 3" in r.said and "graphics" in r.said),
             ("the USB controller died after crash 2", play("row", 6, yes, kernel=lambda n: "[    6.1] xhci_hcd 0000:07:00.4: HC died; cleaning up\n" if n == 2 else "x\n"), lambda r: "after crash 2" in r.said and "USB" in r.said),
             ("a device kept off stays off", play("row", 6, noted), lambda r: r.said is None and r.rounds == 6),
             ("the hundredth is allowed", play("row", 1, yes, orders="t crash 1 of 100, row, on\n" * 99 + "t crash 1 of 1, plain, on\n" * 3), lambda r: r.said is None),
             ("one more is not", play("row", 1, yes, orders="t crash 1 of 100, row, on\n" * 100), lambda r: "100 crashes were ordered already" in r.said and r.orders == 0),
             ("too late", play("row", 1, yes, last=time.time() - 1), lambda r: "the last hour is over" in r.said and r.orders == 0),
             ("another build", play("row", 1, yes, sha="bb"), lambda r: "another build" in r.said and r.orders == 0),
             ("virtax alone: the crash loses the machine, and the server starts by itself", play("plain", 1, falls=lambda n: True), lambda r: r.said.startswith("Loss: the machine answers") and r.orders == 1 and r.what == "control" and r.state["panic"]),
             ("virtax alone, and a part of mine is still there", play("plain", 1, mine="/usr/lib/raise\n0\n"), lambda r: "another build" in r.said and r.orders == 0),
             ("virtax alone, and a second Linux waits", play("plain", 1, mine="1\n"), lambda r: "another build" in r.said and r.orders == 0),
             ("a fourth crash of virtax alone is not allowed", play("plain", 1, orders="t crash 1 of 1, plain, on\n" * 3), lambda r: "3 crashes were ordered already" in r.said and r.orders == 0),
             ("a port for this caller alone is kept", port(ours), lambda r: r.calls == ["allocate"] and r.made == [("port", "release", "port-1")]),
             ("a port open to everybody is released before the end", port(["0.0.0.0/0"]), lambda r: r.calls == ["allocate", "release"] and r.made == [] and "it is released" in r.said),
             ("a port without a list too", port(None), lambda r: r.calls == ["allocate", "release"]),
             ("a port that cannot be released is named", port(None, True), lambda r: "STILL OPEN" in r.said and len(r.made) == 1),
             ("the load held to the end", ended("row", None, good), lambda r: r.said is None and r.word.startswith("HELD 90 numbers") and not r.left),
             ("a number that was confirmed is not on the disk", ended("row", None, good | dict(rows=89)), lambda r: r.said.startswith("Loss: the load: LOST 90 numbers were confirmed, 89")),
             ("a wrong row on the disk", ended("row", None, good | dict(wrong=1)), lambda r: "1 of them wrong" in r.said),
             ("two starts of its program", ended("row", None, good | dict(processes=2)), lambda r: "2 programs answered" in r.said),
             ("the disk was not read past the memory", ended("row", None, good | dict(direct=0)), lambda r: "NOT KNOWN" in r.said),
             ("its program wrote nothing", ended("row", None, None), lambda r: "wrote nothing" in r.said),
             ("after a loss its word is kept and the loss is told as it was", ended("row", "x", good | dict(end="EOFError()")), lambda r: r.said is None and r.word.startswith("LOST the connection ended")),
             ("virtax alone: its connection ended, as it has to", ended("plain", "x", good | dict(end="EOFError()")), lambda r: r.said is None and not r.left),
             ("virtax alone, and its connection did not end: that is written down", ended("plain", "x", good), lambda r: r.left),
             ("a load that is wrong at the very end: the rest of the end is told of it, so that it fetches all", at_the_end(None, good | dict(rows=89)), lambda r: len(r.said) == 1 and r.said[0].startswith("LOST at the end") and "89 are on the disk" in r.stopped),
             ("a load that held: the rest of the end is told of no loss", at_the_end(None, good), lambda r: r.said == [None] and r.stopped is None),
             ("after another loss the rest of the end is told of that one", at_the_end("x", good | dict(end="EOFError()")), lambda r: r.said == ["x"] and r.stopped is None),
             ("two failed logins, and the order goes through with its program", again(2, "nproc"), lambda r: r.said == "fine" and r.calls == [dict(input="a program")] * 3),
             ("three failed logins are an error", again(3, "nproc"), lambda r: r.said.startswith("RuntimeError") and len(r.calls) == 3),
             ("an order that fails by itself is not given again", again(1, "nproc", "nproc on a server: exit 1: no"), lambda r: r.said.startswith("RuntimeError") and len(r.calls) == 1),
             *((f"never given again: {order}", again(1, order), lambda r: len(r.calls) == 1) for order in ("taskset -c 3 sh -c 'echo c > /proc/sysrq-trigger'", "vx 'machine' 'create' 'dsk_1' --json", "vx 'port' 'allocate' 'ports' --json", "vx 'disk' 'copy' 'dsk_1' --json", "vx 'machine' 'remove' 'm' --json")),
             ("a step that waits asks again by itself, without a pause", again(9, "nproc", waiting=True), lambda r: r.said == "fine" and len(r.calls) == 10 and real.WAITS == [0]),
             *((f"the packets: {name}", takes(*its), lambda k, taken=taken: k == (120 if taken else 0)) for name, taken, its in (
                 ("the machine answers", True, ("198.51.100.7", "192.0.2.1", 31022, 33757)), ("the caller asks", True, ("192.0.2.1", "198.51.100.7", 33757, 31022)),
                 ("a stranger knocks at the port", False, ("203.0.113.9", "192.0.2.1", 61000, 33757)), ("Linux tells the stranger no", False, ("192.0.2.1", "203.0.113.9", 33757, 61000)),
                 ("another connection between the two", False, ("192.0.2.1", "198.51.100.7", 40000, 22)), ("no TCP", False, ("198.51.100.7", "192.0.2.1", 31022, 33757, 17)),
                 ("a later piece of a packet", False, ("198.51.100.7", "192.0.2.1", 31022, 33757, 6, 5)), ("a longer head", True, ("198.51.100.7", "192.0.2.1", 31022, 33757, 6, 0, 8)))),
             ("the port gives the rules the address of the server", (port(ours), real.packets.only([7]) == real.between(int.from_bytes(bytes([192, 0, 2, 2]), "big"), [7])), lambda r: r[1]),
             ("a question to virtax is given again", again(1, "vx 'machine' 'get' 'm' --json"), lambda r: r.said == "fine"),
             ("draws.py runs in the place that it has in the repository", draws(), lambda r: r.code == 0 and "1 draws, 0 wrong" in r.said),
             ("draws.py names a round that was not used", draws(200, "URLError"), lambda r: r.code == 0 and r.said.count("not used, before crash 1") == 2),
             ("draws.py: a round that could have been used", draws(425), lambda r: r.code == 1 and "said 425 before its time. WRONG" in r.said),
             ("draws.py: another processor than the drawn one", draws(wrong=True), lambda r: r.code == 1 and "the processor is another one" in r.said),
             ("both machines are taken away, each by its own name", taken_away(), lambda r: r.seen == [("machine", "stop", "mch_load"), ("machine", "remove", "mch_load"), ("machine", "stop", "mch_asked"), ("machine", "remove", "mch_asked")] and r.said == "mch_asked" and r.took < 5),
             ("a round that is not there yet is used", moment([425]), lambda r: r.said == 7 and r.used == [1] and r.unused == []),
             ("a round that the beacon has too early is not used, and the next one is", moment([200, "URLError", 425]), lambda r: r.said == 7 and r.used == [3] and r.unused == [1, 2] and "3.asks" in r.left and "3-unused-0.came.kept" in r.left),
             ("when the beacon never says it, nothing is crashed", moment([200] * 20), lambda r: r.said.startswith("no crash 3") and r.used == []),
             ("the processor is drawn of 12", [beacon.drawn("%064x" % n)[1] for n in range(400)], lambda r: set(r) == set(range(12)))]
    real.LOOKS_FOR = 1
finally:
    here.write_text(was) if was is not None else here.unlink()
red = 0
for name, result, right in cases:
    try: fine = bool(right(result))
    except Exception as error: fine, result = False, f"{type(error).__name__}: {error}; {getattr(result, 'said', result)}"
    red += not fine; print("ok " if fine else "RED", name, "" if fine else getattr(result, "said", result))
print(f"{len(cases)} cases, {red} RED"); sys.exit(bool(red))
