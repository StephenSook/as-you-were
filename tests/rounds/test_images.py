# SPDX-License-Identifier: Apache-2.0
"""PLAYED, on Linux loopback: the round with stock images, with two programs that count as our lines in Node.js and Java do, and
one MySQL of which only the client's lines are played. The six real images run in no test here: they need a server."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile

import pytest

import images
import images_judge
import run
from stand import Stand
import stock

SURVIVES = dict(away=1.5, takeover=True, lingers=0.1, boots=2)
COUNTS = """import secrets, socket, threading
life, n, lock = secrets.token_hex(16), 0, threading.Lock()
def talk(c):
    global n
    for word in c.makefile():
        with lock:
            n += word == "add\\n"
            c.sendall(f"{n} {life}\\n".encode())
all = socket.create_server(("localhost", 0))
print(all.getsockname()[1], flush=True)
while True:
    threading.Thread(target=talk, args=(all.accept()[0],), daemon=True).start()
"""


class Played(images.Counter):
    """The program runs on this computer and stands still or ends with the played server."""

    def create(self, rig, owner):
        self.children, self.machine = [], "m-" + self.name
        rig.services.append(self)
        self.begins()

    def begins(self):
        self.children.append(subprocess.Popen([sys.executable, "-I", "-c", COUNTS], stdout=subprocess.PIPE, text=True))
        self.target = "localhost", int(self.children[-1].stdout.readline())


class Server(Stand):
    def __init__(self, folder, **kind):
        self.services = []
        super().__init__(folder, **kind)

    def create(self, owner):
        self.inspection()

    def vx(self, *args, timeout=60):
        if args[:2] == ("machine", "exec"):
            service, = [one for one in self.services if one.machine == args[2]]
            return f"{self.boots_of.get(service.name, 'boot')}\n1 5 /sbin/init\n{service.children[-1].pid} 77 /usr/bin/{service.program}\n"
        return super().vx("machine", "get", self.machine, "--json") if args[:2] == ("machine", "get") else super().vx(*args, timeout=timeout)

    boots_of = {}

    def end(self, child):
        super().end(child)
        for service in self.services:
            self.halt(service.children[-1], signal.SIGKILL if self.new else signal.SIGSTOP)
            if self.away is not None:
                self.later(self.away, self.wake, service.children[-1])

    def stop(self):
        super().stop()
        for service in self.services:
            for child in service.children:
                child.kill()
                child.wait(timeout=5)


def played(folder, crash=True, planted=lambda rig, services: None, **kind):
    root = folder / "results" / "1-played"
    root.mkdir(parents=True)
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(folder)
        (folder / "a").mkdir(0o700)
        rig = Server(folder / "a", **kind)
        services = [Played(name, name + "@played") for name in ("node", "java")]
        for service in services:
            service.program = service.name
        planted(rig, services)
        bound = folder / "a", dict(qemu_pid=1, start_ticks=1)
        patch.setattr(run, "target", lambda rig: bound)
        patch.setattr(run, "origin", lambda: ("0" * 40, True))
        patch.setattr(images, "region", lambda rig: dict(keeps=False))
        patch.setattr(images, "AFTER", 2)
        try:
            with ExitStack() as stack:
                images.play(root, argparse.Namespace(takeover=kind.get("takeover", False), crash=crash), stack, rig, services, bound)
        finally:
            rig.stop()
    return root


@pytest.fixture(scope="session")
def survived(tmp_path_factory):
    return played(tmp_path_factory.mktemp("images"), **SURVIVES)


@pytest.fixture
def copy(survived, tmp_path):
    return Path(shutil.copytree(survived, tmp_path / "run"))


def verdicts(root):
    said = images_judge.report(root)
    return said["witness"], {name: (row["verdict"], row["reasons"][0]) for name, row in said["images"].items()}


def test_each_image_goes_on_and_has_a_verdict_of_its_own(survived, replay):
    assert verdicts(survived) == ("PASS", {"node": ("PASS", "went_on"), "java": ("PASS", "went_on")})
    said = images_judge.report(survived)
    assert images_judge.expected(survived, said) and all(row["silent_ms"] >= 1400 for row in said["images"].values())
    assert replay(survived / "1-panic") == ("PASS", "crash_survived")


def test_the_control_without_our_part_loses_every_connection(tmp_path):
    root = played(tmp_path, new=True)
    witness, found = verdicts(root)
    assert witness == "FAIL" and {verdict for verdict, _ in found.values()} == {"FAIL"}
    assert images_judge.expected(root, images_judge.report(root))


def test_a_try_without_a_crash_counts_for_nothing(tmp_path):
    root = played(tmp_path, crash=False, **SURVIVES)
    assert verdicts(root)[1] == {"node": ("INCOMPLETE", "no_crash"), "java": ("INCOMPLETE", "no_crash")}
    assert images_judge.expected(root, images_judge.report(root))


def edit(root, name, change):
    lines = [json.loads(line) for line in (root / name).read_text().splitlines()]
    (root / name).write_text("".join(json.dumps(line) + "\n" for line in change(lines)))


def on(what, change):
    """Changes the last line of this kind of `java` alone."""
    def of(root):
        def edited(lines):
            mine = [line for line in lines if line["client"] == "java" and line.get("what", line.get("when")) == what]
            change(mine[-1])
            return lines
        edit(root, "clients.jsonl" if what in ("ask", "connection", "begin") else "processes.jsonl", edited)
    return of


def ended(how):
    def change(line):
        del line["said"]
        line["ended"] = how
    return on("ask", change)


def early(root):
    """The clients ask nothing more once the crash is over."""
    asked = [row["data"]["asked_ns"] for row in images_judge.rows(root / "1-panic/events.jsonl") if row["step"] == "panic"][0]
    edit(root, "clients.jsonl", lambda lines: [line for line in lines if line["what"] != "ask" or line["client"] != "java"
                                              or line["sent_ns"] < asked + 5 * 10**8])


def without_a_wait(root):
    """The one question of `java` that waited through the crash gets its answer at once."""
    def change(lines):
        longest = max((line for line in lines if line["client"] == "java" and line["what"] == "ask"), key=lambda line: line["t_ns"] - line["sent_ns"])
        longest["t_ns"] = longest["sent_ns"] + 1000
        return lines
    edit(root, "clients.jsonl", change)


@pytest.mark.parametrize("change,verdict,reason", [
    (ended("TimeoutError"), "FAIL", "no_answer"), (ended("ConnectionResetError"), "FAIL", "connection_ended"),
    (on("connection", lambda line: line["found"][0].update(port=1)), "FAIL", "another_connection"),
    (on("connection", lambda line: line.update(found=[])), "FAIL", "another_connection"),
    (on("ask", lambda line: line["said"].update(value="another")), "FAIL", "another_value"),
    (on("ask", lambda line: line["said"].update(n=line["said"]["n"] + 1)), "FAIL", "miscounted"),
    (on("after", lambda line: line.update(boot="another")), "FAIL", "machine_started_again"),
    (on("after", lambda line: line["programs"][0].__setitem__(1, 78)), "FAIL", "program_started_again"),
    (on("after", lambda line: line.update(programs=[])), "INCOMPLETE", "missing_processes"),
    (early, "INCOMPLETE", "too_few_after"), (without_a_wait, "INCOMPLETE", "met_no_crash")])
def test_what_is_planted_in_one_image_is_said_of_that_one_alone(copy, change, verdict, reason):
    change(copy)
    assert verdicts(copy) == ("PASS", {"node": ("PASS", "went_on"), "java": (verdict, reason)})
    assert not images_judge.expected(copy, images_judge.report(copy))


def test_without_the_witness_or_the_search_for_keys_nothing_is_said(copy):
    (copy / "key-scan.json").unlink()
    assert {found for found in verdicts(copy)[1].values()} == {("INCOMPLETE", "not_searched_for_keys")}
    (copy / "key-scan.json").write_text('{"key_scan": "checked"}')
    shutil.rmtree(copy / "1-panic")
    assert {found[0] for found in verdicts(copy)[1].values()} == {"INCOMPLETE"}


TRANSACTION = {("mysql", "rows"): [["1,2,3,4"]], ("another mysql", "hidden"): [["1,2,3"]], ("mysql", "commit"): [],
               ("another mysql", "there"): [["1,2,3,4"]]}


@pytest.mark.parametrize("which", [None, *TRANSACTION])
def test_the_open_transaction_of_mysql_is_asked_for(copy, which):
    """`java` is called mysql here, and what its session said of the transaction is played."""
    edit(copy, "processes.jsonl", lambda lines: [dict(line, client="mysql") if line["client"] == "java" else line for line in lines])
    edit(copy, "clients.jsonl", lambda lines: [dict(line, client="mysql") if line["client"] == "java" else line for line in lines] + [
        dict(client=client, what=what, asked=what, said=[["1"]] if (client, what) == which else said, sent_ns=1, t_ns=2)
        for (client, what), said in TRANSACTION.items()])
    (copy / "images.json").write_text('{"node": "", "mysql": ""}')
    want = ("PASS", "went_on") if which is None else ("FAIL", "transaction_" + which[1])
    assert verdicts(copy)[1] == {"node": ("PASS", "went_on"), "mysql": want}


def test_the_images_are_named_by_their_digest():
    assert len(images.IMAGES) == 6
    for name, (kind, image) in images.IMAGES.items():
        assert images.re.fullmatch(r"docker\.io/[a-z/-]+:[\w.-]+@sha256:[0-9a-f]{64}", image) and kind.program, name


class Asked:
    """What is asked of virtax to make a machine, and an answer for its port."""

    def __init__(self, callers, address, let):
        self.who, self.port, self.asked = callers, dict(id="p", address=address, port=30001, **({} if let is None else {"from": let})), []

    def callers(self):
        return self.who

    def vx(self, *args, **kind):
        return ""

    def make(self, owner, kind, *args, command=()):
        self.asked.append((kind, args))
        return self.port if kind == "port" else dict(id=kind)


HERE, OTHER = "203.0.113.7/32", "198.51.100.0/24"
MAKERS = {name: lambda rig, owner, kind=kind, image=image: kind("one", image).create(rig, owner) for name, (kind, image) in images.IMAGES.items()}
MAKERS["stock.py"] = lambda rig, owner: stock.service(rig, owner, "redis", 6379)


@pytest.mark.parametrize("make", MAKERS.values(), ids=MAKERS)
@pytest.mark.parametrize("callers,address,let,well", [
    ([HERE], "8.8.8.8", [HERE], True), ([HERE], "8.8.8.8", None, False), ([HERE], "8.8.8.8", [], False), ([HERE], "8.8.8.8", [OTHER], False),
    ([HERE], "8.8.8.8", [HERE, OTHER], False), ([], "192.168.177.11", None, True), ([], "8.8.8.8", None, False), ([], "192.168.177.11", [OTHER], False)])
def test_no_port_of_an_image_is_open_to_others(make, callers, address, let, well):
    """virtax takes a public port off the card before the server's firewall sees the packet. So the port itself has to say who may come."""
    rig, owner = Asked(callers, address, let), argparse.Namespace(run="r")
    if well:
        make(rig, owner)
    else:
        with pytest.raises(ValueError, match="the port is open to others"):
            make(rig, owner)
    asked, = [args for kind, args in rig.asked if kind == "port"]
    assert [asked[at + 1] for at, word in enumerate(asked) if word == "--from"] == callers


@pytest.mark.parametrize("make", MAKERS.values(), ids=MAKERS)
def test_nothing_is_made_when_nobody_can_say_who_may_come(make):
    rig = Asked([HERE], "8.8.8.8", [HERE])
    rig.callers = lambda: (_ for _ in ()).throw(ValueError("listener address"))
    with pytest.raises(ValueError, match="listener address"):
        make(rig, argparse.Namespace(run="r"))
    assert not rig.asked


RECORDED = Path(__file__).resolve().parents[2] / "results/images"
RUNS = sorted(path.name.removesuffix(".tar.xz") for path in RECORDED.glob("*.tar.xz"))


def test_the_recorded_images_are_counted_again():
    if RUNS:
        assert "\n".join(images_judge.count(RECORDED)) + "\n" == (RECORDED / "count.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", RUNS)
def test_both_judges_say_the_same_of_the_witness_beside_the_images(name, tmp_path, replay):
    with tarfile.open(RECORDED / f"{name}.tar.xz") as packed:
        packed.extractall(tmp_path, filter="data")
    said = images_judge.report(tmp_path / name)
    assert replay(tmp_path / name / "1-live")[0] == "PASS" and replay(tmp_path / name / "1-panic")[0] == said["witness"]
    assert images_judge.expected(tmp_path / name, said)


def test_the_page_says_what_was_counted():
    """Each image has its row, with the wait that count.txt gives, and the page names the digests that ran."""
    if not RUNS:
        return
    page, text = ((RECORDED / name).read_text(encoding="utf-8") for name in ("README.md", "count.txt"))
    ours, control = (dict(re.findall(r"^  (\w+) (.*)$", text.split(f"== {name}:")[1].split("== ")[0], re.M)) for name in ("images-1", "images-plain-1"))
    titles = dict(zip(("nginx", "mysql", "memcached", "vault", "node", "java"), re.findall(r"^\| (?!Image )([^|]+?) \| .* \| went on \| ([\d,]+) ms \|", page, re.M)))
    assert set(ours) == set(control) == set(titles) and all(line.startswith("FAIL ") for line in control.values())
    for name, (title, wait) in titles.items():
        assert ours[name] == f"PASS went_on silent for {wait} ms" and name in title.lower().replace(".js", ""), name
    longest = max((wait for _, wait in titles.values()), key=lambda wait: int(wait.replace(",", "")))
    assert f"The longest wait of a client was {longest} ms." in page
    for name in RUNS:
        with tarfile.open(RECORDED / f"{name}.tar.xz") as packed:
            ran = json.loads(packed.extractfile(f"{name}/images.json").read())
        assert ran == {name: image for name, (_, image) in images.IMAGES.items()}
        assert all(image.split("@sha256:")[1] in (RECORDED / "PLAN-IMAGES.md").read_text(encoding="utf-8") for image in ran.values())
