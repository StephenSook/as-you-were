# SPDX-License-Identifier: Apache-2.0
"""What loop.py and guest.py do without a server: a silence is measured, an end and another start are seen, and a visitor
gets nothing but the few answers that there are."""
import hashlib
import io
import json
import os
from pathlib import Path
import random
import re
import signal
import socket
import subprocess
import sys
import tarfile
import threading
import time
import types

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import crowd  # noqa: E402
import crowd_count  # noqa: E402
import loop  # noqa: E402


def free_port():
    """A port below those that the kernel gives to every connection that goes out. One of these could be taken again before the
    server of the test has it."""
    first = int(Path("/proc/sys/net/ipv4/ip_local_port_range").read_text().split()[0])
    for port in random.sample(range(10000, max(first, 20000)), 100):
        try:
            socket.create_server(("0.0.0.0", port)).close()
            return port
        except OSError:  # ignored: it is taken, and the next one is tried
            continue
    raise AssertionError("no free port")


OWN = "/the-loops-own"


class Guest:
    """The program as a machine runs it, handed over as one word. `other` changes a line of it, so that a test need not wait."""

    def __init__(self, folder, each=0, named="-", site="-", console="-", other=()):
        self.state, self.port, self.words = folder / "state.json", free_port(), [OWN, str(each), named, site, console]
        self.text = (HERE / "guest.py").read_text()
        for line, new in other:
            assert self.text.count(line) == 1
            self.text = self.text.replace(line, new)
        self.start()

    def start(self):
        self.child = subprocess.Popen([sys.executable, "-I", "-c", self.text, *self.words, str(HERE / "page"), str(self.state), str(self.port)])
        for _ in range(100):
            try:
                return socket.create_connection(("127.0.0.1", self.port), 1).close()
            except OSError:
                time.sleep(0.1)
        raise AssertionError("the guest does not listen")

    def says(self, request):
        with socket.create_connection(("127.0.0.1", self.port), 5) as s:
            s.settimeout(5)
            s.sendall(request)
            s.shutdown(socket.SHUT_WR)
            got = b""
            while part := s.recv(65536):
                got += part
        return got

    def places(self):
        return json.loads(self.says(f"GET {OWN} HTTP/1.1\r\n\r\n".encode()).split(b"\r\n\r\n", 1)[1])["open"]


@pytest.fixture
def make(tmp_path):
    made = []

    def one(**more):
        made.append(Guest(tmp_path, **more))
        return made[-1]
    yield one
    for old in made:
        old.child.kill()
        old.child.wait()


@pytest.fixture
def guest(make):
    return make()


# Everything that is counted in ticks, thirty times as fast.
SOON = ("WAIT, LEAVE, YIELD = 600, 50, 10", "WAIT, LEAVE, YIELD = 20, 5, 10")


def until(true, seconds=10):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end
        time.sleep(0.05)


def listeners(guest, folder):
    both = loop.Asker(("127.0.0.1", guest.port), folder / "asker.jsonl", OWN), loop.Stream(("127.0.0.1", guest.port), folder / "stream.jsonl")
    for one in both:
        one.start()
        until(lambda one=one: len(one.at) > 5)
    return both


def test_a_silence_is_measured_on_both_connections_and_neither_ends(guest, tmp_path):
    asker, stream = listeners(guest, tmp_path)
    begin = loop.now()
    guest.child.send_signal(signal.SIGSTOP)
    time.sleep(1.5)
    guest.child.send_signal(signal.SIGCONT)
    until(lambda: asker.at[-1] > loop.now() - 2e8 and stream.at[-1] > loop.now() - 2e8)
    time.sleep(0.5)
    for one in (asker, stream):
        silent, back = one.longest(begin, loop.now())
        assert 1450 < silent < 2200 and back - begin > 1.4e9
        assert one.ended is None and one.wrong is None
    # A span without the silence has none.
    assert asker.longest(loop.now() - 3 * 10**8, loop.now())[0] < 1000


def test_a_round_forgets_what_was_before_it_and_no_silence_that_reaches_into_it(tmp_path):
    one = loop.Listener(("127.0.0.1", 1), tmp_path / "x")
    one.at = [n * 10**9 for n in (1, 2, 3, 9, 10, 11)]
    one.forget(5 * 10**9)
    assert one.at == [n * 10**9 for n in (3, 9, 10, 11)]
    assert one.longest(5 * 10**9, 11 * 10**9) == (6000.0, 9 * 10**9)
    one.forget(0)
    assert len(one.at) == 4


def test_an_end_is_seen_and_no_second_connection_is_opened(guest, tmp_path):
    asker, stream = listeners(guest, tmp_path)
    guest.child.kill()
    guest.child.wait()
    until(lambda: asker.ended and stream.ended)
    guest.start()
    time.sleep(1)
    assert not asker.is_alive() and not stream.is_alive()
    assert "error" in json.loads((tmp_path / "asker.jsonl").read_text().splitlines()[-1])


def test_another_start_and_an_answer_out_of_order_are_wrong(tmp_path):
    class Fake(loop.Asker):
        own = "/own"

        def answers(self, *all_of_them):
            for one in all_of_them:
                body = json.dumps(dict(dict(boot="a", run="r", look=dict(times=1, ever_bad=0)), **one)).encode()
                yield b"HTTP/1.1 200 OK\r\ncontent-length: %d\r\n\r\n" % len(body) + body

    def play(*said):
        import io
        one = Fake(("", 0), tmp_path / "x", "/own")
        one.out = io.StringIO()

        class Wire:
            def sendall(self, _):
                pass
        with pytest.raises(ConnectionError):
            one.talk(Wire(), io.BytesIO(b"".join(one.answers(*said))))
        return one.wrong

    assert play(dict(count=1, up=1), dict(count=2, up=2)) is None
    assert "came after" in play(dict(count=2, up=1), dict(count=2, up=2))
    assert "came after" in play(dict(count=1, up=2), dict(count=2, up=1))
    assert "another start" in play(dict(count=1, up=1), dict(count=2, up=2, boot="b"))
    assert "another start" in play(dict(count=1, up=1), dict(count=2, up=2, run="s"))


@pytest.mark.parametrize("request_, code", [
    (b"POST /state.json HTTP/1.1\r\n\r\n", 405), (b"PUT / HTTP/1.1\r\n\r\n", 405), (b"GET /../../etc/passwd HTTP/1.1\r\n\r\n", 404),
    (b"GET /state.json HTTP/1.1\r\n\r\n", 404), (b"GET /%2e%2e/guest.py HTTP/1.1\r\n\r\n", 404), (b"nonsense\r\n\r\n", 400)])
def test_a_visitor_gets_nothing_else(guest, request_, code):
    assert guest.says(request_).startswith(b"HTTP/1.1 %d " % code)


def test_what_a_visitor_sends_does_not_come_back(guest):
    said = guest.says(b"GET /state?PLANTED HTTP/1.1\r\nUser-Agent: PLANTED\r\nHost: PLANTED\r\n\r\n")
    assert said.startswith(b"HTTP/1.1 200 ") and b"PLANTED" not in said
    assert guest.says(b"GET / HTTP/1.1\r\n" + b"X: " + b"a" * 20000 + b"\r\n\r\n") == b""


def test_streams_have_a_bound_and_give_their_place_back(guest):
    ask, held = b"GET /stream HTTP/1.1\r\n\r\n", []
    for _ in range(200):
        s = socket.create_connection(("127.0.0.1", guest.port), 5)
        s.sendall(ask)
        assert s.recv(15) == b"HTTP/1.1 200 OK"
        held.append(s)
    assert guest.says(ask).startswith(b"HTTP/1.1 503 ")
    assert guest.says(b"GET / HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 200 ")
    for s in held:
        s.close()
    until(lambda: json.loads(guest.says(b"GET /state HTTP/1.1\r\n\r\n").split(b"\r\n\r\n", 1)[1])["open"] == 0)


def test_the_state_reaches_an_open_stream_and_a_broken_one_does_not(guest):
    def tell(text):
        new = guest.state.with_suffix(".new")
        new.write_text(text)
        os.replace(new, guest.state)

    def known():
        return json.loads(guest.says(b"GET /state HTTP/1.1\r\n\r\n").split(b"\r\n\r\n", 1)[1])["loop"]
    with socket.create_connection(("127.0.0.1", guest.port), 5) as s, s.makefile("rb") as f:
        s.sendall(b"GET /stream HTTP/1.1\r\n\r\n")
        assert known() is None
        tell('{"crashes": 3}')
        until(lambda: known() == {"crashes": 3})
        while b'"crashes":3' not in f.readline():
            pass
        tell('{"crashes": ')
        time.sleep(0.5)
        assert known() == {"crashes": 3}


class Visitor:
    """One stream, line by line, as a browser reads it."""

    def __init__(self, guest, *heads):
        self.s, code = listens(guest, *heads)
        assert code == 200
        self.f, self.n, self.mine = self.s.makefile("rb"), 0, []
        self.until(lambda: self.mine)
        self.number, self.end = self.mine[0]["number"], self.mine[0]["link"]

    def until(self, true):
        while not true():
            line = self.f.readline()
            assert line, "the stream ended"
            if line.startswith(b"data: "):
                said = json.loads(line[6:])
                self.n = said["n"]
                self.mine += [said["mine"]] if "mine" in said else []

    def report(self, guest, number=None, end=None, seconds=0, head=""):
        said = guest.says(f"GET /lost/{number or self.number}/{end or self.end}/{seconds} HTTP/1.1\r\n{head}\r\n".encode())
        return int(said.split(b" ")[1]), json.loads(said.split(b"\r\n\r\n", 1)[1] or b"null")

    def close(self):
        self.f.close()
        self.s.close()


def panics(guest, crashes, ago=0.0):
    new = guest.state.with_suffix(".new")
    new.write_text(json.dumps(dict(crashes=crashes, ago=ago)))
    os.replace(new, guest.state)


def known(guest):
    return json.loads(guest.says(b"GET /state HTTP/1.1\r\n\r\n").split(b"\r\n\r\n", 1)[1])


def before(link, times=1):
    back = bytes.fromhex(link)
    for _ in range(times):
        back = hashlib.sha256(back).digest()
    return back.hex()


def test_after_each_panic_a_visitor_gets_the_link_before_and_nobody_elses(guest):
    panics(guest, 0)
    until(lambda: known(guest)["loop"])
    one, other = Visitor(guest), Visitor(guest)
    assert (one.number, other.number) == (1, 2) and one.end != other.end and one.mine == [dict(number=1, survived=0, link=one.end)]
    time.sleep(0.5)
    panics(guest, 1)
    for visitor in (one, other):
        visitor.until(lambda visitor=visitor: len(visitor.mine) > 1)
        assert visitor.mine[1]["survived"] == 1 and before(visitor.mine[1]["link"]) == visitor.end
    # It came when that panic was over, and the next one is its first.
    late = Visitor(guest)
    panics(guest, 1)
    time.sleep(0.3)
    panics(guest, 2)
    one.until(lambda: len(one.mine) > 2)
    late.until(lambda: len(late.mine) > 1)
    assert before(one.mine[2]["link"], 2) == one.end and late.mine[1]["survived"] == 1 and before(late.mine[1]["link"]) == late.end
    for visitor in (one, other, late):
        visitor.close()


def test_a_chain_is_whole_from_its_end_to_its_secret_and_then_there_is_no_link(make):
    guest = make(other=[("LINKS, KEEP = 6000, 100", "LINKS, KEEP = 6, 2")])
    panics(guest, 0)
    until(lambda: known(guest)["loop"])
    one = Visitor(guest)
    for crashes in range(1, 8):
        time.sleep(0.15)
        panics(guest, crashes)
        one.until(lambda: len(one.mine) > crashes)
    assert [said["survived"] for said in one.mine] == list(range(8)) and one.mine[7]["link"] is None
    assert all(before(said["link"], said["survived"]) == one.end for said in one.mine[:7])
    one.close()


def test_who_comes_after_a_panic_that_is_told_late_has_not_survived_it(guest):
    panics(guest, 0)
    until(lambda: known(guest)["loop"])
    one = Visitor(guest)
    time.sleep(1.5)
    late = Visitor(guest)
    panics(guest, 1, ago=1.0)
    one.until(lambda: len(one.mine) > 1)
    until(lambda: (known(guest)["tally"]["last"] or {}).get("on") == 1)
    n = late.n
    late.until(lambda: late.n > n + 5)
    assert len(late.mine) == 1 and known(guest)["tally"]["last"] == dict(open=1, on=1, ended=0)
    one.close()
    late.close()


def test_the_loop_sees_a_machine_that_lost_its_secrets(make, tmp_path):
    for guest, wrong in ((make(), None), (make(other=[("""link = hashed(one["links"][kept], more).hex()""", """link = secrets.token_hex(32) if went else one["end"].hex()""")]), "did not know")):
        panics(guest, 0)
        until(lambda guest=guest: known(guest)["loop"])
        stream = loop.Stream(("127.0.0.1", guest.port), tmp_path / f"stream-{wrong}.jsonl")
        stream.start()
        until(lambda stream=stream: len(stream.at) > 5)
        for crashes in (1, 2):
            panics(guest, crashes)
            until(lambda stream=stream, crashes=crashes: stream.fitted == crashes)
        assert stream.ended is None and (wrong in stream.wrong if wrong else stream.wrong is None)
        stream.over.set()
        stream.join(5)


def test_what_went_through_a_panic_is_counted_when_the_other_side_has_confirmed_it(make):
    # Long lines, so that the two kernels hold no more for a visitor who does not read, and what waits for it is not confirmed.
    guest = make(other=[('''line = f'{{"n":{one["n"]}\'''', '''line = f'{{"pad":"{"x" * 2000}","n":{one["n"]}\'''')])
    panics(guest, 0)
    until(lambda: known(guest)["loop"])
    reads, leaves, deaf = Visitor(guest), Visitor(guest), Never(guest.port, 1, b"GET /stream HTTP/1.1\r\n\r\n")
    end = time.monotonic() + 4
    reads.until(lambda: time.monotonic() > end)
    leaves.close()
    until(lambda: known(guest)["open"] == 2)
    panics(guest, 1, ago=2.0)
    reads.until(lambda: len(reads.mine) > 1)
    n = reads.n
    reads.until(lambda: reads.n > n + 5)
    assert known(guest)["tally"] == dict(opened=3, carried=1, lost=0, near=0, unheard=0, last=dict(open=3, on=1, ended=1))
    deaf.close()
    until(lambda: known(guest)["tally"]["last"] == dict(open=3, on=1, ended=2))
    reads.close()


def test_a_loss_counts_once_and_changes_nothing_else(guest):
    panics(guest, 0)
    until(lambda: known(guest)["loop"])
    one, other, third = Visitor(guest), Visitor(guest), Visitor(guest)
    for number, end in ((other.number, None), (9, None), (one.number, other.end), (one.number, "x"), ("1x", None), ("%31", None), (one.number, f"{one.end}/1")):
        assert one.report(guest, number, end)[0] == 404
    for seconds in ("", "-1", "1.5", "1" * 40, "1/2"):
        assert one.report(guest, seconds=seconds)[0] == 404
    assert known(guest)["tally"]["lost"] == 0 and known(guest)["open"] == 3
    time.sleep(1.2)
    panics(guest, 1)
    third.until(lambda: len(third.mine) > 1)
    # The machine has not heard of its end: the report ends that stream, and no other.
    assert one.report(guest) == (200, dict(counted=True, lost=1, near=1))
    until(lambda: known(guest)["open"] == 2)
    assert one.report(guest) == (200, dict(counted=True, lost=1, near=1))
    # This one had ended here already, long before the panic.
    other.close()
    until(lambda: known(guest)["open"] == 1)
    assert other.report(guest, seconds=600)[1]["lost"] == 2
    said = known(guest)["tally"]
    assert (said["opened"], said["lost"], said["near"], said["unheard"]) == (3, 2, 1, 0)
    n = third.n
    third.until(lambda: third.n > n + 5)
    third.close()


def test_one_address_can_not_report_as_many_losses_as_it_likes(make):
    guest = make(each=200, named="x-real-ip", other=[("KNOWN, LOSSES, NEAR = 5000, 20,", "KNOWN, LOSSES, NEAR = 5000, 2,")])
    head, codes = "X-Real-IP: 198.51.100.7", []
    for _ in range(4):
        one = Visitor(guest, head)
        codes.append(one.report(guest, head=f"{head}\r\n")[0])
        one.close()
    assert codes == [200, 200, 503, 503]
    another = Visitor(guest, "X-Real-IP: 198.51.100.8")
    assert another.report(guest, head="X-Real-IP: 198.51.100.8\r\n") == (200, dict(counted=True, lost=3, near=0))
    assert known(guest)["tally"]["unheard"] == 2
    another.close()


def test_only_chosen_lines_of_a_console_are_shown_and_none_with_an_address():
    console = ("[   47.794913] sysrq: Trigger a crash\r\n[   47.795041] Kernel panic - not syncing: sysrq triggered crash\r\n"
               "[   47.796239] CPU: 1 UID: 0 PID: 3008 Comm: bash\r\n[    0.000000] Kernel command line: secret=1\r\n"
               "raise-first: all 2 processors of the dead Linux stopped, 910 ms ago; processor 1 had crashed\r\n"
               "raise-next:   1984 ms machine mch_2f8ebe0e8066de5c2a93 goes on\r\nraise-next:   1975 ms the network is there\r\n"
               "raise-first: it went on in a second Linux with 1 of 1 machines\r\n"
               "raise-first: it went on in a second Linux with 10.1.2.3\r\nKernel panic - not syncing: at 52:54:00:12:34:56\r\n")
    lines = loop.shown(console)
    assert len(lines) == 5 and lines[1].endswith("sysrq triggered crash") and lines[-1].endswith("1 of 1 machines")


PANIC = b"[  187.992715] Kernel panic - not syncing: sysrq triggered crash\r\n"


class Consoles:
    """console.py with two consoles that are files of the test."""

    def __init__(self, folder, who="all", each=0, named="-"):
        self.files, self.port = {name: folder / f"console-{name}.txt" for name in "AB"}, free_port()
        for file in self.files.values():
            file.write_bytes(b"[    1.000000] Kernel panic - not syncing: an old one\r\n")
        self.child = subprocess.Popen([sys.executable, "-I", str(HERE / "console.py"), str(self.port), who, str(each), named,
                                       *(f"{name}={file}" for name, file in self.files.items())])
        until(lambda: f":{self.port:04X} 00000000:0000 0A" in Path("/proc/net/tcp").read_text())

    def write(self, name, text):
        with self.files[name].open("ab") as file:
            file.write(text)

    def asks(self, more="", what="GET / HTTP/1.1", own="127.0.0.1"):
        s = socket.create_connection(("127.0.0.1", self.port), 5, source_address=(own, 0))
        s.sendall(f"{what}\r\n{more}\r\n".encode())
        return s


def told_by(s, seconds):
    """All that a stream of console.py says in this time, up to the end of a line. The first time its head is before that."""
    got, end = b"", time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0 or got and not got.endswith(b"\n\n"):
        s.settimeout(max(left, 0.01) if left > 0 else 5)
        try:
            part = s.recv(65536)
        except TimeoutError:
            assert left > 0
            continue
        assert part
        got += part
    return [json.loads(part[6:]) for part in got.split(b"\r\n\r\n", 1)[-1].decode().split("\n\n") if part]


@pytest.fixture
def consoles(tmp_path):
    made = []

    def one(**more):
        made.append(Consoles(tmp_path, **more))
        return made[-1]
    yield one
    for old in made:
        old.child.kill()
        old.child.wait()


def lines_of(said):
    return [line for one in said for line in one["lines"]]


def test_a_line_of_a_console_is_told_when_it_is_whole_and_nothing_else_of_it(consoles):
    both = consoles()
    with both.asks() as s:
        quiet = told_by(s, 1.8)
        assert len(quiet) >= 3 and not lines_of(quiet)  # It speaks also without a line, and tells nothing from before it began.
        both.write("B", b"[  187.992600] sysrq: Trigger a crash\r\nsecret=1\r\n" + PANIC[:30])
        before = time.time()
        (first,) = lines_of(told_by(s, 0.7))
        assert (first["server"], first["text"]) == ("B", "[  187.992600] sysrq: Trigger a crash")
        assert abs(first["at"] - before) < 0.5 and first["ago"] < 0.5
        both.write("A", b"Kernel panic - not syncing: at 10.1.2.3\r\n")
        both.write("B", PANIC[30:])
        (second,) = lines_of(told_by(s, 0.7))
        assert (second["server"], second["text"]) == ("B", PANIC.decode().strip())


def test_who_comes_during_a_crash_hears_the_lines_that_were_and_how_long_ago(consoles):
    both = consoles()
    both.write("A", PANIC)
    time.sleep(1.5)
    with both.asks() as s:
        first, *others = told_by(s, 1.8)
    assert [line["server"] for line in first["lines"]] == ["A"] and 1 < first["lines"][0]["ago"] < 3
    assert len(others) >= 2 and not lines_of(others)
    assert [one["n"] for one in (first, *others)] == list(range(1, len(others) + 2))


def test_the_consoles_are_for_the_proxy_alone_and_each_visitor_has_a_bound(consoles):
    both = consoles(who="127.0.0.2", each=2, named="X-Real-IP")
    try:
        with both.asks("X-Real-IP: 198.51.100.9\r\n") as s:
            assert s.recv(100) == b""
    except ConnectionError:  # Its end came before the request was written.
        pass
    visitor = [both.asks("X-Real-IP: 198.51.100.7\r\n", own="127.0.0.2") for _ in range(2)]
    assert [s.recv(12) for s in visitor] == [b"HTTP/1.1 200"] * 2
    third, another = (both.asks(f"X-Real-IP: 198.51.100.{n}\r\n", own="127.0.0.2") for n in (7, 8))
    assert (third.recv(12), another.recv(12)) == (b"HTTP/1.1 503", b"HTTP/1.1 200")
    for s in (*visitor, third, another):
        s.close()


def ends(s):
    """Whether the other side has ended this connection without an answer."""
    s.settimeout(3)
    try:
        return s.recv(100) == b""
    except TimeoutError:
        return False
    except ConnectionError:
        return True


def test_a_visitor_with_an_address_of_its_own_has_a_bound_too_and_what_never_asks_counts(consoles):
    both = consoles(each=2)
    asks = both.asks()
    assert asks.recv(12) == b"HTTP/1.1 200"
    never = socket.create_connection(("127.0.0.1", both.port), 5)  # Still in its header.
    never.sendall(b"GET / HTTP/1.1\r\nX: ")
    time.sleep(0.3)
    third = socket.create_connection(("127.0.0.1", both.port), 5)
    assert ends(third)
    another = both.asks(own="127.0.0.3")
    assert another.recv(12) == b"HTTP/1.1 200"
    never.close()
    time.sleep(0.3)
    again = both.asks()  # Its place is free again.
    assert again.recv(12) == b"HTTP/1.1 200"
    for s in (asks, third, another, again):
        s.close()


def test_connections_that_never_ask_take_no_place_of_a_stream(consoles):
    both = consoles(who="127.0.0.2", each=2, named="X-Real-IP")
    heard = both.asks("X-Real-IP: 198.51.100.7\r\n", own="127.0.0.2")
    assert heard.recv(12) == b"HTTP/1.1 200"
    never = [socket.create_connection(("127.0.0.1", both.port), 5, source_address=("127.0.0.2", 0)) for _ in range(250)]
    time.sleep(0.5)
    assert ends(never[-1]) and lines_of(told_by(heard, 1)) == []
    # Whoever has not asked for a second gives its place to a newcomer, the oldest first.
    another = both.asks("X-Real-IP: 198.51.100.8\r\n", own="127.0.0.2")
    assert another.recv(12) == b"HTTP/1.1 200" and ends(never[0]) and not ends(never[1])
    for s in (heard, another, *never):
        s.close()


@pytest.mark.parametrize("who, each, named, word", [("all", "2", "X-Real-IP", "for one address"), ("all", "0", "X-Real-IP", "for one address"),
                                                    ("127.0.0.2", "2", "-", "all of them together"), ("127.0.0.2", "0", "Forwarded", "Forwarded")])
def test_the_consoles_refuse_a_bound_that_would_be_none(tmp_path, who, each, named, word):
    (tmp_path / "A").write_bytes(b"")
    done = subprocess.run([sys.executable, "-I", str(HERE / "console.py"), str(free_port()), who, each, named, f"A={tmp_path / 'A'}"],
                          capture_output=True, text=True, timeout=5)
    assert done.returncode == 2 and word in done.stderr


@pytest.mark.parametrize("what", ["POST / HTTP/1.1", "GET /console-A.txt HTTP/1.1", "GET /../etc/passwd HTTP/1.1", "x"])
def test_the_consoles_have_one_answer_and_no_other(consoles, what):
    with consoles().asks(what=what) as s:
        got = b""
        while part := s.recv(65536):
            got += part
    assert got.startswith(b"HTTP/1.1 404 ") and b"panic" not in got


def test_who_does_not_read_the_consoles_is_cut_off_and_the_others_hear_on(consoles):
    both = consoles()
    never = socket.socket()
    never.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    never.connect(("127.0.0.1", both.port))
    never.sendall(b"GET / HTTP/1.1\r\n\r\n")
    its = f":{never.getsockname()[1]:04X} "

    def more(s):
        both.write("A", PANIC * 300)
        told_by(s, 0.05)
        return not any(its in line and " 01 " in line for line in Path("/proc/net/tcp").read_text().splitlines())
    with both.asks() as s:
        until(lambda: more(s), 30)
        both.write("B", PANIC)
        until(lambda: any(line["server"] == "B" for line in lines_of(told_by(s, 0.3))))
    never.close()


def test_the_page_may_ask_the_consoles_and_no_other_place(make):
    address = "https://consoles.example"
    named, silent = make(console=address), make()

    def allowed(one):
        head, body = one.says(b"GET /state HTTP/1.1\r\n\r\n").split(b"\r\n\r\n", 1)
        return re.search(r"connect-src ([^;]*);", head.decode()).group(1), json.loads(body)["console"]
    assert allowed(named) == (f"'self' {address}", address)
    assert allowed(silent) == ("'self'", "")


class Never:
    """Visitors that ask for a large file again and again and never read a byte of it."""

    def __init__(self, port, number, ask=b"GET /anybody.woff2 HTTP/1.1\r\n\r\n" * 40, own="127.0.0.1"):
        self.all = []
        for _ in range(number):
            s = socket.socket()
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
            s.bind((own, 0))
            s.settimeout(5)
            try:
                s.connect(("127.0.0.1", port))
                s.sendall(ask)
            except (ConnectionResetError, BrokenPipeError):  # It was sent away, on a busy computer even before connect() was over.
                pass
            self.all.append(s)

    def gone(self):
        """How many of them were ended by the other side. Asked without reading: the kernel says it."""
        ended = 0
        for s in self.all:
            info = s.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 1)
            ended += info[0] != 1  # 1: established.
        return ended

    def close(self):
        for s in self.all:
            s.close()


def page_within(guest, seconds):
    begun = time.monotonic()

    def gets():
        try:
            return guest.says(b"GET / HTTP/1.1\r\n\r\n").startswith(b"HTTP/1.1 200 ")
        except OSError:  # Sent away.
            return False
    until(gets, seconds)
    return time.monotonic() - begun


@pytest.mark.parametrize("number", [100, 500])
def test_many_who_never_read_do_not_keep_an_honest_visitor_out(guest, number):
    never = Never(guest.port, number)
    assert page_within(guest, 5) < 5
    assert guest.places() <= 200 + 2
    never.close()


def test_who_never_reads_is_ended_and_its_place_is_free_again(make):
    guest = make(other=[SOON])
    never = Never(guest.port, 30)
    time.sleep(0.5)
    assert guest.places() > 25
    until(lambda: never.gone() == 30, 10)
    until(lambda: guest.places() == 1)
    never.close()


def test_a_stream_that_nobody_reads_is_ended_too(make):
    # Long lines: what the two kernels hold for such a visitor is full after some seconds and not after minutes.
    guest = make(other=[SOON, ('''line = f'{{"n":{one["n"]}\'''', '''line = f'{{"pad":"{"x" * 9000}","n":{one["n"]}\'''')])
    never = Never(guest.port, 200, b"GET /stream HTTP/1.1\r\n\r\n")

    def many():
        try:
            return json.loads(guest.says(b"GET /state HTTP/1.1\r\n\r\n").split(b"\r\n\r\n", 1)[1])["open"] > 100
        except OSError:  # Sent away: the 200 have every place until their requests are read.
            return False
    until(many)
    until(lambda: never.gone() == 200, 40)
    until(lambda: guest.places() == 1)
    never.close()


def test_one_address_has_a_bound_when_it_is_told_and_another_one_is_let_in(make):
    guest = make(each=20)
    held = Never(guest.port, 50, b"GET /stream HTTP/1.1\r\n\r\n", own="127.0.0.2")
    time.sleep(0.5)
    assert 20 <= guest.places() <= 21
    assert page_within(guest, 5) < 1
    held.close()


def listens(guest, *heads):
    """Asks for a stream with these lines as the proxy wrote them. The connection, and the code of the answer."""
    s = socket.create_connection(("127.0.0.1", guest.port), 5)
    s.settimeout(5)
    s.sendall(("GET /stream HTTP/1.1\r\n" + "".join(f"{one}\r\n" for one in heads) + "\r\n").encode())
    return s, int(s.recv(64).split(b" ")[1])


def test_behind_a_proxy_each_visitor_has_a_bound_by_the_address_that_the_proxy_says(make):
    guest = make(each=3, named="x-real-ip")
    held = []

    def codes(*asked):
        held.extend(listens(guest, *heads) for heads in asked)
        return [code for _, code in held[-len(asked):]]
    assert codes(*[("Host: x", "X-Real-IP: 198.51.100.7")] * 5) == [200, 200, 200, 503, 503]
    assert codes(("x-real-ip:198.51.100.8",)) == [200], "another visitor has to get in"
    # One visitor has a whole network of 64 bits.
    assert codes(*[(f"X-Real-IP: 2001:db8:1:2::{n}",) for n in range(1, 6)]) == [200, 200, 200, 503, 503]
    assert codes(("X-Real-IP: 2001:db8:1:3::1",)) == [200]
    # An IPv4 address can also be written as an IPv6 one. It is the same visitor, and all of those are not one.
    assert codes(*[(f"X-Real-IP: {one}",) for one in ("203.0.113.1", "::ffff:203.0.113.1", "::ffff:cb00:7101", "::ffff:203.0.113.1")]) == [200, 200, 200, 503]
    assert codes(*[(f"X-Real-IP: ::ffff:203.0.113.{n}",) for n in range(2, 7)]) == [200] * 5
    # Whoever the proxy says nothing of, or nothing that is an address, is one visitor with all others like that.
    assert codes((), ("X-Real-IP: x",), ("X-Real-IP: 198.51.100.9", "X-Real-IP: 198.51.100.10"), ("X-Real-IP:",)) == [200, 200, 200, 503]
    assert codes(("X-Real-IP: 198.51.100.7",)) == [503]
    held[0][0].close()
    until(lambda: codes(("X-Real-IP: 198.51.100.7",)) == [200])
    for s, _ in held:
        s.close()


def test_the_page_can_be_read_in_the_machine_whatever_its_files_may_here(tmp_path):
    for name in ("index.html", "page.js", "REUSE.toml"):
        (tmp_path / name).write_text(name)
        (tmp_path / name).chmod(0o600)
    with tarfile.open(fileobj=io.BytesIO(loop.packed(tmp_path))) as tar:
        assert [(one.name, one.mode) for one in tar] == [("index.html", 0o644), ("page.js", 0o644)]


def test_a_page_that_does_not_come_whole_is_seen(guest, tmp_path):
    loop.page_comes(("127.0.0.1", guest.port), HERE / "page")
    for name, text in (("index.html", "another one"), ("not-there.js", "")):
        folder = tmp_path / name
        folder.mkdir()
        (folder / name).write_text(text)
        with pytest.raises(ValueError, match=name):
            loop.page_comes(("127.0.0.1", guest.port), folder)


@pytest.mark.parametrize("answer", [b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\npage", b"no head at all\r\n\r\n", b""])
def test_a_page_that_is_torn_is_an_error_that_the_loop_waits_through(tmp_path, answer):
    (tmp_path / "index.html").write_text("page")
    with socket.create_server(("127.0.0.1", 0)) as server:
        def once():
            asks, _ = server.accept()
            with asks:
                asks.recv(4096)
                asks.sendall(answer)
        threading.Thread(target=once, daemon=True).start()
        with pytest.raises((ValueError, OSError)):  # What Loop.until takes for "not yet".
            loop.page_comes(server.getsockname(), tmp_path)


def test_the_page_has_words_for_every_state_of_the_servers_that_the_loop_tells():
    told = set(re.findall(r'phase="(\w+)"', (HERE / "loop.py").read_text()))
    words = re.search(r"const WORDS = \{(.*?)\n\}", (HERE / "page/page.js").read_text(), re.S)[1]
    assert told == set(re.findall(r"^  (\w+): \[", words, re.M)) and "steady" in told


@pytest.mark.parametrize("words, refused", [
    (["--each", "3", "--door", "all"], "without --visitor"),
    (["--each", "3", "--way", "proxy"], "without --visitor"),
    (["--way", "tcp", "--visitor", "x-real-ip"], "without one, visitors would write it themselves"),
    (["--each", "3", "--way", "proxy", "--visitor", "x-real-ip", "--door", "all"], "whoever comes past it"),
    (["--each", "3", "--way", "proxy", "--visitor", "x-real-ip", "--door", "10.0.0.0/8"], "one address"),
    (["--each", "3", "--way", "proxy", "--visitor", "Forwarded", "--door", "10.0.0.1"], "as the visitor wrote it"),
    (["--each", "3", "--way", "proxy", "--visitor", "x-real-ip", "--door", "10.0.0.1"], None),
    (["--door", "all"], None)])
def test_a_visitors_name_is_only_believed_from_a_proxy_that_nobody_can_pass(tmp_path, words, refused):
    done = subprocess.run([sys.executable, str(HERE / "loop.py"), "run", str(tmp_path), "--servers", "1", "2", "--rounds", "1", *words],
                          capture_output=True, text=True, timeout=30, env=dict(os.environ, AYW_NET="1", AYW_STATE=str(tmp_path)))
    if refused:
        assert done.returncode == 2 and refused in done.stderr
    else:  # The folder is there already, and that is as far as it may come here.
        assert "FileExistsError" in done.stderr


class Ear:
    """A connection that heard an answer just now, whenever it is asked."""
    port, ended, wrong, fitted = 40000, None, None, 0

    def __init__(self):
        self.count, self.at = 0, [loop.now()]

    @property
    def last(self):
        self.count += 1
        self.at.append(loop.now())
        return dict(count=self.count, up=time.monotonic(), boot="boot-id-of-it", run="1", look=dict(times=9, still=1, still_bad=0, busy=1, busy_bad=0, ever_bad=False), tally=dict(opened=1))

    def longest(self, *_):
        return 20.0, loop.now()

    def forget(self, before):
        pass


class Pretended(loop.Loop):
    """Two servers that do what they are told at once."""

    def __init__(self, folder, args):
        super().__init__(folder, args)
        self.facts, self.boots, self.where, self.orders = dict(A=dict(worker="w-A"), B=dict(worker="w-B")), {"61": "a", "62": "b"}, "w-A", []
        self.machine, self.asker, self.stream = "m-1", Ear(), Ear()
        self.teller = types.SimpleNamespace(say=self.hears, failed=0)

    def hears(self, _, **what):
        self.orders.append(what["phase"])
        self.stream.fitted += "crashes" in what

    def told(self, n, command):
        self.orders.append(f"{command} {n}")
        self.boots[n] += "'"
        return ["true"]

    def its(self, n):
        return self.where == self.facts["A" if n == "61" else "B"]["worker"]

    def get(self):
        return dict(on=self.where, phase="running")

    def vx(self, *words, **_):
        assert words[:3] == ("machine", "move", "m-1")
        self.orders.append("move to " + words[-1])
        self.where = words[-1]
        return 0, ""

    def status(self, n):
        return dict(lines=[loop.YES, f"this server keeps machines: {int(self.its(n))} now"], code=0, boot=self.boots[n], memory=["Mem:", *"123456"], drives=["7", "8"])

    def monitors(self, n):
        return int(self.its(n))

    def health(self, worker):
        return "alive"

    def boot_of(self, n):
        return self.boots[n]

    def looked(self):
        return self.asker.last["look"]

    def console_since(self, n, begin):
        return ["raise-next: 1 ms machine mch_1 goes on"]

    def crash(self, n):
        self.orders.append(f"crash {n}")
        self.boots[n] += "+"
        return dict(panic_after_ns=str(loop.now()), console_from="0", panic="Kernel panic")


@pytest.mark.parametrize("what", ["run", "try"])
def test_a_trial_is_the_same_round_without_its_crash(tmp_path, monkeypatch, capsys, what):
    one = Pretended(tmp_path, types.SimpleNamespace(what=what, servers=["61", "62"], desk="63", every=0, settle=0, rest=0))
    monkeypatch.setattr(loop, "reach", one.told)
    # Who holds the memory is only written down: what goes wrong with that is written there too, and ends no round.
    answers = iter(["Slab: 5 kB", "Slab: 6 kB", "Slab: 7 kB", RuntimeError("no answer")])
    monkeypatch.setattr(loop, "on", lambda n, command, *_: text if isinstance(text := next(answers), str) else (_ for _ in ()).throw(text))
    one.wire = loop.Wire(("192.0.2.1", 7), None)
    monkeypatch.setattr(loop, "takes", lambda: (1.0, 2.0))
    # The answer after a crash is awaited by the clock, and here it has come.
    monkeypatch.setattr(one, "until", lambda what, true, seconds, old=one.until: True if what == "the machine answers after the crash" else old(what, true, seconds))
    for number in (1, 2):
        one.round(number, None)
    there, home = (["moving", f"move to {to}", "restarting", f"systemctl reboot {n}", "steady"] for to, n in (("w-B", "61"), ("w-A", "62")))
    died = [["crash 61"], ["crash 62"]] if what == "run" else [[], []]
    assert one.orders == [*died[0], "back", *there, *died[1], "back", *home]
    said = {path.name: len(path.read_text().splitlines()) for path in tmp_path.iterdir() if path.stem in ("rounds", "tried")}
    assert said == ({"rounds.txt": 2, "rounds.jsonl": 2} if what == "run" else {"tried.txt": 2, "tried.jsonl": 2})
    held = (tmp_path / "second-linux.txt").read_text()
    assert [line[5:] for line in held.splitlines() if line.startswith("---- ")] == [
        f"round {number}, server {name}, {when}" for number, name in ((1, "A"), (2, "B")) for when in ("the machine is back", "the machine has left")]
    assert "Slab: 7 kB" in held and "not read: no answer" in held
    printed = capsys.readouterr().out
    assert ("panic" in printed) == (what == "run") and ("no crash" in printed) == (what == "try")
    assert one.crashed == (what == "run")


def test_what_the_loop_sends_into_the_machine_arrives_there(tmp_path, monkeypatch):
    # As virtax/cli/src/inside.rs has it: without --input the command gets no standard input, and vx says nothing of it.
    vx = tmp_path / "vx"
    vx.write_text(f"""#!{sys.executable}
import subprocess, sys
end = sys.argv.index("--")
its, words = sys.argv[1:end], sys.argv[end + 1:]
assert its[:3] == ["machine", "exec", "m-1"] and "--no-terminal" in its
sys.exit(subprocess.run(words, stdin=None if "--input" in its else subprocess.DEVNULL).returncode)
""")
    vx.chmod(0o755)
    monkeypatch.setattr(loop, "reach", lambda server, command: ["sh", "-c", f"PATH={tmp_path}:$PATH; {command}"])
    one, sent = loop.Loop.__new__(loop.Loop), loop.packed(HERE / "page")
    one.desk, one.machine = "63", "m-1"
    one.inside(["sh", "-c", f"cat > {tmp_path}/came"], sent)
    assert (tmp_path / "came").read_bytes() == sent and len(sent) > 100_000
    with pytest.raises(RuntimeError, match="exit 3"):
        one.inside(["sh", "-c", "exit 3"], b"")


def test_the_loop_ends_before_the_second_linux_has_no_memory_left(tmp_path, monkeypatch, capsys):
    args = types.SimpleNamespace(what="run", servers=["61", "62"], desk="63", every=0, settle=0, rest=0, rounds=9, minutes=0, door=None)
    one, used = Pretended(tmp_path, args), iter([808, 1390, 1402])
    monkeypatch.setattr(loop, "Loop", lambda *_: one)
    monkeypatch.setattr(one, "run", lambda: one.play(0.0, None))
    monkeypatch.setattr(one, "end", lambda lost: "" if lost is None else pytest.fail(str(lost)))
    monkeypatch.setattr(one, "round", lambda number, due: one.rounds.append(dict(round=number, server="A", second_linux_mib=dict(total=1769, used=100), back_mib=dict(total=1769, used=next(used)))))
    one.teller = types.SimpleNamespace(say=lambda *_, **more: one.orders.append(more["stopped"]["why"]), heard=lambda _: True, over=False)
    assert loop.run(tmp_path / "new", args) == 4
    assert len(one.rounds) == 3 and "1,402 of 1,769 MiB" in one.orders[-1] and "after round 3" in one.orders[-1]
    assert "3 rounds, ended early" in capsys.readouterr().out


def packet(to_machine, sequence, size, port=40000):
    ends = [(socket.inet_aton("192.0.2.9"), port), (socket.inet_aton("192.0.2.1"), 7)]
    (a, a_port), (b, b_port) = ends if to_machine else ends[::-1]
    return (bytes([0x46, 0]) + (24 + 32 + size).to_bytes(2, "big") + bytes(5) + b"\x06" + bytes(2) + a + b + bytes(4) + a_port.to_bytes(2, "big") + b_port.to_bytes(2, "big") +
            sequence.to_bytes(4, "big") + bytes(4) + b"\x80" + bytes(19) + b"x" * size)


def test_the_packets_say_what_a_wait_was_made_of():
    wire = loop.Wire(("192.0.2.1", 7), None)
    for at, one in ((90, packet(True, 5, 70)), (95, packet(False, 1, 300)), (99, packet(True, 75, 0)), (110, packet(True, 75, 70)), (330, packet(True, 75, 70)), (300, packet(True, 75, 70, 40001)),
                    (780, packet(True, 75, 70)), (900, packet(False, 1, 300)), (901, packet(False, 301, 300)), (2000, packet(False, 601, 300)), (400, b"\x45" + bytes(8) + b"\x11" + bytes(70)), (500, b"\x60")):
        wire.saw(at * 10**6, one[:80])
    assert wire.wait(40000, 100 * 10**6, 95 * 10**6, 901 * 10**6) == [
        [-1, "out", 0, False], [10, "out", 70, False], [230, "out", 70, True], [680, "out", 70, True], [800, "in", 300, True], [801, "in", 300, False]]
    assert wire.wait(40002, 0, 0, 10**12) == []


def test_nothing_begins_on_a_server_that_keeps_a_machine_already(tmp_path, monkeypatch):
    one = Pretended(tmp_path, types.SimpleNamespace(what="run", servers=["61", "62"], desk="63", every=0, settle=0, rest=0, rounds=1, minutes=0))
    monkeypatch.setattr(loop, "part", lambda n, what: dict(second="1", keeps="yes", worker="w-A" if n == "61" else "w-B"))
    monkeypatch.setattr(loop, "tree", lambda: "tree")
    monkeypatch.setattr(one, "make", lambda worker: pytest.fail("a machine was made"))
    with pytest.raises(loop.Incomplete, match="server A keeps machines of somebody else"):
        one.run()


def test_the_loop_knows_its_end_of_the_connection_as_the_machines_linux_has_it(guest, tmp_path):
    one = loop.Asker(("127.0.0.1", guest.port), tmp_path / "asker", OWN)
    one.start()
    until(lambda: one.last)
    assert type(one.port) is int and one.port > 1023
    lines = [line.split() for line in Path("/proc/net/tcp").read_text().splitlines()]
    assert [line[2] for line in lines if line[1].endswith(f":{guest.port:04X}") and line[3] == "01"] == [one.in_proc()]
    one.over.set()


def test_our_own_site_alone_may_read_the_state_from_a_browser_and_nothing_else(make):
    site = "https://site.example"
    guest, silent = make(site=site), make()

    def allowed(one, path):
        with socket.create_connection(("127.0.0.1", one.port), 5) as s:
            s.sendall(f"GET {path} HTTP/1.1\r\nOrigin: https://another.example\r\n\r\n".encode())
            head = s.recv(4096).split(b"\r\n\r\n")[0].decode().split("\r\n")
        return [line for line in head if line.lower().startswith("access-control")]
    assert allowed(guest, "/state") == [f"Access-Control-Allow-Origin: {site}"]
    for path in ("/", "/page.js", "/stream", "/nothing", OWN):
        assert allowed(guest, path) == [], path
    assert allowed(silent, "/state") == []


@pytest.mark.parametrize("word", ["--site", "--console"])
@pytest.mark.parametrize("site", ["*", "http://site.example", "https://site.example/", "https://site.example/x", "https://a.example, https://b.example",
                                  "https://site.example\r\nX: y", "https://*.example", "null", "https://Site.example", "https://user@site.example"])
def test_only_one_whole_address_is_taken_for_our_site_and_for_the_consoles(tmp_path, monkeypatch, capsys, site, word):
    monkeypatch.setattr(loop.elsewhere, "virtual", lambda: True)
    monkeypatch.setattr(loop, "run", lambda *_: 0)
    words = ["loop.py", "run", str(tmp_path / "x"), "--servers", "61", "62", "--rounds", "1", word]
    monkeypatch.setattr(sys, "argv", [*words, site])
    with pytest.raises(SystemExit):
        loop.main()
    assert word in capsys.readouterr().err
    monkeypatch.setattr(sys, "argv", [*words, "https://site.example"])
    assert loop.main() == 0


def words_for(tmp_path, *more):
    return ["loop.py", "run", str(tmp_path / "x"), "--servers", "61", "62", "--rounds", "1", *more]


@pytest.mark.parametrize("more, wrong", [
    (["--way", "tcp"], None), (["--way", "tcp", "--door", "all"], None), (["--door", "10.0.0.1"], None), (["--film", "https://film.example/watch?v=a_b-1"], None),
    (["--way", "proxy", "--door", "10.0.0.1", "--visitor", "X-Real-IP", "--each", "3"], None),
    (["--way", "tcp", "--door", "10.0.0.1"], "--door"), (["--way", "tcp", "--door", "10.0.0.1", "--visitor", "X-Real-IP"], "--visitor"),
    (["--each", "3"], "--each"), (["--film", "http://film.example/x"], "--film"), (["--film", "javascript:alert(1)"], "--film"), (["--film", "https://film.example/\"x"], "--film")])
def test_the_page_gets_no_claim_about_a_way_that_has_a_proxy_on_it(tmp_path, monkeypatch, capsys, more, wrong):
    said = []
    monkeypatch.setattr(loop.elsewhere, "virtual", lambda: True)
    monkeypatch.setattr(loop, "run", lambda _, args: said.append(args.way) or 0)
    monkeypatch.setattr(sys, "argv", words_for(tmp_path, *more))
    if wrong:
        with pytest.raises(SystemExit):
            loop.main()
        assert wrong in capsys.readouterr().err
    else:
        assert loop.main() == 0 and said == [more[1] if "--way" in more else "unsaid"]


class Made(Exception):
    pass


def test_a_feed_from_outside_a_machine_is_marked_and_the_machine_has_no_word_for_one(make, tmp_path, monkeypatch):
    def state(one):
        return json.loads(one.says(b"GET /state HTTP/1.1\r\n\r\n").split(b"\r\n\r\n", 1)[1])
    guest = make()
    assert state(guest)["made_up"] is True
    # The words that a machine gets, as the loop writes them.
    kept, one = [], object.__new__(loop.Loop)
    one.args, one.desk, one.made, one.until = types.SimpleNamespace(each=20, visitor="x-real-ip", site="-", console="-"), "63", [], lambda *_: None

    def vx(*words, **_):
        if words[:2] == ("machine", "create"):
            kept.extend(words[words.index("--") + 1:])
            raise Made
        return dict(id="x", ready=True)
    one.vx = vx
    monkeypatch.setattr(loop, "on", lambda *_: "x")
    with pytest.raises(Made):
        one.make("w")
    python, *flags, text, own = kept[:5]
    assert (python, flags, len(kept)) == ("python", ["-I", "-c"], 9)
    # Here it cannot have the machine's port and files, so these are changed in the text and not by words.
    places = 'HOME, STATE, PORT, OWN = "/www", "/state.json", 8080, "/ask"'
    assert text.count(places) == 1
    guest.text = text.replace(places, f'HOME, STATE, PORT, OWN = {str(HERE / "page")!r}, {str(tmp_path / "none")!r}, {(port := free_port())}, "/ask"')
    child = subprocess.Popen([sys.executable, *flags, guest.text, own, *kept[5:]])
    try:
        until(lambda: f":{port:04X} 00000000:0000 0A" in Path("/proc/net/tcp").read_text())
        guest.port = port
        assert state(guest)["made_up"] is False
    finally:
        child.kill()
        child.wait()


def test_the_page_has_its_mark_from_the_machine_and_from_nowhere_else():
    html, script = ((HERE / "page" / name).read_text() for name in ("index.html", "page.js"))
    assert len(re.findall("made.up", html + script, re.I)) == 3 + 2
    assert '<p class="made-up" id="made-up" hidden>MADE-UP FEED</p>' in html
    assert "at('made-up').hidden = !said.made_up\n" in script


def test_the_loops_own_connection_keeps_its_place_in_a_crowd(guest, tmp_path):
    asker, stream = listeners(guest, tmp_path)
    silent = socket.create_connection(("127.0.0.1", guest.port), 5)  # As the loop's, when its packets are held up for a while.
    silent.sendall(f"GET {OWN} HTTP/1.1\r\n\r\n".encode())
    assert silent.recv(65536).startswith(b"HTTP/1.1 200 ")
    time.sleep(1.5)
    crowds = [Never(guest.port, 250) for _ in range(3)]
    time.sleep(2)
    silent.sendall(f"GET {OWN} HTTP/1.1\r\n\r\n".encode())
    assert silent.recv(65536).startswith(b"HTTP/1.1 200 ")
    silent.close()
    for one in (asker, stream):
        assert one.ended is None and one.wrong is None and one.at[-1] > loop.now() - 5e8
    for crowd in crowds:
        crowd.close()


def test_a_step_of_the_clocks_ends_nobody(make, tmp_path):
    """The program stands still for longer than anybody may be still, and its clocks go on: as in a machine whose server crashed."""
    guest = make(other=[SOON])
    asker, stream = listeners(guest, tmp_path)
    with socket.create_connection(("127.0.0.1", guest.port), 5) as idle:
        idle.sendall(b"GET /state HTTP/1.1\r\n\r\n")
        assert idle.recv(65536).startswith(b"HTTP/1.1 200 ")
        before = stream.last
        guest.child.send_signal(signal.SIGSTOP)
        time.sleep(4)
        guest.child.send_signal(signal.SIGCONT)
        time.sleep(0.5)
        assert stream.last - before < 10  # No numbers for the time in which it stood still.
        idle.sendall(b"GET / HTTP/1.1\r\n\r\n")
        assert idle.recv(65536).startswith(b"HTTP/1.1 200 ")
    assert asker.ended is None and stream.ended is None and stream.wrong is None


def test_the_seed_says_who_comes_when_and_no_place_has_two_at_once():
    first = crowd.plan(3, 49, 3.5)
    assert first == crowd.plan(3, 49, 3.5) != crowd.plan(4, 49, 3.5)
    assert len(first) == 49 and all(first)
    for place in first:
        assert all(at + stays <= after for (at, stays), (after, _) in zip(place, place[1:])) and place[-1][0] < 3.5 * 3600


def test_the_crowd_goes_through_a_panic_with_the_real_program(make, tmp_path):
    """crowd.py asks guest.py itself, and what it writes down is what the count reads."""
    guest = make()
    panics(guest, 0)
    until(lambda: known(guest)["loop"])
    here = tmp_path / "crowd"
    run = subprocess.Popen([sys.executable, "-I", str(HERE / "crowd.py"), "run", str(here), "--page", f"127.0.0.1:{guest.port}", "--net", "127.7", "--seed", "1",
                            "--stay", "5", "--come", "0"], stderr=subprocess.PIPE, text=True)
    try:
        until(lambda: (here / "streams.jsonl").exists() and (here / "streams.jsonl").read_text().count('"what": "link"') == 5)
        os.kill(guest.child.pid, signal.SIGSTOP)
        at = time.time()
        time.sleep(1)
        os.kill(guest.child.pid, signal.SIGCONT)
        panics(guest, 1, time.time() - at)
        until(lambda: (here / "streams.jsonl").read_text().count('"what": "link"') == 10)
        time.sleep(0.5)
    finally:
        (here / "over").touch()
        _, said = run.communicate(timeout=10)
    assert run.returncode == 0, said
    assert '"path": "/state", "code": 200' in (here / "newcomers.jsonl").read_text()
    streams = {}
    for one in crowd_count.lines(here / "streams.jsonl"):
        streams.setdefault(one["visitor"], []).append(one)
    judged = [crowd_count.judge(events, [(at, at + 1.2)], events[-1]["at"] - 0.01) for events in streams.values()]
    assert [[word for _, word, _, _ in one] for one in judged] == [["held"]] * 5
    assert all(0.9 < one[0][2] < 2 for one in judged)


def chain(length):
    links = [hashlib.sha256(b"a secret").digest()]
    for _ in range(length):
        links.append(hashlib.sha256(links[-1]).digest())
    return [link.hex() for link in links[::-1]]


@pytest.fixture
def played(tmp_path):
    """The files of two panics, at 1000 and at 1110, with a stream that stays and one that goes in between."""
    links, folder, seen = chain(3), tmp_path / "loop", tmp_path / "crowd"
    folder.mkdir()
    seen.mkdir()

    def event(me, at, what, **more):
        return dict(visitor=me, what=what, at=at, **more)
    stays = [event(1, 900, "asked"), event(1, 900.1, "opened"), event(1, 900.2, "link", number=1, survived=0, link=links[0]),
             event(1, 1001.5, "gap", n=5, since=999.9, s=1.6), event(1, 1003, "link", number=1, survived=1, link=links[1]),
             event(1, 1111.5, "gap", n=9, since=1110, s=1.5), event(1, 1113, "link", number=1, survived=2, link=links[2]), event(1, 1200.2, "ended", why="closed", n=20, last=1200.1)]
    goes = [event(2, 950, "asked"), event(2, 950.1, "opened"), event(2, 950.2, "link", number=2, survived=0, link=links[0]),
            event(2, 1001.5, "gap", n=5, since=999.9, s=1.6), event(2, 1003, "link", number=2, survived=1, link=links[1]), event(2, 1050, "left", n=9, last=1050)]
    files = types.SimpleNamespace(
        steps=[dict(what="the server panicked", at=1000, at_utc=1000.2), dict(what="the machine answers", at_utc=1003.5, after_ms=2000), dict(what="the server panicked", at=1110, at_utc=1110.2),
               dict(what="the machine answers", at_utc=1113.5, after_ms=2000), dict(what="ended as planned", at_utc=1200)],
        stays=stays, goes=goes, consoles=dict(A=crowd_count.PLANTED, B=crowd_count.PLANTED),
        heard=[dict(own=own, what="line", server="A", text=crowd_count.PLANTED, at=at + 0.1) for own in ("a", "b") for at in (1000, 1110)],
        newcomers=[dict(path="/", code=200, s=0.1, at=990)])

    def count():
        def write(path, rows):
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        write(folder / "steps.jsonl", files.steps)
        write(seen / "streams.jsonl", files.stays + files.goes)
        write(seen / "consoles.jsonl", files.heard)
        write(seen / "newcomers.jsonl", files.newcomers)
        for name, text in files.consoles.items():
            (folder / f"console-{name}.txt").write_text(text)
        return crowd_count.main(folder, seen)
    files.count = count
    return files


def test_the_count_says_held_when_all_went_through(played, capsys):
    assert played.count() == 0
    said = capsys.readouterr().out.splitlines()
    assert said[-1] == "HELD: 2 streams, 2 panics, 3 times a stream went through one, 1 went through all, 0 lost"
    assert json.loads(said[0]) == dict(panic=1, at=1000, open=2, held=2, beside=0, lost=0, silence_s=[1.6, 1.6, 1.6], heard_s=[0.1, 0.1])


@pytest.mark.parametrize("what", ["a link of somebody else", "no second link", "a late link", "no silence", "an end in between", "no line any more", "an end while nothing is dead",
                                  "one panic not on the consoles", "one listener heard nothing"])
def test_the_count_sees_each_loss(played, capsys, what):
    stays = played.stays
    word = "LOST"
    if what == "a link of somebody else":
        stays[6]["link"] = "11" * 32
    elif what == "no second link":
        del stays[6]
    elif what == "a late link":
        stays[6]["at"] = 1171
    elif what == "no silence":
        del stays[5]
    elif what == "an end in between":
        stays[5:] = [dict(stays[-1], at=1112, last=1110)]
    elif what == "no line any more":
        stays[-1].update(what="over", last=1150)
    elif what == "an end while nothing is dead":
        played.goes[-1].update(what="ended")
    elif what == "one panic not on the consoles":
        played.consoles["B"], word = "", "FAULT"
    elif what == "one listener heard nothing":
        del played.heard[-1]
        word = "FAULT"
    assert played.count() == 1
    assert capsys.readouterr().out.splitlines()[-1].startswith(f"{word}: ")


@pytest.mark.parametrize("end, why", [
    (dict(what="left", at=1000.8, last=999.9), "in the silence"), (dict(what="left", at=1020, last=1019.9), "without his link"), (dict(what="left", at=1050, last=1040), "with no line in his hand"),
    (dict(what="ended", at=1050, last=1050, why="closed by the other side"), "not by himself"), (dict(what="over", at=1200.1, last=1002), "silent to the end")])
def test_whoever_was_lost_can_not_look_like_one_who_went_by_himself(played, capsys, end, why):
    links = played.goes[2], played.goes[4]
    if why in ("in the silence", "without his link", "silent to the end"):
        links = links[:1]
    played.goes[2:] = [*links, played.goes[3], dict(end, visitor=2, n=9)]
    assert played.count() == 1, why
    assert capsys.readouterr().out.splitlines()[-1].endswith("1 lost")


def test_who_came_or_went_in_the_moment_of_the_panic_is_beside_it_while_his_stream_lives(played, capsys):
    link = chain(0)[0]
    came = [dict(visitor=3, what="asked", at=999.7), dict(visitor=3, what="opened", at=999.8), dict(visitor=3, what="link", at=999.9, number=3, survived=0, link=link),
            dict(visitor=3, what="left", at=1100, n=9, last=1100)]
    went = [dict(visitor=4, what="asked", at=950), dict(visitor=4, what="opened", at=950.1), dict(visitor=4, what="link", at=950.2, number=4, survived=0, link=link),
            dict(visitor=4, what="left", at=1000.04, n=9, last=1000.03)]
    played.stays += came + went
    assert played.count() == 0 and json.loads(capsys.readouterr().out.splitlines()[0])["beside"] == 2
    came[-1].update(what="over", at=1200.1, last=1000.01)
    assert played.count() == 1 and "visitor 3, 1110.000: no link came" in capsys.readouterr().out
    came[-1].update(what="left", at=1100, last=1100)
    came[1]["at"] = 999.4
    assert played.count() == 1 and "visitor 3, 1000.000: no link came for 60 s" in capsys.readouterr().out


@pytest.mark.parametrize("asked, end, word", [(1000.5, dict(what="ended", at=1060.5, why="TimeoutError: "), "in vain"), (1001, dict(what="refused", at=1031, code=502), "in vain"), (1002.5, dict(what="ended", at=1062.5, why="TimeoutError: "), None),
                                              (1020, dict(what="ended", at=1080, why="TimeoutError: "), None),
                                              (999.9, dict(what="ended", at=1060, why="TimeoutError: "), None), (1020, dict(what="refused", at=1020.1, code=503), "no place"),
                                              (1020, dict(what="refused", at=1020.1, code=502), None), (1200.5, dict(what="ended", at=1200.6, why="ConnectionResetError"), "too late")])
def test_who_got_no_answer_is_only_no_loss_when_none_could_come(played, capsys, asked, end, word):
    played.stays += [dict(visitor=3, what="asked", at=asked), dict(end, visitor=3)]
    assert played.count() == (0 if word else 1)
    said = json.loads(capsys.readouterr().out.splitlines()[2])
    assert said["no_stream"] == ({word: 1} if word else {}) and said["lost"] == (0 if word else 1)


def test_when_the_loop_stops_by_a_loss_the_visitors_are_judged_until_then(played, capsys):
    played.steps[-1:] = [dict(what="stopped by a loss", at_utc=1120)]
    assert played.count() == 0
    played.steps[-1:] = []
    assert played.count() == 1 and "2 lost" not in capsys.readouterr().out


def test_a_visitor_goes_only_with_a_line_in_his_hand_and_long_after_a_silence(tmp_path, monkeypatch):
    """The time of each visitor is over in the first silence here. The machine says nothing for a while, then goes on, and then says nothing more."""
    monkeypatch.setattr(crowd, "AFTER", 0.8)
    monkeypatch.setattr(crowd, "LONG", 0.3)

    async def machine(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
        n, silent = 0, writer.get_extra_info("peername")[0] == "127.7.1.2"
        try:
            for n in range(1, 40):
                writer.write(b'data: {"n":%d}\n\n' % n)
                await crowd.asyncio.sleep(0.6 if n == 1 else 0.05 if not silent else 60)
        except OSError:
            pass

    async def both():
        server = await crowd.asyncio.start_server(machine, "127.0.0.1", 0)
        args = types.SimpleNamespace(folder=tmp_path, page="127.0.0.1:%d" % server.sockets[0].getsockname()[1], consoles=None, net="127.7")
        its = crowd.Crowd(args)
        waits = [crowd.asyncio.create_task(its.visit(f"127.7.1.{n}", 0.2)) for n in (1, 2)]
        await crowd.asyncio.sleep(2.5)
        done = [one.done() for one in waits]
        waits[1].cancel()
        await crowd.asyncio.gather(*waits, return_exceptions=True)
        server.close()
        return done
    assert crowd.asyncio.run(both()) == [True, False]
    ends = {one["visitor"]: one for one in crowd_count.lines(tmp_path / "streams.jsonl") if one["what"] in ("left", "over", "ended")}
    assert ends[1]["what"] == "left" and ends[1]["n"] > 10 and ends[1]["at"] - ends[1]["last"] < 0.1
    assert ends[2]["what"] == "over" and ends[2]["n"] == 2


def test_there_is_no_count_without_a_panic(played, capsys):
    played.steps = played.steps[-1:]
    assert played.count() == 2 and "NO COUNT" in capsys.readouterr().out
