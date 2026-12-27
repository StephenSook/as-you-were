#!/usr/bin/env python3
"""A machine gets more processors and memory while it runs, and then the Linux of its server crashes.

resize.py play <n> <new folder> before|during    one round on virtual server n
resize.py judge <folder>                         what became of the machines, from the files of the round alone

Server n is one of tests/qemu/server.sh, with a release installed as docs/INSTALL.md says and protected. AYW_SERVER names another
driver. The round makes two machines. machine-1 begins with 1 processor and 256 MiB, and `vx machine resize` gives it 3 processors
and 640 MiB. machine-2 stays as it was made. In both runs resize_guest.py. One caller for each has one connection that is never
opened again, and asks something every 20 ms.

before    the machine has its new size and its new memory is full of a pattern, and then the server crashes
during    the order for the new size is given 100 ms before the crash

After the crash the round asks for a size once more: first for more processors than the second Linux has, then for one that it can
give. The last word of the judge is WENT ON, WRONG, INCOMPLETE or INVALID.
"""
import json
import lzma
import os
import pathlib
import queue
import re
import socket
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
SERVER = os.environ.get("AYW_SERVER", str(HERE.parent / "qemu" / "server.sh"))
sys.path.insert(0, str(HERE))
import elsewhere  # noqa: E402
import key_search  # noqa: E402

SAME = ("boot", "start", "connection")
SIZE = ("processors", "memory_kib", "added")


# The judge

def rows(folder, name):
    """The answers of one machine: when it was asked, when it answered, by one clock in ns, and what it said."""
    path = folder / f"{name}.txt"
    text = path.read_text(encoding="utf-8") if path.exists() else lzma.open(f"{path}.xz", "rt", encoding="utf-8").read()
    found = []
    for line in text.splitlines():
        asked, answered, answer = line.split(" ", 2)
        found.append((int(asked), int(answered), json.loads(answer)))
    return found


def checked(answers, number):
    """The first look at a machine after it has gone through all its pages for the check of that number, and before the next one."""
    for place, (_, _, answer) in enumerate(answers):
        said = answer.get("said", {})
        if f"checked {number}" in said and f"checked {number + 1}" not in said and all(slot["ring"] == "answered" for slot in answer["slots"].values()):
            return place, answer
    return None, None


def faults(name, answers, before, after):
    """What is wrong with one machine after the crash, compared with the look before it."""
    found = []
    if [answer["n"] for *_, answer in answers] != list(range(1, len(answers) + 1)) or any(answer["asked"] != answer["n"] for *_, answer in answers):
        found.append("an answer is missing, there twice or out of order")
    for what in SAME:
        if len({answer[what] for *_, answer in answers if what in answer}) != 1:
            found.append(f"another {what}")
    was, now = before["said"]["checked 1"], after["said"]["checked 2"]
    if not was or was.keys() != now.keys():
        found.append("not the same areas were checked")
    for place in was.keys() & now.keys():
        if was[place]["wrong"] or now[place]["wrong"]:
            found.append(f"{now[place]['wrong']} pages are wrong, and {was[place]['wrong']} were before the crash: {now[place]['first']}")
        if was[place]["blocks"] != now[place]["blocks"]:
            found.append("its pages lie in other blocks of its memory")
    if not before["slots"] or before["slots"].keys() - after["slots"].keys():
        found.append("a processor counts no more")
    for processor, slot in after["slots"].items():
        old = before["slots"].get(processor)
        later = [answer["counts"].get(processor, 0) for *_, answer in answers[-3:]]
        if not slot["lives"] or old and slot["count"] <= old["count"] or max(later) <= slot["count"]:
            found.append(f"processor {processor} does not go on counting")
        if str(slot["on"]) != processor:
            found.append(f"what counted on processor {processor} counts on {slot['on']}")
        if slot["ring_wrong"]:
            found.append(f"processor {processor} lost what it had written: {slot['ring_wrong']} pages of its ring")
    return [f"{name}: {what}" for what in found]


def judge(folder):
    if why := key_search.why_not(folder, "console.txt"):
        return "INCOMPLETE " + why
    kind = "during" if (folder / "order.txt").exists() else "before"
    console = (folder / "console.txt").read_text(encoding="utf-8", errors="replace")
    panics = len(re.findall("Kernel panic - not syncing", console))
    if panics != 1 or "Kernel panic - not syncing: sysrq" not in console:
        return f"INVALID {panics} panics are on the console, and one was planted"
    wrong = []
    for name in ("machine-1", "machine-2"):
        answers = rows(folder, name)
        _, before = checked(answers, 1)
        place, after = checked(answers, 2)
        if not before:
            return f"INCOMPLETE {name} was not looked at before the crash"
        if not after:
            return f"WRONG {name} gave no whole answer after the crash. Its last one was number {answers[-1][2]['n']}"
        wrong += faults(name, answers, before, after)
        silent, at = max((answered - asked, asked) for asked, answered, _ in answers[:place + 1])
        pages = sum(area["pages"] for area in after["said"]["checked 2"].values())
        print(f"{name}: {len(answers)} answers, silent for {silent / 1e6:.0f} ms, {pages} pages looked at, "
              f"{len(after['processors'])} processors, {after['memory_kib'] >> 10} MiB for its programs")
        if name == "machine-1":
            print(f"  before the crash: processors {before['first_processors']} at first, {before['processors']} then, "
                  f"{len(before['added'])} blocks of {before['block_mib']} MiB more")
            if kind == "before":
                there = sum(count for area in before["said"]["checked 1"].values() for block, count in area["blocks"].items() if block in before["added"])
                print(f"  {there} of its {pages} pages lie in the memory that was added")
                if len(before["processors"]) <= len(before["first_processors"]) or 2 * there < pages:
                    return "INCOMPLETE the machine did not have and use its new size before the crash"
                wrong += [f"{name}: {what} is another one than before the crash" for what in SIZE if before[what] != after[what]]
        last = next(answer for *_, answer in reversed(answers) if "slots" in answer)
        print(f"  at the end: processors {last['processors']}, {list(last['added'].values()).count('online')} blocks more")
    # One bit was changed on purpose. A look that does not find it finds nothing else either.
    _, spoiled = checked(rows(folder, "machine-2"), 4)
    area = spoiled["said"]["checked 4"]["0"] if spoiled else {"wrong": 0, "first": [[None]]}
    if area["wrong"] != 1 or area["first"][0][0] != 7:
        return "INCOMPLETE the bit that was changed on purpose was not found"
    print("the bit that was changed on purpose was found, in page 7 of machine-2")
    return "WRONG " + "; ".join(wrong) if wrong else "WENT ON both machines, each with the size that it had" if kind == "before" else "WENT ON both machines"


# The round

def server(*words, wait=200, **more):
    return subprocess.run(["bash", SERVER, *words], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=wait, **more)


class Round:
    def __init__(self, n, folder, kind):
        self.n, self.folder, self.kind = n, pathlib.Path(folder), kind
        self.folder.mkdir()
        self.began, self.told, self.callers = time.monotonic(), elsewhere.Lines(self.folder / "told.txt"), []

    def say(self, *words):
        line = f"{time.strftime('%H:%M:%S', time.gmtime())} +{time.monotonic() - self.began:.2f} {' '.join(map(str, words))}"
        print(line, flush=True)
        self.told.write(line + "\n")

    def end(self):
        """Both callers stop, and from then on nobody writes into the folder: it is searched after this."""
        for caller in self.callers:
            caller.stop()
        elsewhere.shut(self.folder)

    def on(self, command, stdin="", may_fail=False):
        done = subprocess.run(["bash", SERVER, "ssh", self.n, command], input=stdin, capture_output=True, text=True, errors="replace", timeout=120)
        if done.returncode and not may_fail:
            sys.exit(f"{command[:200]} ends with {done.returncode}: {done.stdout[-600:]} {done.stderr[-600:]}")
        return done.stdout.strip()

    def keep(self, name, text):
        (self.folder / name).write_text(text + "\n", encoding="utf-8")

    def make(self, name, size):
        # The program comes on the standard input. It is read first, so that no other command can take a part of it.
        machine = self.on(f"""set -e -o pipefail
          program=$(cat)
          net=$(vx network create --json | jq -r .id)
          disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
          vx disk wait "$disk" > /dev/null 2>&1
          vx machine create "$disk" {size} --net "eth0=$net" --wait --json -- python -I -W ignore -c "$program" | jq -r .id""",
                          (HERE / "resize_guest.py").read_text(encoding="utf-8"))
        port = self.on(f"vx port allocate ports tcp --to {machine}:eth0:8082 --json | jq -r .port")
        self.say(name, machine, size)
        address = re.search("^address=(.*)$", server("show", self.n, check=True).stdout, re.M)[1]
        for _ in range(100):
            try:
                caller = Caller(self, name, machine, socket.create_connection((address, int(port)), timeout=20))
                caller.start()
                self.callers.append(caller)
                return caller
            except OSError:
                time.sleep(0.2)
        sys.exit(f"{name} does not answer")

    def shape(self, caller, when):
        """What virtax says of a machine, without its program."""
        text = self.on(f"vx machine get {caller.machine} --json", may_fail=True)
        self.keep(f"{caller.name}-{when}.json", text)
        try:
            shape = json.loads(text)["shape"]
            return f"{shape['cpus']} processors, {shape['memory'] >> 20} MiB"
        except (ValueError, KeyError, TypeError):
            return text[:300]

    def status(self, when):
        text = self.on('raise status; echo "raise status ends with $?"; raise loaded > /dev/null; echo "raise loaded ends with $?"', may_fail=True)
        self.keep(f"status-{when}.txt", text)
        self.say(f"raise status {when}:", " | ".join(text.splitlines()[:5]))
        return "raise status ends with 0" in text

    def order(self, caller, words):
        self.say("order", words, "answer", self.on(f"vx machine resize {caller.machine} {words} 2>&1", may_fail=True))

    def crash(self, machine):
        if self.kind == "before":
            self.say(server("crash", self.n, check=True).stdout.replace("\n", " "))
            return
        self.on("cat > /root/both.sh", f"""date +%s.%N > /root/order.txt
          vx machine resize {machine} --cpus 3 --memory 640M >> /root/order.txt 2>&1 &
          sleep 0.1; date +%s.%N >> /root/order.txt; sync /root/order.txt; echo c > /proc/sysrq-trigger
          """)
        self.say("the order for the new size, and 100 ms later the crash")
        try:
            server("ssh", self.n, "bash /root/both.sh", wait=15)
        except subprocess.TimeoutExpired:
            pass  # That server is gone in the middle of it.

    def play(self):
        one = self.make("machine-1", "--cpus 1 --memory 256M --most-cpus 4 --most-memory 768M")
        two = self.make("machine-2", "--cpus 1 --memory 192M")
        two.fill(32)
        self.status("1-at-first")
        if self.kind == "before":
            self.order(one, "--cpus 3 --memory 640M")
            one.until("it has its new size", lambda look: has(look, 3, 3))
        one.fill(320 if self.kind == "before" else 64)
        time.sleep(3)
        for caller in (one, two):
            caller.check(1)
            self.say(caller.name, "before the crash:", self.shape(caller, "2-before"))
        if not self.status("2-before"):
            sys.exit("the server is not protected")
        size, boot = server("console", self.n, "--size", check=True).stdout.strip(), self.on("cat /proc/sys/kernel/random/boot_id")
        self.crash(one.machine)
        server("wait", self.n)
        if self.on("cat /proc/sys/kernel/random/boot_id") == boot:
            sys.exit("the server did not crash")
        for caller in (one, two):
            caller.check(2)
            self.say(caller.name, "after the crash:", self.shape(caller, "3-after"))
        if self.kind == "during":
            self.keep("order.txt", self.on("cat /root/order.txt", may_fail=True))
            one.until("it has its new size", lambda look: has(look, 3, 3))
            self.say(one.name, "later:", self.shape(one, "4-later"))
        self.status("3-after")
        self.keep("steps.txt", self.on("cat /run/raise/steps.txt; echo; cat /run/raise/net.txt", may_fail=True))
        # The second Linux may run fewer processors than the server has, and virtax gives a machine none that is not there.
        there = int(self.on("nproc"))
        self.say("the second Linux runs", there, "processors")
        self.order(one, f"--cpus {there + 1} --memory 768M")
        self.order(one, f"--cpus {there} --memory 768M")
        if has(one.until("it is larger once more", lambda look: has(look, there, 4)), there, 4):
            one.fill(96)
        self.say(one.name, self.shape(one, "5-larger"))
        one.check(3)
        one.ask("let go")
        self.order(one, "--cpus 2 --memory 512M")
        one.until("it is smaller", lambda look: has(look, 2, 2))
        self.say(one.name, self.shape(one, "6-smaller"))
        two.ask("spoil")
        two.check(4)
        self.keep("dmesg.txt", self.on("dmesg", may_fail=True))
        self.keep("console.txt", server("console", self.n, "--from", size).stdout)


def has(look, processors, blocks):
    return len(look["processors"]) == processors and list(look["added"].values()).count("online") == blocks


class Caller(threading.Thread):
    """One connection to one machine. A question every 20 ms, one at a time, and the orders of the round go between them."""

    def __init__(self, played, name, machine, connection):
        super().__init__(daemon=True)
        self.played, self.name, self.machine, self.connection = played, name, machine, connection
        self.orders, self.ended, self.over = queue.Queue(), None, threading.Event()
        connection.settimeout(120)
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def run(self):
        try:
            with self.connection.makefile("rb") as answers, elsewhere.Lines(self.played.folder / f"{self.name}.txt") as out:
                for n in range(1, 1 << 30):
                    if self.over.is_set():
                        return
                    try:
                        order, back = self.orders.get_nowait()
                    except queue.Empty:
                        order, back = {"do": "tick"}, None
                    asked = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
                    self.connection.sendall(json.dumps({"n": n, **order}).encode() + b"\n")
                    line = answers.readline()
                    if not line:
                        raise OSError("the other end closed the connection")
                    out.write(f"{asked} {time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)} {line.decode()}")
                    if back:
                        back.put(json.loads(line))
                    time.sleep(0.02)
        except (OSError, ValueError) as error:
            self.ended = repr(error)
            if not self.over.is_set():
                self.played.say(self.name, "its connection ended:", self.ended)

    def stop(self):
        self.over.set()
        try:
            self.connection.shutdown(socket.SHUT_RDWR)  # It may wait for an answer.
        except OSError:
            pass  # It had ended before.
        self.join(10)
        self.connection.close()

    def ask(self, do, **more):
        back, end = queue.Queue(), time.monotonic() + 130
        self.orders.put(({"do": do, **more}, back))
        while time.monotonic() < end and not self.ended:
            try:
                answer = back.get(timeout=1)
            except queue.Empty:
                continue
            if "error" in answer:
                sys.exit(f"{self.name}: {answer['error']}")
            return answer
        sys.exit(f"{self.name} gives no answer: {self.ended or 'nothing for 130 s'}")

    def until(self, what, true, seconds=30):
        began = time.monotonic()
        while not true(look := self.ask("look")) and time.monotonic() < began + seconds:
            time.sleep(0.25)
        took = time.monotonic() - began
        self.played.say(self.name, f"{what}, after {took:.1f} s" if true(look) else f"NOT after {took:.0f} s: {what}")
        return look

    def fill(self, mib):
        areas = sum(what.startswith("filled ") for what in self.ask("look")["said"])
        self.ask("fill", mib=mib)
        said = self.until(f"{mib} MiB are full of the pattern", lambda look: {f"filled {areas}", "fill failed"} & look["said"].keys(), 60)["said"]
        if f"filled {areas}" not in said:
            sys.exit(f"{self.name} did not fill its memory: {said.get('fill failed')}")
        self.ask("count")

    def check(self, number):
        self.ask("check", number=number)
        self.until(f"check {number} is over", lambda look: f"checked {number}" in look["said"] and all(
            slot["ring"] == "answered" for slot in look["slots"].values()), 60)


def main(what="", *words):
    if what == "play" and len(words) == 3 and words[2] in ("before", "during"):
        one = Round(*words)
        with key_search.searched_after(one.folder, words[0], (), SERVER):
            try:
                one.play()
            finally:
                one.end()
        words = words[1:2]
    elif what != "judge" or len(words) != 1:
        sys.exit(__doc__)
    verdict = judge(pathlib.Path(words[0]))
    print(verdict)
    return 0 if verdict.startswith("WENT ON") else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
