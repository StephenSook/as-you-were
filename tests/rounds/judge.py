"""Decide from the caller's files. Missing evidence cannot erase a violation.

Each check below looks at one thing and names what it finds. README.md says which file and field each
one reads. recheck.go holds the same checks under the same names, written a second time."""
from hashlib import sha256
import json
import re
from pathlib import Path
from typing import Literal

if __package__:
    from . import packets, witness as w
    from .bars import BARS
    from .faults import CHANGE, SUITES, catalog, lives, planted_line, schedule
    from .witness import BOOT, DIGEST, IDENTITY, Missing, Violation, fresh_pulse, meeting, unique_fields, waiting
    from .work import BLOCK, advance, record, sha
else:
    import packets
    import witness as w
    from bars import BARS
    from faults import CHANGE, SUITES, catalog, lives, planted_line, schedule
    from witness import BOOT, DIGEST, IDENTITY, Missing, Violation, fresh_pulse, meeting, unique_fields, waiting
    from work import BLOCK, advance, record, sha

Verdict = Literal["PASS", "FAIL", "INCOMPLETE", "INVALID"]
OUTCOMES = ("PASS", "FAIL", "INCOMPLETE", "INVALID")
# What a judge says besides the verdict. It goes into the line of the round.
SAID = ("reasons", "confirmed", "on_disk", "waited_ms", "silence_ms", "met_by", "next_wait_ms", "next_wait_at_ms",
        "next_wait_by", "new_connection_ms", "resent", "rig")
RECOVERY = w.RECOVERY
# The test server died of the computer under it, not of a planted crash.
FAULT = re.compile(BARS["server_fault"])
# The forms of a round's files that count, and the one that is written today. A round in an older form counts for
# nothing. What form 5 did not say yet is asked of form 6 only (README.md, "Two forms").
OLDEST, SCHEMA = 5, 6
# The releases of virtax that count, each with the commit that its `vx` names.
VIRTAX = BARS["releases"]
# What shows that it is one and the same server all the time. A virtual one is a process of the computer
# under it. A real one has an address and a host key, and another server that hears its console.
RIGS = {"qemu": ("qemu_pid", "start_ticks", "end_ticks"),
        "metal": ("server_id_before", "server_id_after", "listener_id_before", "listener_id_after",
                  "listener_boot_before", "listener_boot_after")}
KERNEL = re.compile(BARS["guest_kernel"])
FILES = ("events.jsonl", "caller.jsonl", "guest.jsonl", "tcp.jsonl", "meta.json", "verdict.json")
TCP = ("from_caller", "from_guest")  # The two connections, by who opened them.


def totals(verdicts):
    counts = dict.fromkeys(OUTCOMES, 0)
    for verdict in verdicts:
        counts[verdict] += 1
    return counts


def platform_faults(console):
    return [m[0] for m in FAULT.finditer(console)]


def read(path):
    rows = []
    try:
        if path.is_symlink() or not path.is_file():
            return [], False
        with path.open("rb") as f:
            for line in f:
                if not line.endswith(b"\n"):
                    return rows, False
                obj = json.loads(line, object_pairs_hook=unique_fields)
                if not isinstance(obj, dict):
                    return rows, False
                rows.append(obj)
    except (OSError, ValueError, RecursionError):
        return rows, False
    return rows, bool(rows)


def text(path, reason="missing_console"):
    if path.is_symlink() or not path.is_file():
        raise Missing(reason)
    return path.read_text(errors="replace")


def release(line, takeover=False, build=None):
    """The release of virtax that this line of `vx` names, or None if it does not count. A build of
    ours names the release that it was made from and our commit, which has to be `build`. It may take
    over and is no control."""
    m = re.fullmatch(r"vx ([0-9.]+)(?:\+ayw\.([0-9a-f]{8,40}))?, built from ([0-9a-f]{40})\.", line)
    if not m or m[1] not in VIRTAX:
        return None
    right = takeover and m[3] == build and build.startswith(m[2]) if m[2] else m[3] == VIRTAX[m[1]]
    return m[1] if right else None


def kind_of(meta):
    """The kind of the server, if the record has what belongs to it and nothing of the other kind."""
    kind = meta.get("rig")
    if not isinstance(kind, str) or RIGS.get(kind) != tuple(k for own in RIGS.values() for k in own if k in meta):
        return None
    right = {"qemu": lambda k, v: type(v) is int and v > 0,
             "metal": lambda k, v: isinstance(v, str) and (BOOT if "_boot_" in k else DIGEST).fullmatch(v)}[kind]
    return kind if all(right(k, meta[k]) for k in RIGS[kind]) else None


def form_of(meta):
    form = meta.get("schema")
    return form if type(form) is int else 0


def server_record(meta):
    return (form_of(meta) in range(OLDEST, SCHEMA + 1) and isinstance(meta.get("virtax"), str)
            and meta.get("post_notifiers") is False and kind_of(meta)
            and all(type(meta.get(k)) is int and meta[k] > 0 for k in ("server", "start_ns"))
            and meta["server"] <= 99
            and re.fullmatch(r"[0-9a-f]{32}", meta.get("event_id", ""))
            and all(isinstance(meta.get(k), str) and BOOT.fullmatch(meta[k])
                    for k in ("server_boot_before", "server_boot_after")))


class Round:
    def __init__(self, path):
        self.path = path
        read_all = [read(path / name) for name in FILES]
        self.lost = [name for name, (_, ok) in zip(FILES, read_all) if not ok]
        self.events, self.asked, self.answers, self.tcp, metas, results = [rows for rows, _ in read_all]
        self.meta = metas[0] if len(metas) == 1 else {}
        self.result = results[0] if len(results) == 1 else {}
        self.steps, self.stamps = {}, {}
        for e in self.events:
            if isinstance(e.get("step"), str) and isinstance(e.get("data"), dict):
                self.steps.setdefault(e["step"], e["data"])
                self.stamps.setdefault(e["step"], e.get("t_ms"))
        self.open = self.steps.get("open", {})
        self.case = self.meta.get("case")
        self.crash = self.case in ("panic", "change") or "panic" in self.steps
        self.pairs = list(zip(self.asked, self.answers))
        # The numbers as they follow from what the caller asked, never from what the guest says.
        self.chains = []
        try:
            chain = self.open["session"]
            for n, m in enumerate(self.asked, 1):
                chain = advance(chain, n, m["nonce"])
                self.chains.append(chain)
        except (KeyError, TypeError, ValueError):
            pass
        # What the guest's file has to be, as its length and hash, with none of them in it, with the first one, and so on.
        self.files = files_with(self.chains)
        self.waited = self.silence = self.met_by = self.met = None
        self.next = (None, None, None)
        try:
            if self.crash:
                panic = self.steps["panic"]
                self.waited, self.silence, self.met_by, self.met = meeting(
                    self.asked, [a["t_ms"] for a in self.answers], panic["asked_ms"], panic["seen_ms"],
                    self.stamps.get("kernel_changed"), self.stamps.get("traffic_stopped", self.stamps.get("stream")))
                self.next = next_wait(self.pairs, panic["asked_ms"], self.met)
        except (KeyError, TypeError, IndexError):
            pass  # Nothing shows that a request met the crash.
        self.newcomer = None
        try:
            self.newcomer = newcomer(self.steps["new_connection"], self.steps["panic"])
        except (KeyError, TypeError):
            pass  # Nobody new had an answer, or it is a round of an older form.
        self.resent = None
        try:
            self.resent = sum(self.tcp[-1][name]["resent"] for name in TCP)
        except (KeyError, TypeError, IndexError):
            pass
        self.looked = [self.steps["inspection"]] if "inspection" in self.steps else []
        self.probes = [(n, a["devices"]) for n, a in enumerate(self.answers, 1)
                       if (n == 1 or a.get("op") == "challenge") and isinstance(a.get("devices"), dict)]

    def step(self, name, reason):
        if name not in self.steps:
            raise Missing(reason)
        return self.steps[name]


def files_with(chains):
    whole = sha256()
    made = [[0, whole.hexdigest()]]
    for n, chain in enumerate(chains, 1):
        whole.update(record(chain))
        made.append([n * BLOCK, whole.hexdigest()])
    return made


def next_wait(pairs, ordered, met):
    """The longest wait after the order to crash beside the one that met it, when it began, counted from
    that order, and what waited. Only told, never judged: it shows whether the server was whole again."""
    waits = [(a["t_ms"] - m["t_ms"], m["t_ms"] - ordered, waiting(m)) for n, (m, a) in enumerate(pairs)
             if n != met and a["t_ms"] > ordered]
    return max(waits, key=lambda wait: wait[0], default=(None, None, None))


def newcomer(new, panic):
    """How long after the order to crash a new connection had an answer of the guest. Only told, never judged. One that
    began while the old Linux could still answer says nothing."""
    gone = panic["seen_ms"] + w.REST <= new["began_ms"] <= new["answered_ms"]
    return new["answered_ms"] - panic["asked_ms"] if gone else None


def every(items, check):
    """A gap in one row does not hide a violation in a later one."""
    gap = None
    for item in items:
        try:
            check(item)
        except Violation:
            raise
        except Missing as exc:
            gap = gap or exc
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            gap = gap or Missing("")
    if gap:
        raise gap


def each(*parts):
    every(parts, lambda part: part())


def files(r):
    if r.lost:
        raise Missing("missing_" + r.lost[0].split(".")[0])
    if not r.meta or not r.result:
        raise Missing("missing_meta")


def events(r):
    seen = set()
    last = [-1]

    def check(item):
        n, e = item
        step = e["step"]
        if step in seen or step in ("guest_error", "reconnect"):
            raise Violation("step_twice" if step in seen else step)
        seen.add(step)
        if type(e["t_ms"]) is not int or not isinstance(e["data"], dict):
            raise Missing("")
        if e["t_ms"] < last[0]:
            raise Violation("times_disagree")
        last[0] = e["t_ms"]
        if (e["line"], e["file"], e["kind"], e["text"]) != (n, "events.jsonl", "witness", step) or not {
                "count", "server"} <= e.keys():
            raise Missing("")
    every(enumerate(r.events, 1), check)


def compare(row, first):
    for k in sorted(IDENTITY):  # The boot ID comes first: it says the most.
        if k in row and k in first and row[k] != first[k]:
            raise Violation("guest_restarted" if k == "boot" else "identity_changed")
    if not IDENTITY <= row.keys() & first.keys():
        raise Missing("")


def same_guest(r):
    every(r.answers, lambda a: compare(a, r.open))


def new_connection(r):
    """A new connection finds the same guest: right after the crash if one was answered there, and in the end. Another start
    of it beside the old connections would be two guests. How well it is there, the device checks see."""
    beside = r.steps.get("new_connection")
    if beside and (beside["boot"] != r.open["boot"] or beside["word_ok"] is not True):
        raise Violation("guest_restarted" if beside["boot"] != r.open["boot"] else "wrong_word")
    if "inspection" in r.steps:
        compare(r.steps["inspection"], r.open)
    elif r.case != "live" or r.crash:
        raise Missing("missing_inspection")


def numbers(r):
    for rows in (r.asked, r.answers):
        last = [0]

        def check(row):
            n = row["count"]
            if type(n) is not int:
                raise Missing("")
            if n <= last[0]:
                raise Violation("out_of_order")
            gap, last[0] = n != last[0] + 1, n
            if gap:
                raise Missing("")
        every(rows, check)
    if len(r.asked) - len(r.answers) not in (0, 1):
        raise Missing("")


def replies(r):
    """Every answer on the old connection continues the numbers that the caller asked for."""
    before = dict(t_ms=-1, clock=-1)
    nonces = set()

    def later(a):
        if a["clock"] <= before["clock"]:
            raise Violation("clock_not_advancing")
        before["clock"] = a["clock"]

    def check(item):
        n, (m, a) = item
        fields = {k: v for k, v in a.items()
                  if k not in ("t_ms", "proof_ok", "word_ok", "reverse", "devices", "found")}
        if IDENTITY | {"clock", "count", "op", "chain", "proof"} <= fields.keys():
            w.validate(fields, {"clock", "count", "op", "chain"})
        if not before["t_ms"] <= m["t_ms"] <= a["t_ms"]:
            raise Violation("times_disagree")
        before["t_ms"] = a["t_ms"]
        if a["t_ms"] - m["t_ms"] > RECOVERY * 1000:
            raise Violation("guest_silent")  # As if it had never come, though this caller had the patience.
        if (a["chain"] != r.chains[n] or m["op"] != a["op"] or m["session"] != r.open["session"]
                or m["sender"] != ("guest" if m["op"] == "pulse" else "caller") or m["nonce"] in nonces):
            raise Violation("chain_or_challenge")
        nonces.add(m["nonce"])
        if a["reverse"] != a["chain"]:
            raise Violation("reverse_sequence")
    each(lambda: every(enumerate(r.pairs), check), lambda: every(r.answers, later))
    if not DIGEST.fullmatch(r.open["session"]):
        raise Missing("")


def proofs(r):
    """Only the guest's memory holds what is needed to sign the next number."""
    verifier = r.steps.get("stream", {}).get("verifier")

    def check(item):
        n, a = item
        if a.get("proof_ok") is False or a["proof"] == "0" * 64:
            raise Violation("chain_or_challenge")
        if isinstance(verifier, str) and a["proof"] != sha((verifier + r.chains[n]).encode()):
            raise Violation("chain_or_challenge")
        if a["proof"] != r.asked[n]["expected_proof"]:
            raise Violation("chain_or_challenge")
        if a["proof_ok"] is not True:
            raise Missing("")
    every(enumerate(r.answers), check)
    if not isinstance(verifier, str) or not DIGEST.fullmatch(verifier):
        raise Missing("missing_verifier")


def word(r):
    def check(row):
        if row["word_ok"] is False:
            raise Violation("wrong_word")
        if row["word_ok"] is not True:
            raise Missing("")
    every([r.open] + r.answers + r.looked, check)


def stream(r):
    """How the old connection ended, and whether a silence was long enough to be a failure."""
    end = r.step("stream", "missing_stream")
    result = end["result"]
    if result == "continuous":
        return
    if not (result.startswith("missing_") or result == "unproven_pulse"):
        raise Violation(result)
    # The guest gets the blame only with a server that is there: another start of it after a crash,
    # the same one without.
    if r.crash:
        boots = [r.steps.get("kernel_changed", {}).get(k) for k in ("before", "after")]
    else:
        boots = [r.meta["server_boot_before"], r.meta["server_boot_after"]]
    if (result == "missing_reply" and len(r.asked) == len(r.answers) + 1
            and (boots[0] != boots[1]) == r.crash
            and all(isinstance(b, str) and BOOT.fullmatch(b) for b in boots)
            and min(end["waited_ms"], r.stamps["stream"] - r.asked[-1]["t_ms"]) >= RECOVERY * 1000):
        raise Violation("connection_silent" if "inspection" in r.steps else "guest_silent")
    raise Missing(result)


def answered_with(a):
    """How many bytes the guest sent on the caller's connection for this answer. Only its word is not in the files,
    and that is always as long as a hash."""
    line = {k: v for k, v in a.items() if k not in ("t_ms", "proof_ok", "word_ok", "reverse")}
    return len(json.dumps(dict(line, word="0" * 64))) + 1


def one_connection(r):
    """The caller's own Linux saw the same two connections from the first number to the last: open all
    the time, between the same two ends, and with the bytes that were said on them, none twice."""
    counted = ("sent", "read", "acked", "received", "resent", "segs_out", "segs_in")
    # The guest closes its side after the last number, so nothing is counted there.
    answered = len(r.answers) - (r.answers[-1:] != [] and r.answers[-1].get("op") == "finish")
    first, before = {}, {}

    def seen(row):
        for name in TCP:
            now, start = row[name], first.setdefault(name, row[name])
            if type(now["state"]) is not int:
                raise Missing("")
            if now["state"] != w.OPEN:
                raise Violation("connection_reset" if now["state"] == w.CLOSED else "connection_closed")
            if type(now["socket"]) is not int or not DIGEST.fullmatch(now["ends"]) or any(
                    type(now[k]) is not int for k in (*counted, "unread_ms")):
                raise Missing("")
            if (now["socket"], now["ends"]) != (start["socket"], start["ends"]):
                raise Violation("other_connection")
            if any(now[k] < before.get(name, now)[k] for k in counted):
                raise Violation("counters_went_back")
            before[name] = now

    def said(item):
        """Row n was written after answer n and before the next question."""
        n, row = item
        if row["count"] != n:
            raise Missing("")
        m = r.asked[n-1]
        if row["t_ms"] < r.answers[n-1]["t_ms"] or n < len(r.asked) and row["t_ms"] > r.asked[n]["t_ms"]:
            raise Violation("times_disagree")
        question = {k: m[k] for k in ("op", "count", "nonce", "wait_ms") if k in m}
        asked = m["op"] != "pulse"
        sent = dict(from_caller=asked * (len(json.dumps(question)) + 1), from_guest=asked * 32)
        read = dict(from_guest=len(json.dumps(dict(count=n, chain=r.chains[n-1]))) + 1)
        if form_of(r.meta) > 5:
            read["from_caller"] = answered_with(r.answers[n-1])
        for name in TCP:
            now, last, start = row[name], r.tcp[n-1][name], r.tcp[0][name]
            if (now["sent"] - last["sent"] != sent[name] or now["acked"] - now["sent"] != start["acked"] - start["sent"]
                    or now["received"] - now["read"] < start["received"] - start["read"]
                    or name in read and now["read"] - last["read"] != read[name]):
                raise Violation("bytes_unaccounted")

    def whole():
        if len(r.tcp) <= answered or r.tcp[0]["count"] != 0:
            raise Missing("")
        if form_of(r.meta) > 5 and any(first["from_caller"][k] == first["from_guest"][k] for k in ("socket", "ends")):
            raise Missing("")  # That is one connection, told twice.
    each(lambda: every(r.tcp, seen), lambda: every(list(enumerate(r.tcp))[1:answered+1], said), whole)


def kernel(devices):
    if not isinstance(devices.get("kernel"), str):
        raise Missing("missing_kernel")
    if not KERNEL.fullmatch(devices["kernel"]):
        raise Violation("guest_kernel")


def twice(r, reason):
    if len(r.probes) != 2:
        raise Missing(reason)


def processors(r):
    def old():
        previous = None
        for _, devices in r.probes:
            w.processors(devices, previous, r.open["cpus"])
            kernel(devices)
            previous = devices

    def new(row):
        # In the same life of the guest they went on from what they were at its last answer. Another start counts anew.
        lived = form_of(r.meta) > 5 and row["boot"] == r.open["boot"] and r.probes
        w.processors(row["devices"], r.probes[-1][1] if lived else None, r.open["cpus"])
        kernel(row["devices"])

    def made():
        if r.open["cpus"] != r.meta["before"]["cpus"]:
            raise Violation("processors_changed")
    each(old, lambda: every(r.looked, new), made, lambda: twice(r, "missing_processors"))


def starts(r):
    """The same life of the machine: by its own count on its disk, and by virtax' record."""
    def again(devices):
        now, first = devices["starts"], r.open["starts"]
        if type(now) is not int or type(first) is not int:
            raise Missing("missing_starts")
        if now != first:
            raise Violation("machine_started_again")

    def record_of_virtax():
        before, after = r.meta["before"], r.meta["after"]
        if before["phase"] != "running" or not all(before[k] for k in ("id", "on", "made", "cpus")):
            raise Missing("missing_machine")
        if after["phase"] == "unknown":
            # Without virtax there is no record to ask. Form 5 took that from a second Linux, where virtax may be missing.
            if r.meta["stage"] != "second_linux" or form_of(r.meta) > 5:
                raise Missing("missing_machine")
        elif before != after:
            raise Violation("machine_changed")
    # A new connection says it twice: with the first word, and after the look at the devices.
    first_word = r.looked if form_of(r.meta) > 5 else []
    each(lambda: every([d for _, d in r.probes] + [n["devices"] for n in r.looked] + first_word, again),
         record_of_virtax, lambda: twice(r, "missing_starts"))


def last_look(r):
    """How many of the caller's numbers a new connection found on the guest's disk after the event.
    None: there was no second look, or what is there is not the beginning of them."""
    try:
        chains, last = r.chains, r.asked[-1]
        if last["op"] == "arm" and len(r.answers) < len(r.asked):
            # The guest got this one and spoke by itself after it, and no word of that came through.
            chains = chains + [advance(chains[-1], len(chains) + 1, sha(bytes.fromhex(last["nonce"])))]
        return files_with(chains).index(r.looked[0]["devices"]["kept"])
    except (IndexError, KeyError, TypeError, ValueError):
        return None


def on_disk(r):
    """How many of them the disk kept. From form 6 on the guest looks before each number too, and one counts only if every
    look after it found it: a number that was gone and is there in the end was written again.
    None: as above, or one of those looks says nothing or found something else."""
    n, gone = last_look(r), set()
    if n is None or form_of(r.meta) <= 5:
        return n
    try:
        for before, a in enumerate(r.answers):
            looks = [(a["found"], before)] + ([(a["devices"]["kept"], before + 1)] if "devices" in a else [])
            for found, had in looks:
                gone.update(range(r.files.index(found, 0, had + 1) + 1, had + 1))
    except (KeyError, TypeError, ValueError):
        return None
    return n - len(gone.intersection(range(1, n + 1)))


def disk(r):
    def new(row):
        w.disk(row["devices"], row["challenge"])
        # A number may have been on its way: it is there or not. What is there has to be whole.
        n = last_look(r)
        if n is None or n < len(r.answers):
            raise Violation("disk_lost_writes")

    looked = r.answers if form_of(r.meta) > 5 else []
    each(lambda: every(r.probes, lambda p: w.disk(p[1], r.chains[p[0]-1], r.chains[:p[0]])),
         lambda: every(enumerate(looked), lambda item: w.there(item[1].get("found"), r.files[item[0]])),
         lambda: every(r.looked, new), lambda: twice(r, "missing_disk"))


def console(r):
    """What the host's end of the guest's serial port showed, not what the guest says it printed."""
    def said(line, chain):
        if not isinstance(line, str):
            raise Missing("missing_console")
        if line != "witness-" + chain:
            raise Violation("console_stalled")

    def new(row):
        said(row["devices"]["console"], row["challenge"])
        if row["printed"] is False:
            raise Violation("console_stalled")
        if row["printed"] is not True:
            raise Missing("missing_console")

    def kept():
        if text(r.path / "guest-console.log").splitlines() != [p[1].get("console") for p in r.probes]:
            raise Missing("missing_console")
    each(lambda: every(r.probes, lambda p: said(p[1].get("console"), r.chains[p[0]-1])),
         lambda: every(r.looked, new), kept, lambda: twice(r, "missing_console"))


def carried(r):
    """The old connection brought replies to what was asked after another Linux was there."""
    if r.crash and not any(m["op"] == "challenge" and m["t_ms"] >= r.stamps["kernel_changed"]
                           for m, _ in r.pairs):
        raise Missing("no_reply_after_crash")


def spoke(r):
    """The guest said something by itself after the event, on the old connection."""
    fresh = False
    over = r.stamps["kernel_changed"] if r.crash else r.asked[2]["t_ms"]
    for (m, a), (m2, a2) in zip(r.pairs, r.pairs[1:]):
        if m2["op"] == "pulse":
            if m2["nonce"] != sha(bytes.fromhex(m["nonce"])):
                raise Violation("wrong_pulse")
            fresh |= fresh_pulse(m["t_ms"], over, a, a2)
    if not fresh:
        raise Missing("unproven_pulse")


def server(r):
    """One round of the plan, on one and the same test server."""
    if not server_record(r.meta):
        raise Missing("missing_server")
    kind, boots = r.meta["rig"], [r.meta["server_boot_before"], r.meta["server_boot_after"]]
    same = ("start_ticks", "end_ticks") if kind == "qemu" else ("server_id_before", "server_id_after")
    if r.meta[same[0]] != r.meta[same[1]]:
        raise Violation("server_replaced")
    if not r.crash and boots[0] != boots[1]:
        raise Violation("server_restarted")
    if kind == "metal":
        # No computer under it hears a real server die. Another server does, and that one lives on.
        other, start = r.meta["listener_id_before"], r.meta["listener_boot_before"]
        if (other != r.meta["listener_id_after"] or start != r.meta["listener_boot_after"]
                or other == r.meta["server_id_before"] or start in boots):
            raise Missing("missing_listener")
    trial, mark = r.meta["trial"], r.step("boundary", "missing_boundary")
    if (not any(trial in schedule(catalog(), [trial["seed"]], trial["takeover"], suite, trial["round"],
                                  by_seed=form_of(r.meta) > 5) for suite in SUITES)
            or (trial["case"], trial["first"]) != (r.case, r.meta["first"]) or r.open["first"] != trial["first"]
            or (mark["case"], mark["seed"], mark["event_id"]) != (r.case, trial["seed"], r.meta["event_id"])):
        raise Missing("missing_trial")
    ran = r.meta.get("provenance")
    if not release(r.meta["virtax"], trial["takeover"], ran.get("build") if isinstance(ran, dict) else None):
        raise Missing("other_virtax")
    if r.open["streams"] != w.CONNECTIONS:
        raise Missing("missing_stream")


# Without these no round can be made or judged. The driver of a server lies beside this folder.
SCRIPTS = {"run.py", "faults.py", "virtax.py", "witness.py", "work.py", "judge.py", "recheck.go", "bars.json"}
# What has to be on a server, and what of it has to run. A module says what it was made from.
VIRTAXS, RUN = {"vx", "virtax-vmm", "virtax-worker"}, {"virtax-vmm", "virtax-worker"}
OURS = {"raise", "raise-first", "raise-net", "raise-next", "raise-state"}


def provenance(r):
    """Our scripts are those of a commit. The machine ran on the server that the round is about: where there are several,
    another one can crash beside it. Of each program on the server there is the hash, and with a second Linux
    all that belongs to it is of one release, on the drive and in what runs."""
    if form_of(r.meta) <= 5:
        return
    ran, takeover = r.meta["provenance"], r.meta["trial"]["takeover"]

    def known(*values):
        if not values or not all(isinstance(v, str) and DIGEST.fullmatch(v) for v in values):
            raise Missing("missing_provenance")

    def there(needed, names):
        if not needed <= set(names):
            raise Missing("missing_provenance")

    ours, programs, running = ran["source_sha256"], ran["programs"], ran["running"]
    if not re.fullmatch("[0-9a-f]{40}", ran["commit"]):
        raise Missing("missing_provenance")
    known(ran["driver"], *ours.values(), *programs.values())
    for values in running.values():
        known(*values)
    there(SCRIPTS | {f"../{r.meta['rig']}/server.sh"}, ours)
    there({ran["driver"]}, ours.values())
    named = [(path.rsplit("/", 1)[1], value) for path, value in programs.items()]
    there(VIRTAXS | (OURS if takeover else set()), [name for name, _ in named])
    there(RUN | ({"virtax_host"} if takeover else set()), running)
    if type(ran["clean"]) is not bool or not ran["node"]:
        raise Missing("missing_provenance")
    if ran["node"] != r.meta["before"]["on"]:
        raise Missing("other_server")
    if not ran["clean"]:
        raise Missing("changed_tree")
    if not takeover:
        return
    release, second = ran["release"], ran["second"]
    known(*release.values())
    there(OURS | RUN | {"virtax_host"}, release)
    if r.crash:
        # What the kernel holds was loaded by this very Linux, or it is not known what came up after the crash.
        known(second["kernel"], second["loaded"], programs[second["image"]])
        if second["boot"] != r.meta["server_boot_before"]:
            raise Missing("missing_provenance")
    if r.case == "change":
        # The module of before goes with its Linux. The one that runs after it has to be the release's.
        running = dict(running, virtax_host=r.step("kernel_changed", "missing_provenance")["module"])
        known(*running["virtax_host"])
    found = named + [(name, value) for name, values in running.items() for value in values]
    if any(release.get(name, value) != value for name, value in found):
        raise Missing("other_programs")


def anew(r, name):
    """This Linux runs for less time than has passed since the order to crash."""
    up = r.steps[name].get("up_ms")
    if type(up) is not int or up < 0:
        raise Missing("missing_uptime")
    if r.stamps[name] - up < r.steps["panic"]["asked_ms"]:
        raise Violation("started_before_the_crash")


def crash(r):
    """The planted crash is on this server's console, and another Linux runs there now."""
    if not r.crash:
        return
    panic, changed = r.step("panic", "missing_crash"), r.step("kernel_changed", "missing_crash")
    dispatch, number = r.step("dispatch", "missing_crash"), r.meta["server"]
    ordered = r.case == "change"
    if (any((s["event_id"], s["server"]) != (r.meta["event_id"], number) for s in (dispatch, panic, changed))
            or panic["console"] != f"console-{number}.log" or panic["planted"] != ("change" if ordered else "sysrq")
            or panic["hits"] != 1 or panic["console_from"] < dispatch["offset"]
            or (changed["before"], changed["after"])
            != (r.meta["server_boot_before"], r.meta["server_boot_after"])):
        raise Missing("missing_crash")
    if changed["before"] == changed["after"]:
        raise Violation("same_kernel")
    anew(r, "kernel_changed")
    ran = lives(text(r.path / panic["console"], "missing_crash"))
    # Nobody crashes a server that is told to change, and no other line of its end is there.
    if planted_line(ran) != panic["line"] or bool(CHANGE.fullmatch(panic["line"])) != ordered:
        raise Missing("missing_crash")
    if ordered and ran[1].release != panic["to"]:
        raise Violation("other_linux")
    if any(life.crashes for life in ran[1:]):
        raise Violation("server_crashed_again")
    # Several callers can share one server and its crash. Each looks for its own name.
    if r.meta["event_id"] not in ran[0].marks:
        raise Missing("missing_planted_line")


def worker(r):
    """Where virtax's worker was started again before the crash, it is another start of it, and the old connections were
    open before."""
    if "worker_restarted" not in r.steps:
        return
    said = r.steps["worker_restarted"]
    if (not all(re.fullmatch("[0-9a-f]{32}", said[k]) for k in ("before", "after")) or said["before"] == said["after"]
            or not r.crash):
        raise Missing("missing_worker_restart")
    if not r.answers[1]["t_ms"] <= r.stamps["worker_restarted"] <= r.stamps["boundary"]:
        raise Violation("times_disagree")


def taken_over(r):
    """The Linux that came after the crash is a second one that was started by it, and it is known
    which. A server that only started again shows no record of a crash."""
    if not r.crash:
        return
    ran = lives(text(r.path / r.steps["panic"]["console"], "missing_crash_record"))
    if len(ran) < 2 or not ran[1].record:
        raise Missing("missing_crash_record")
    second = r.step("second_linux", "missing_second_linux")
    anew(r, "second_linux")
    now, stage = r.steps["kernel_changed"]["after"], r.meta["stage"]
    if (r.meta["trial"]["takeover"] is not True or not second["build"] or second["release"] != ran[1].release
            or not BOOT.fullmatch(second["boot"]) or second["boot"] == r.meta["server_boot_before"]
            or stage not in ("second_linux", "full_server")
            or (second["boot"] == now) != (stage == "second_linux")):
        raise Missing("missing_second_linux")


def requests(r):
    """A request, or a line that the guest was asked for, waited while the server was away."""
    if not r.crash:
        return
    panic = r.step("panic", "missing_crash_times")
    asked, seen = panic["asked_ms"], panic["seen_ms"]
    if (asked != (panic["asked_ns"] - r.meta["start_ns"]) // 1_000_000
            or not r.stamps["dispatch"] <= asked <= seen <= r.stamps["panic"]):
        raise Missing("missing_crash_times")
    if r.waited is None:
        raise Missing("no_request_met_the_crash")
    if r.met < len(r.answers):
        # A caller that sleeps finds an answer late that came in time. Its Linux knows when that was.
        row = r.tcp[r.met + 1]
        came = row["t_ms"] - min(row[name]["unread_ms"] for name in TCP)
        if came <= seen or came - r.asked[r.met]["t_ms"] <= w.REST:
            raise Missing("answer_read_late")


def questions(r):
    """The caller asked all that it has to ask, before and after the event."""
    ops = "".join(m["op"][0] for m in r.asked)
    first, running, last = ("wa", "(pa)*", "p(ap)?cf") if r.open["first"] == "guest" else ("ww", "w*", "apcf")
    if (not re.fullmatch(first + (running if r.crash else "") + last, ops)
            or len(r.answers) != len(r.asked)):
        raise Missing("missing_questions")
    if not r.crash and [e["step"] for e in r.events] != ["open", "boundary", "stream", "close"]:
        raise Missing("unexpected_step")


def order(r):
    t = r.stamps
    if (not t["open"] <= r.asked[0]["t_ms"] or r.answers[-1]["t_ms"] > t["stream"]
            or not r.answers[1]["t_ms"] <= t["boundary"] <= r.asked[2]["t_ms"]):
        raise Violation("times_disagree")


def closing(r):
    if r.events[-1]["step"] != "close" or r.events[-1]["data"] != r.result:
        raise Missing("")
    n = len(r.answers)
    if not n or (r.result["last_count"], r.result["first_count"]) != (n, 3):
        raise Missing("")
    if r.result["chain"] != r.chains[n-1]:
        raise Violation("chain_or_challenge")
    # Alone, the caller cannot accept a crash round: it does not know the server.
    said = ("INCOMPLETE", "recovery_checks_pending") if r.crash else ("PASS", "continuous")
    if (r.result["verdict"], r.result["reason"]) != said:
        raise Missing("")
    if r.case not in ("live", "panic", "change"):
        raise Missing("event_not_observed")


def on_the_wire(r):
    """The packets of each connection, from its opening up to the last number of all. None only if the caller had no
    right to read them."""
    said = r.steps["stream"].get("packets")
    if said is None:
        return None
    rows = packets.read(r.path / "packets.pcap")
    if len(rows) != said["kept"]:
        raise Missing("")
    wire = {}
    for name in TCP:
        ends = [row[2] for row in rows if row[3] & (packets.SYN | packets.ACK) == packets.SYN
                and row[1] == (name == "from_caller")][0]
        mine = [row for row in rows if row[2] == ends]
        if r.asked[-1]["op"] == "finish":  # The guest closes its side after it, so this looks up to the question.
            words = [row for row in mine if row[1] and row[6]]
            last = max(words, key=lambda row: (row[4] - words[0][4]) % 2**32)
            mine = mine[:mine.index(last)]
        wire[name] = mine
    return wire


def side(rows, ours, until):
    """What one side sent on a connection: how far its bytes go without a hole, how far the other side had confirmed
    them `until` then, and when it sent something once more."""
    begin = [row for row in rows if row[1] == ours][0]
    if not begin[3] & packets.SYN:
        raise Missing("")
    parts, top, confirmed, again = [], 0, [0], []
    for at, sent, _, flags, number, confirms, length in rows:
        place = ((number if sent == ours else confirms) - begin[4] - 1) % 2**32
        if sent == ours and length:
            if place < top:
                again.append(at)
            top = max(top, place + length)
            parts.append((place, place + length))
        elif sent != ours and flags & packets.ACK and at < until:
            confirmed.append(place)
    whole = 0
    for start, end in sorted(parts):
        if start > whole:
            break
        whole = max(whole, end)
    return whole, max(confirmed), again


def told(r, wire):
    """The longest time in which nothing came from the server on both, and what the caller's Linux sent once more."""
    opened, end = r.stamps["open"] * 10**6, r.tcp[-1]["t_ms"] * 10**6
    heard = sorted([opened, end] + [row[0] for rows in wire.values() for row in rows
                                    if not row[1] and opened < row[0] < end])
    silent, start = max((later - sooner, sooner) for sooner, later in zip(heard, heard[1:]))
    again = [at for rows in wire.values() for at in side(rows, True, end)[2]]
    said = {k: r.steps["stream"]["packets"][k] for k in ("lost", "skipped")}
    return dict(said, kept=sum(map(len, wire.values())), silent_ms=silent // 10**6, silent_from_ms=start // 10**6,
                resent=len(again), resent_in_silence=sum(start < at < start + silent for at in again))


def every_packet(r):
    """What was on the wire says the same as what TCP counted: one opening of each connection, no end of it, and every
    byte of both sides. `linux` has what the caller's Linux counted on all its connections."""
    first, last = r.tcp[0], r.tcp[-1]
    until = last["t_ms"] * 10**6 - packets.INEXACT
    if not {"packets", "linux"} <= r.steps["stream"].keys() and form_of(r.meta) > 5:
        raise Missing("")

    def flags():
        for rows in wire.values():
            begin, spoke = {}, set()
            for _, sent, _, has, number, *_ in rows:
                if has & packets.RST:
                    raise Violation("connection_reset")
                if has & packets.FIN:
                    raise Violation("connection_closed")
                if not has & packets.SYN:
                    spoke.add(sent)
                elif sent in spoke or number != begin.setdefault(sent, number):
                    raise Violation("other_connection")

    def bytes_of(item):
        name, ours = item
        whole, confirmed, again = side(wire[name], ours, until)
        count = "acked" if ours else "received"
        if (not last[name][count] - first[name][count] <= whole or confirmed > min(whole, last[name][count])
                or ours and sum(at < until for at in again) > last[name]["resent"]):
            raise Missing("")

    def linux():
        said = r.steps["stream"].get("linux")
        if said:
            more = {k: said["after"][k] - n for k, n in said["before"].items()}
            if min(more.values()) < 0 or more["RetransSegs"] < sum(
                    last[name]["resent"] - first[name]["resent"] for name in TCP):
                raise Missing("")

    wire = on_the_wire(r)
    each(linux, *([] if wire is None else [
        flags, lambda: every([(name, ours) for name in TCP for ours in (True, False)], bytes_of)]))


CHECKS = (files, events, same_guest, new_connection, numbers, replies, proofs, word, stream, one_connection,
          every_packet, processors, starts, disk, console, carried, spoke, server, provenance, crash, worker, taken_over,
          requests, questions, order, closing)


def report(path, checks=None):
    """All that is wrong, side by side: a restarted guest does not hide a disk that lost writes.
    With nothing wrong, the first thing that is missing. The verdict that the caller wrote down is no
    input."""
    path = Path(path)
    r = Round(path)
    found = dict(confirmed=len(r.answers), on_disk=on_disk(r), waited_ms=r.waited, silence_ms=r.silence,
                 met_by=r.met_by, next_wait_ms=r.next[0], next_wait_at_ms=r.next[1], next_wait_by=r.next[2],
                 new_connection_ms=r.newcomer, resent=r.resent, rig=kind_of(r.meta))
    try:
        # How long before the order to crash the new worker had found the machine. Only told, and only if there was one.
        found["worker_restarted_ms"] = r.steps["panic"]["asked_ms"] - r.stamps["worker_restarted"]
    except (KeyError, TypeError):
        pass
    try:
        if (wire := on_the_wire(r)) is not None:
            found["packets"] = told(r, wire)
    except (Missing, KeyError, TypeError, ValueError, IndexError, AttributeError, OSError):
        pass  # The check names it.
    try:
        for log in path.glob("*.log"):
            if platform_faults(text(log)):
                return dict(found, verdict="INVALID", reasons=["server_fault"])
        if not text(path / "console-scan.log").startswith("checked "):
            return dict(found, verdict="INCOMPLETE", reasons=["unchecked_server"])
    except (Missing, OSError):
        return dict(found, verdict="INCOMPLETE", reasons=["unchecked_server"])
    wrong, gap = [], f"recorded_before_form_{OLDEST}" if 0 < form_of(r.meta) < OLDEST else None
    for check in checks or CHECKS:
        try:
            check(r)
        except Violation as exc:
            if str(exc) not in wrong:
                wrong.append(str(exc))
        except Missing as exc:
            gap = gap or str(exc) or "missing_" + check.__name__
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, OSError):
            gap = gap or "missing_" + check.__name__
    if wrong:
        return dict(found, verdict="FAIL", reasons=wrong)
    if gap:
        return dict(found, verdict="INCOMPLETE", reasons=[gap])
    # A round without a crash says nothing about a crash, and its name says that.
    how = "change_survived" if r.case == "change" else "crash_survived" if r.crash else "no_crash_continuous"
    return dict(found, verdict="PASS", reasons=[how])


def explain(path, checks=None):
    """The verdict and the name of its foremost reason."""
    answer = report(path, checks)
    return answer["verdict"], answer["reasons"][0]


def judge(path: Path) -> Verdict:
    return explain(path)[0]
