# SPDX-License-Identifier: Apache-2.0
"""Rounds that are made up, in the form in which the programs of a round leave them. For the tests beside it, and for nothing else.

The lines of the console are those of a real server's crash, with lines before, between and after them that the page may not show."""
import json
from pathlib import Path

BOOT, RUN = "8f3cff9a-0c21-4a89-8611-56c25c992f87", "607b0ccd41b022ff"
PANIC = 526_295_671_582_454  # ns, by the clock of the server that asks
SHOWN = ["[   93.229601] sysrq: Trigger a crash", "[   93.229620] Kernel panic - not syncing: sysrq triggered crash",
         "raise-first: all 12 processors of the dead Linux stopped, 818 ms ago; processor 1 had crashed",
         "raise-next:   1789 ms machine mch_5796ffe1f0c5ca321775 goes on", "raise-next:   1789 ms machine mch_6bae18d241065b0a58f1 goes on",
         "raise-first: it went on in a second Linux with 2 of 2 machines"]
HIDDEN = ["[   93.100000] as-you-were heard 0123456789abcdef0123456789abcdef", "[   93.282166]  vpanic+0x38c/0x450",
          "[    0.007424] Kernel command line: root=/dev/md0 ip=192.0.2.7::192.0.2.1:255.255.255.0:its-name:eno1:off",
          "raise-first: the local APIC of processor 0 (xAPIC, version 0x81050010): no interrupt of the dead Linux was left in it",
          "raise-next:   3462 ms card 0000:07:00.0 (1002:13c0) cannot be reset", "[   93.500000] ---[ end Kernel panic - not syncing: sysrq triggered crash ]---",
          "its-name login: "]
CONSOLE = [HIDDEN[0], *SHOWN[:2], HIDDEN[1], HIDDEN[5], HIDDEN[2], HIDDEN[3], SHOWN[2], SHOWN[3], SHOWN[4], HIDDEN[4], SHOWN[5], HIDDEN[6]]


def rows(silent, last=None, listens=False, before=40, after=60):
    """The lines of one connection: one each 100 ms, and a silence of so many ms at the panic."""
    said, at = [], PANIC - before * 10**8
    for number in range(1, before + after + 1):
        said.append(f"{at - 10**6} {at} {number} {number} {number} {BOOT} {RUN} {number / 10:.3f} 3 0")
        at += silent * 10**6 if number == before else 10**8
    if last:  # It never spoke again: no line after the panic, and the end was noticed so many ms after its last line.
        text, ms = last
        at = PANIC - 10**8
        said = said[:before] + [f"{at} {at + ms * 10**6} {before + 1} {text}"]
    elif listens:
        said.append(f"{at - 10**6} {at} {len(said) + 1} stopped")
    return "".join(row + "\n" for row in said)


def load(**more):
    return dict(confirmed=2930, end="whole", written=2930, rows=2930, wrong=0, mib=3016, direct=1, gap=dict(start=1000.0, end=1001.9925, before=903), processes=1) | more


def crashed(folder, word="HELD", asks=None, listens=None, its_load=None, console=CONSOLE, panics=1):
    """A folder of a round in which the server crashed."""
    folder = Path(folder)
    (folder / "load").mkdir(parents=True)
    files = {"asks.txt": rows(2024) if asks is None else asks, "listens.txt": rows(2028, listens=True) if listens is None else listens,
             "panics.txt": f"{PANIC} {PANIC + 20_000_000} A\n" * panics, "console-A.txt": "".join(line + "\r\n" for line in console), "word.txt": word + "\n",
             "load/ask.json": json.dumps(load() if its_load is None else its_load), "load/word.txt": "HELD 2,930 numbers\n", "said.txt": "1 of 1 rounds, ended as planned\n"}
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8", newline="")
    return folder


def not_begun(folder, why="in round 1 at 12:00:00.000 UTC: no login"):
    folder = Path(folder)
    folder.mkdir(parents=True)
    for name, text in {"stopped.txt": f"NOT BEGUN {why}", "word.txt": f"NOT BEGUN: {why}", "said.txt": f"NOT BEGUN {why}", "panics.txt": ""}.items():
        (folder / name).write_text(text and text + "\n", encoding="utf-8")
    return folder


# ---- The programs of a round, played by small ones that do what `says.json` beside them says. Nothing crashes, and no server is asked.

REAL = '''import json, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
now = time.monotonic_ns
ORDERS, MOST = HERE / "orders-13.txt", dict(row=0)
class Loss(Exception):
    pass
class Incomplete(Exception):
    pass
class Real:
    folder = None
    def falls(self, n, processor):
        import trial
        trial.crash(self, n, processor)
    def port(self, machine):
        if json.loads((HERE / "says.json").read_text())["breaks"] == "port":
            raise RuntimeError("vx on a server: no answer")
        return "192.0.2.2", 1
'''
TRIAL = '''import json, os
import real
ORDER = [int(one) for one in os.environ["ORDER"].split(",")]
def real_crash(self, n, processor):
    marked = (self.folder / "ordered.txt").exists() and (self.folder / "sent.txt").exists()
    with (real.HERE / "fallen.txt").open("a") as file:
        file.write(f"{n} {processor} {'marked' if marked else 'NOT MARKED'}\\n")
    if json.loads((real.HERE / "says.json").read_text())["breaks"] == "no panic":
        raise real.Loss("server 2 did not panic within 20 s")
    return 1, 2
def crash(self, n, processor):
    return real_crash(self, n, processor)
'''
ROUND = '''import json, os, shutil, signal, subprocess, sys, time
from pathlib import Path
import trial
from trial import real
IS = json.loads(Path(os.environ["SERVER_JSON"]).read_text())
real.MOST["row"], real.ORDERS = IS["most_crashes"], real.HERE / "orders-13.txt"
def main():
    says = json.loads((real.HERE / "says.json").read_text())
    if sys.argv[1:] == ["may-begin"]:
        return says["may"]
    since = real.now()
    due, processor = real.Real.moment(real.Real(), 1, since)
    with (real.HERE / "played.jsonl").open("a") as file:
        file.write(json.dumps(dict(words=sys.argv[1:], due_s=(due - since) / 1e9, processor=processor, most=real.MOST["row"], orders=str(real.ORDERS), its=IS)) + "\\n")
    if says["breaks"] == "before":
        raise SystemExit("no folder was made")
    shutil.copytree(real.HERE / "made", sys.argv[2])
    one = real.Real()
    one.folder = Path(sys.argv[2])
    try:
        one.port("mch_1")
        one.falls("2", processor)
        if says["breaks"] == "deaf":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if says["breaks"] in ("hangs", "deaf"):
            if os.name == "posix":  # On Windows it would not be ended with this one.
                (real.HERE / "child.txt").write_text(str(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]).pid))
            time.sleep(60)
        if says["breaks"] == "after":
            raise SystemExit("it broke off")
    except real.Incomplete as error:  # As loop.py does when no crash was ordered. The console shows none then.
        for path in (one.folder / "console-A.txt", one.folder / "asks.txt", one.folder / "listens.txt"):
            path.unlink()
        (one.folder / "stopped.txt").write_text(f"NOT BEGUN in round 1: {error}\\n")
        print(f"NOT BEGUN in round 1: {error}\\n0 of 1 rounds, stopped", flush=True)
        return 2
    except (real.Loss, RuntimeError) as error:
        (one.folder / "put-away.txt").write_text("what it made is put away\\n")
        print(f"LOST in round 1: {error}\\n0 of 1 rounds, stopped", flush=True)
        return 1
    print(says["said"], flush=True)
    return says["rc"]
'''
SMALL = {"real.py": REAL, "trial.py": TRIAL, "round.py": ROUND,
         "order.py": 'import json, sys\nfrom pathlib import Path\nsays = json.loads(Path("says.json").read_text())\nopen("asked.txt", "a").write(sys.argv[1] + "\\n")\n'
                     'if says["beacon"]:\n    print(f"# round {sys.argv[1]}, signature ab, seed 1, 16 processors\\n 1 5 0\\n 2 9 0")\nelse:\n    sys.exit("no answer")\n',
         "tests/hundred/panics.py": 'import json, sys, time\nfrom pathlib import Path\nsays = json.loads(Path("says.json").read_text())\nPath(sys.argv[1]).write_text(says["panics"])\ntime.sleep(says["looks_for"])\n',
         "tests/hundred/count.py": 'import json, sys\nfrom pathlib import Path\ncode, text = json.loads(Path("says.json").read_text())["count"]\nprint(text)\nsys.exit(code)\n',
         "tests/rounds/next/whole.py": 'import json, sys\nfrom pathlib import Path\nassert sys.argv[1] == "judge" and sys.argv[2].endswith("looks")\ncode = json.loads(Path("says.json").read_text())["its"]\nif sys.argv[3] == "0":\n    sys.exit(print("NOTHING SHOWN: 0 crashes in a row, and there were 0") or 1)\nsaid = json.loads(Path("says.json").read_text())["whole"]\nprint(said or (f"whole again after {1 - code} of {sys.argv[3]} crashes in a row" if code in (0, 1) else "it broke"))\nsys.exit(code)\n',
         "third.py": 'import json, sys\nfrom pathlib import Path\nsays = json.loads(Path("says.json").read_text())\nprint("a line\\n" + says["third"])\nsys.exit(says["third_rc"])\n',
         "third-repaired.py": 'print("HELD through 1")\n',
         "tests/metal/server.sh": '#!/usr/bin/env bash\ncase $1 in show) echo "listener_address=192.0.2.1" ;; ssh) echo "$2 $3" >> given.txt; cat status.txt ;; *) exit 9 ;; esac\n[ ! -e code.txt ] || exit "$(cat code.txt)"\n'}
YES = "protected against a crash of this server's Linux: yes\nprotected against the loss of the whole server: no\nstatus 0\n"
SAYS = dict(may=0, breaks=None, rc=0, said="1 of 1 rounds, ended as planned", beacon=True, panics=f"{PANIC} {PANIC + 20_000_000} A\n", count=[0, "HELD: the machine\nHELD"], its=0, third="HELD through 1", third_rc=0, looks_for=60, whole=None)


# one.py with something that happens while it writes ordered.txt to the disk, and, on a system without pidfds, with a stand-in for them. slot.py and
# one.py play nothing there, and most of these tests can run all the same.
SHIM = '''import os, runpy, select, signal, sys, time
real, does = os.fsync, os.environ.get("WHILE_IT_WRITES", "")
def fsync(file):
    if does == "stop":
        open(os.environ["LIVE"] + "/safety.txt", "w").write("private\\n")
    elif does == "unsigned":
        os.utime(os.environ["LIVE"] + "/signer", (0, 0))
    elif does:
        os.kill(int(does), signal.SIGKILL)
        time.sleep(0.5)
    real(file)
os.fsync = fsync
if not hasattr(os, "pidfd_open"):
    os.pidfd_open, select.select, os.environ["ALIVE"] = None, lambda *_: ([], [], []), "1,2"
sys.argv[0] = os.environ["ONE"]
runpy.run_path(os.environ["ONE"], run_name="__main__")
'''


def programs(folder, **more):
    """A folder like that of the round's programs. What `more` says is said by them; `made` is the round that comes out."""
    folder = Path(folder)
    for name, text in SMALL.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
    (folder / "server.json").write_text(json.dumps(dict(processors=16, card_driver="ice", last_begin=1, last_order=2, most_crashes=100, filled_in="a day")), encoding="utf-8")
    (folder / "status.txt").write_text(YES, encoding="utf-8", newline="\n")
    says(folder, **more)
    crashed(folder / "made")
    return folder


def says(folder, **more):
    (folder / "says.json").write_text(json.dumps(SAYS | more), encoding="utf-8")
