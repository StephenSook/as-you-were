"""One psql in a terminal of its own, on the calling server: it is written down with the time of each piece, typed into, and asked at the end what became of its transaction.
Needs Python alone. It orders no crash and logs in nowhere.

term.py hold <folder> keys|hand [dry]    holds the terminal until all is over. <folder>/at.json says where Postgres is and which psql, <folder>/pgpass has the password.
                                         keys: this program types everything. hand: it types until the transaction is open, and a person at `view` types COMMIT and the question behind it.
                                         It waits for <folder>/crash.txt, what tests/metal/server.sh crash says: asked_ns=<when the order was given, CLOCK_MONOTONIC_RAW>, panic=<the line>; and "crash: exit <n>".
                                         dry: no crash. It makes up the moment of an order by itself, and says so in all that it writes
term.py view <folder>                    shows the terminal in this one, from its beginning on, and with "hand" passes on what is typed here
term.py whole <folder>                   is the recording there and whole? Says "whole", "missing" or "not-whole"
term.py words <folder> [<why the second crash>]   what came out, one plain line for each thing. Exit 0: the transaction went on. 1: it did not, or psql got no answer later. 2: it did, but the picture does not show the wait

<folder>/psql.cast    asciicast 2, only what the terminal showed ("o"), start_utc and start_raw_ns in its head. record.json: how many pieces and bytes, and the SHA-256
<folder>/keys.jsonl   each key with its time, and who pressed it. psql.log: written by psql itself: each question before it is sent, and each answer
<folder>/result.json  all numbers. No address and no password is in any of them, but for what psql itself may print when it loses its server"""
import hashlib, json, os, re, select, socket, subprocess, sys, threading, time

COLUMNS, ROWS, EACH = 90, 24, 0.055
AFTER = 1.0    # seconds from the order to crash to the Enter behind COMMIT. The dying Linux answered up to 0.43 s after the order, the machine again 2.56 s after it at the earliest (5 crashes)
DEAD = 1.5     # an answer sooner than this after the order is one of the dying Linux
WAITED = 1.0   # a wait shorter than this shows no comeback
PATIENCE = 90  # seconds for an answer to COMMIT
LATER = 85.0   # until so many seconds after the order psql goes on asking for the time, about once a second and three times at least, and nothing restarts the server meanwhile
ROW = "before the crash"
ASK = "SELECT line, xmin AS transaction, pg_backend_pid() AS process FROM note;"
PROMPT = re.compile(r"\n(postgres=[*!?]?# |!\?> )$")
QUESTION = re.compile(r"\*+ QUERY \*+/?\n(.*?)\n/?\*{20,}/?\n", re.S)
raw = lambda: time.clock_gettime_ns(getattr(time, "CLOCK_MONOTONIC_RAW", 1))


def plain(said):
    """What a person reads in it: no codes of the terminal, and what was taken away with the backspace is gone."""
    said = re.sub(r"\x08\x1b\[K|\x08 \x08", "\x7f", said)
    said = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[=>]|\x07", "", said).replace("\r", "")
    while (less := re.sub(r"[^\n\x7f]\x7f", "", said)) != said: said = less
    return said


class Term:
    def __init__(self, folder, typed_by):
        import fcntl, pty, struct, termios
        self.folder, self.hand, self.more = folder, typed_by == "hand", threading.Condition()
        at = json.load(open(folder + "/at.json"))
        open(folder + "/psqlrc", "w").write("\\timing on\n\\pset pager off\n")
        open(folder + "/inputrc", "w").write("$include /etc/inputrc\nset enable-bracketed-paste off\nset bell-style none\n")
        self.env = dict(PATH="/usr/bin:/bin", HOME=folder, TERM="xterm-256color", LANG="C.UTF-8", PGHOST=at["host"], PGPORT=str(at["port"]), PGUSER="postgres", PGDATABASE="postgres",
                        PGPASSFILE=folder + "/pgpass", PGCONNECT_TIMEOUT="10", PSQLRC=folder + "/psqlrc", INPUTRC=folder + "/inputrc", PSQL_HISTORY="/dev/null")
        if at.get("lib"): self.env["LD_LIBRARY_PATH"] = at["lib"]
        self.psql, self.said, self.pieces, self.bytes, self.sum, self.over, self.viewers = at["psql"], "", 0, 0, hashlib.sha256(), False, []
        self.keys = open(folder + "/keys.jsonl", "x", buffering=1)

    def quiet(self, sql):
        """The same kind of question over a new connection that is not in the picture."""
        try: done = subprocess.run([self.psql, "-XqwAtc", sql], env=self.env, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired: return None
        return done.stdout.strip() if done.returncode == 0 else None

    def open(self):
        import fcntl, pty, struct, termios
        self.child, self.fd = pty.fork()
        if self.child == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
            # By its whole path: psql looks for its own program before it reads psqlrc, and one that is not in PATH ends there with exit 1 (server-b, 25 December)
            os.execve(self.psql, [self.psql, "-qw", "-L", self.folder + "/psql.log"], self.env)
        # Before the recording: psql without its greeting, but with its words BEGIN, INSERT 0 1 and COMMIT. Then comes one Enter, and the recording begins with that: an empty row and a new prompt. It is no Ctrl-L, because a recording in which something is cleared may not be public
        early, end = "", time.monotonic() + 20
        for keys in b"", b"\\set QUIET off\r":
            os.write(self.fd, keys); early = ""
            while not re.search(r"(^|\n)postgres=# $", plain(early)):
                if time.monotonic() > end: raise RuntimeError("psql shows no prompt")
                if select.select([self.fd], [], [], 0.2)[0]:
                    try: early += os.read(self.fd, 65536).decode()
                    except OSError: self.fd_closed = True; raise RuntimeError(self.ended(early)) from None
        self.start, wall = raw(), time.time()
        utc = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(wall)) + f".{int(wall % 1 * 1000):03d}+00:00"
        self.cast = open(self.folder + "/psql.cast", "x", encoding="ascii", newline="\n")
        self.cast.write(json.dumps({"version": 2, "width": COLUMNS, "height": ROWS, "timestamp": int(wall), "title": "psql", "start_utc": utc, "start_raw_ns": self.start,
                                    "env": {"TERM": "xterm-256color"}}) + "\n")
        self.door = socket.socket(socket.AF_UNIX); self.door.bind(self.folder + "/door"); os.chmod(self.folder + "/door", 0o600); self.door.listen()
        self.hearing = threading.Thread(target=self.hear, daemon=True); self.hearing.start()
        threading.Thread(target=self.visitors, daemon=True).start()
        self.press("\r")
        if not self.until(re.compile(r"^\n?postgres=# $"), 0, 20)[0]: raise RuntimeError("psql shows no second prompt")

    def hear(self):
        import codecs
        text = codecs.getincrementaldecoder("utf-8")("surrogateescape")
        while True:
            try: data = os.read(self.fd, 65536)
            except OSError: data = b""
            at = raw()
            if not data: break
            with self.more:
                said = text.decode(data)
                if said and not self.over:
                    self.cast.write(json.dumps([round((at - self.start) / 1e9, 4), "o", said]) + "\n"); self.cast.flush()
                    self.said += said; self.pieces += 1; self.bytes += len(data); self.sum.update(data); self.heard = at
                for v in list(self.viewers):
                    try: v.sendall(data)
                    except OSError: self.viewers.remove(v)
                self.more.notify_all()
        with self.more: self.fd_closed = True; self.more.notify_all()

    def visitors(self):
        while True:
            try: v, _ = self.door.accept()
            except OSError: return
            v.settimeout(2)
            with self.more:
                try: v.sendall(self.said.encode("utf-8", "surrogateescape")); self.viewers.append(v)
                except OSError: continue
            threading.Thread(target=self.visitor, args=(v,), daemon=True).start()

    def visitor(self, v):
        while True:
            try: data = v.recv(1024)
            except TimeoutError: continue
            except OSError: return
            if not data: return
            if self.hand and self.open_for_hands: self.press(data.decode("utf-8", "surrogateescape"), "a person")

    open_for_hands, fd_closed, heard, gone = False, False, 0, None

    def press(self, keys, who="this program"):
        at = raw(); os.write(self.fd, keys.encode("utf-8", "surrogateescape"))
        self.keys.write(json.dumps(dict(at_ns=at, keys=keys, by=who)) + "\n")
        if "\r" in keys: self.entered = at
        return at

    def type(self, words, until=None):
        """One sign after the other, not all equally fast. With `until` the Enter comes at that moment, or right after the last sign when it has passed."""
        begin = raw() / 1e9 if until is None else max(raw() / 1e9, until / 1e9 - EACH * (len(words) + 1))
        for i, sign in enumerate(words):
            begin += EACH * (0.6 + 0.8 * ((i * 7 + 3) % 11) / 10); time.sleep(max(0, begin - raw() / 1e9)); self.press(sign)
        time.sleep(max(0, until / 1e9 - raw() / 1e9) if until else 0.25)
        since = len(self.said); return since, self.press("\r")

    def until(self, pattern, since, seconds):
        """Waits until that pattern stands in what came since then. The moment at which it came, or None."""
        end = time.monotonic() + seconds
        with self.more:
            while True:
                if found := pattern.search(plain(self.said[since:])): return found, self.heard
                if self.fd_closed or time.monotonic() > end: return None, None
                self.more.wait(min(0.5, max(0.001, end - time.monotonic())))

    def ended(self, said):
        """How psql ended by itself: its exit code and its last words. None while its terminal is open."""
        if not self.fd_closed: return None
        for _ in range(40):
            if not self.gone: self.gone = os.waitpid(self.child, os.WNOHANG)
            if self.gone[0]: return f"psql ended by itself, exit {os.waitstatus_to_exitcode(self.gone[1])}. Its last words: " + " / ".join(l for l in plain(said).split("\n") if l.strip())[-300:]
            self.gone = None; time.sleep(0.05)
        return "the terminal of psql is closed, and psql still runs"

    def questions(self):
        """What psql sent, in its own words, in this order."""
        try: return QUESTION.findall(open(self.folder + "/psql.log", encoding="utf-8", errors="replace").read())
        except OSError: return []

    def line(self): return plain(self.said).rsplit("\n", 1)[-1]


def seen(answer):
    """The transaction and the process out of the answer to ASK."""
    found = re.search(rf"\n\s*{ROW}\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\n", answer or "")
    return (int(found[1]), int(found[2])) if found else (None, None)


def order(folder):
    try: said = open(folder + "/crash.txt", errors="replace").read()
    except OSError: return None
    asked, line = re.search(r"^asked_ns=(\d+)$", said, re.M), re.search(r"^panic=(.*)$", said, re.M)
    if asked and line: return int(asked[1]), line[1]
    if not re.search(r"^crash: exit ", said, re.M): return None
    if re.search(r"no panic on its console|panicked by itself", said): return None, said.strip().split("\n")[0][-200:]  # it was ordered, but its line was not seen
    return 0, said.strip()[-200:]


def tell(folder, name, what):
    with open(f"{folder}/{name}.new", "w") as out: json.dump(what, out, indent=1); out.write("\n"); out.flush(); os.fsync(out.fileno())
    os.replace(f"{folder}/{name}.new", f"{folder}/{name}")


def from_outside(t, r):
    """A new psql, not in the picture: does it see the row, and is it still the same start of Postgres?"""
    if "others_see_after" not in r: r["others_see_after"] = t.quiet(f"SELECT count(*) FROM note WHERE line = '{ROW}'"); r["postgres_since_after"] = t.quiet("SELECT pg_postmaster_start_time()")


def hold(folder, typed_by, dry):
    t = Term(folder, typed_by); r = dict(typed_by=typed_by, dry=dry, why="", crashed=False, order_ns=None)
    end = time.monotonic() + 90
    while t.quiet("SELECT 1") != "1":
        if time.monotonic() > end: tell(folder, "state.json", dict(state="no", why="Postgres gives no answer")); return 1
        time.sleep(1)
    if t.quiet("DROP TABLE IF EXISTS note; CREATE TABLE note (line text)") is None: tell(folder, "state.json", dict(state="no", why="the table")); return 1
    r["postgres_since_before"] = t.quiet("SELECT pg_postmaster_start_time()"); r["server"] = t.quiet("SHOW server_version")
    try:
        t.open()
        for sql in "BEGIN;", f"INSERT INTO note VALUES ('{ROW}');", ASK:
            time.sleep(1.0); since, _ = t.type(sql); done, _ = t.until(PROMPT, since, 20)
            if not done or done[1] != "postgres=*# ": raise RuntimeError(f"no open transaction after {sql}")
        r["transaction_before"], r["process_before"] = seen(plain(t.said[since:]))
        if None in (r["transaction_before"], r["process_before"]): raise RuntimeError("the row is not there before the crash")
        r["others_saw_before"] = t.quiet("SELECT count(*) FROM note")
        if r["others_saw_before"] != "0": raise RuntimeError("the transaction is not open: another psql sees its row")
        asked = len(t.questions())
        if asked != 3: raise RuntimeError(f"psql wrote down {asked} questions and not 3")
        if typed_by == "hand":
            t.open_for_hands = True; tell(folder, "state.json", dict(state="COMMIT; has to be typed, without Enter"))
            end = time.monotonic() + 300
            while not re.search(r"postgres=\*# commit;$", t.line(), re.I):
                if len(t.questions()) > asked: raise RuntimeError("something was sent before the crash was ordered")
                if time.monotonic() > end: raise RuntimeError("nobody typed COMMIT; within 300 s")
                time.sleep(0.02)
        line = len(t.said)  # COMMIT; stands there. What comes after this place is Enter and the answer
        tell(folder, "state.json", dict(state="ready"))
        if dry: time.sleep(3); found = raw(), "no crash was ordered: this is the trial"
        else:
            end = time.monotonic() + 180
            while (found := order(folder)) is None:
                if time.monotonic() > end: raise RuntimeError("no order to crash came within 180 s")
                time.sleep(0.005)
        r["order_ns"], r["panic"] = found
        if r["order_ns"] == 0: raise RuntimeError(f"nothing was crashed: {found[1]}")
        r["crashed"] = True; since_order = lambda ns: round((ns - r["order_ns"]) / 1e9, 3) if r["order_ns"] else None
        # COMMIT, and nothing before it
        if typed_by == "keys": since, sent = t.type("COMMIT;", (r["order_ns"] or raw()) + int(AFTER * 1e9))
        else:
            end = time.monotonic() + PATIENCE
            while len(t.questions()) == asked and time.monotonic() < end: time.sleep(0.002)
            since, sent = line, getattr(t, "entered", 0)
            if len(t.questions()) == asked: raise RuntimeError(f"nobody pressed Enter within {PATIENCE} s after the order")
        done, came = t.until(re.compile(r"\n(COMMIT|ROLLBACK|WARNING.*|ERROR.*|FATAL.*|server closed.*|SSL .*|could not .*|The connection .*)\n"), since, PATIENCE)
        now = t.questions(); r["first_question"] = now[asked] if len(now) > asked else None
        r["sent_after_order_s"] = since_order(sent)
        if not done: raise RuntimeError(f"COMMIT got no answer in {PATIENCE} s")
        r["answer"], r["waited_s"], r["answered_after_order_s"] = done[1], round((came - sent) / 1e9, 3), since_order(came)
        t.until(PROMPT, since, 10); own = re.search(r"\nTime: ([\d.]+) ms", plain(t.said[since:])); r["psql_says_ms"] = float(own[1]) if own else None
        # The same question as before the crash
        if typed_by == "keys": time.sleep(1.5); since, _ = t.type(ASK)
        else:
            since, asked = len(t.said), len(now); end = time.monotonic() + 60
            while len(t.questions()) == asked and time.monotonic() < end: time.sleep(0.01)
            if len(t.questions()) == asked: t.open_for_hands = False; r["row_asked_by"] = "this program, after 60 s without a person"; t.press("\x15"); since, _ = t.type(ASK)
        t.until(re.compile(r"\n\(\d+ rows?\)[\s\S]*" + PROMPT.pattern + r"|\n(ERROR|FATAL|WARNING|server closed|could not)[\s\S]*" + PROMPT.pattern), since, 30)
        r["transaction_after"], r["process_after"] = seen(plain(t.said[since:]))
        # The same connection goes on being used, in the same picture
        t.open_for_hands = False; from_outside(t, r); end = time.monotonic() + 4 if dry or not r["order_ns"] else time.monotonic() + LATER - (raw() - r["order_ns"]) / 1e9
        r["later"] = dict(asked=0, answered=0, longest_s=0.0)
        while r["answer"] == "COMMIT" and (r["later"]["asked"] < 3 or time.monotonic() < end):
            time.sleep(0.3); since, sent = t.type("SELECT now();"); r["later"]["asked"] += 1
            done, came = t.until(re.compile(r"\n\(1 row\)[\s\S]*" + PROMPT.pattern), since, 15)
            if not done: break
            r["later"]["answered"] += 1; r["later"]["longest_s"] = max(r["later"]["longest_s"], round((came - sent) / 1e9, 3))
        r["later"]["until_s"] = since_order(raw())
    except RuntimeError as no: r["why"] = str(no)
    except OSError as no: time.sleep(0.5); r["why"] = f"nothing more could be typed ({no.strerror})"
    if not r["crashed"]: tell(folder, "state.json", dict(state="no", why=r["why"]))
    time.sleep(5 if not r["why"] else 1); t.open_for_hands = False
    if not hasattr(t, "cast"): tell(folder, "result.json", r); return 1
    with t.more: t.over = True
    t.cast.flush(); os.fsync(t.cast.fileno()); t.cast.close()
    tell(folder, "record.json", dict(pieces=t.pieces, bytes=t.bytes, sha256=t.sum.hexdigest(), order_ns=r["order_ns"], start_ns=t.start, end_ns=raw()))
    from_outside(t, r); r["questions"] = t.questions(); r["psql_ended"] = t.ended(t.said)
    tell(folder, "result.json", r)
    try: os.write(t.fd, b"\\q\r")
    except OSError: pass
    time.sleep(0.5)
    if not t.gone:
        try: os.kill(t.child, 1)  # the psql that this program started, and no other
        except OSError: pass
    for v in t.viewers:
        try: v.shutdown(socket.SHUT_RDWR)
        except OSError: pass
    return 0


def view(folder):
    s = socket.socket(socket.AF_UNIX); old = None
    for _ in range(600):
        try: s.connect(folder + "/door"); break
        except OSError: time.sleep(0.1)
    else: sys.exit("no terminal is held there")
    if sys.stdin.isatty():
        import termios, tty
        old = termios.tcgetattr(0); tty.setraw(0)
    try:
        ways = [s] + ([0] if old else [])
        while True:
            for way in select.select(ways, [], [])[0]:
                data = s.recv(65536) if way is s else os.read(0, 1024)
                if way is s:
                    if not data: return
                    sys.stdout.buffer.write(data); sys.stdout.buffer.flush()
                elif data: s.sendall(data)
                else: ways.remove(0)
    except OSError: return
    finally:
        if old: termios.tcsetattr(0, termios.TCSADRAIN, old)


def whole(folder):
    if not all(os.path.exists(f"{folder}/{f}") for f in ("psql.cast", "record.json")): return "missing"
    try:
        told = json.load(open(folder + "/record.json")); head, *rows = [json.loads(line) for line in open(folder + "/psql.cast", encoding="ascii")]
        said = "".join(r[2] for r in rows).encode("utf-8", "surrogateescape")
        fine = (head["version"] == 2 and all(r[1] == "o" for r in rows) and [r[0] for r in rows] == sorted(r[0] for r in rows) and len(rows) == told["pieces"]
                and len(said) == told["bytes"] and hashlib.sha256(said).hexdigest() == told["sha256"] and head["start_raw_ns"] == told["start_ns"] < told["end_ns"])
    except (ValueError, KeyError, TypeError, IndexError): fine = False
    return "whole" if fine else "not-whole"


def words(folder, second=""):
    try: r = json.load(open(folder + "/result.json"))
    except (OSError, ValueError): print("NO RESULT: the program that held psql wrote none"); return 1
    line = lambda what, said: print(f"{what:<22}{said}")
    both = lambda a, b: f"{a} before, {b} after: " + ("the same" if a and a == b else "NOT THE SAME")
    if r["dry"]: print("A TRIAL WITHOUT A CRASH. Nothing here is a result.")
    if second: print(f"The second crash, because the recording of the first was broken: {second}")
    if r.get("psql_ended"): print(r["psql_ended"])
    if not r["crashed"]: print(f"NOTHING WAS CRASHED: {r['why']}"); return 1
    went = r.get("answer") == "COMMIT" and r.get("process_after") == r["process_before"] and r.get("transaction_after") == r["transaction_before"] and r.get("others_see_after") == "1" \
        and r["postgres_since_before"] and r.get("postgres_since_after") == r["postgres_since_before"]
    first = (r.get("first_question") or "").strip().upper() == "COMMIT;"
    if r.get("waited_s") is None: line("COMMIT", r["why"] or "no answer")
    else:
        # psql's own number is the one that stands in the picture. Ours is beside it when they do not fit
        own = r["psql_says_ms"]; near = own is not None and abs(own / 1000 - r["waited_s"]) < 0.1
        line("COMMIT waited", f"{own / 1000 if near else r['waited_s']:.3f} s" + ("" if near else f" (psql itself says {own} ms)"))
        line("the answer", r["answer"])
    if r.get("sent_after_order_s") is not None: line("sent after the order", f"{r['sent_after_order_s']:.2f} s")
    line("process", both(r["process_before"], r.get("process_after"))); line("transaction", both(r["transaction_before"], r.get("transaction_after")))
    line("the row", "there" if r.get("transaction_after") else "NOT SEEN IN THIS WINDOW, but there for a new psql" if r.get("others_see_after") == "1" else "NOT THERE"); line("for a new psql", f"{r['others_saw_before']} rows before, {r.get('others_see_after')} after")
    line("Postgres itself", "the same start" if r["postgres_since_before"] and r.get("postgres_since_after") == r["postgres_since_before"] else "ANOTHER START, OR NO ANSWER")
    line("typed by", "a program" if r["typed_by"] == "keys" else "a person: COMMIT. A program: the rest" if r.get("row_asked_by") else "a person: COMMIT and the question behind it. A program: the rest")
    late = r.get("later") or dict(asked=0, answered=0)
    if late["asked"]: line("asked after that", f"{late['asked']} times, {late['answered']} answers, the longest wait {late['longest_s']:.3f} s" + (f", until {late['until_s']:.0f} s after the order" if late.get("until_s") else ""))
    if not first: print(f"THE FIRST QUESTION AFTER THE ORDER WAS NOT COMMIT, but: {r.get('first_question')}")
    if r["why"] and r.get("waited_s") is not None: print("NOT ALL OF IT CAME: " + r["why"])
    if not went: print("THE TRANSACTION DID NOT GO ON"); return 1
    if not late["asked"] or late["answered"] < late["asked"]: print("THE TRANSACTION WENT ON, AND LATER PSQL GOT NO ANSWER"); return 1
    if r["dry"]: print("the trial went through"); return 0 if first else 2
    if r["order_ns"] is None: print(f"THE PANIC WAS NOT SEEN ON THE CONSOLE, so no time since the order is known: {r['panic']}"); return 2
    if r["answered_after_order_s"] < DEAD: print("IT WAS THE DYING LINUX THAT ANSWERED COMMIT. This picture shows no comeback for it."); return 2
    if r["waited_s"] < WAITED: print("COMMIT WAS SENT TOO LATE: the machine was back already. This picture shows no wait."); return 2
    if not first: return 2
    print("THE TRANSACTION WENT ON"); return 0


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["hold", folder, ("keys" | "hand") as by, *dry] if dry in ([], ["dry"]): sys.exit(hold(os.path.abspath(folder), by, bool(dry)))
        case ["view", folder]: view(os.path.abspath(folder))
        case ["whole", folder]: said = whole(folder); print(said); sys.exit(said != "whole")
        case ["words", folder, *second] if len(second) < 2: sys.exit(words(folder, *second))
        case _: sys.exit(__doc__)
