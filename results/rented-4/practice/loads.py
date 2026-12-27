# SPDX-License-Identifier: Apache-2.0
"""Two loads in machines beside the judged one while their server crashes, and what became of them. It orders no crash.

  loads.py listen                        in a machine: takes one connection and looks at every block that comes over it
  loads.py talk <address>                in another machine on the same network: one connection, block after block, each with
                                         its number. It ends when there is a file /stop, and says what it saw in /talk.json
  loads.py write                         in a machine: one connection from outside. A number comes, is written to the disk,
                                         and only after that it is confirmed. Beside it 100 MiB a second go to the same disk
  loads.py ask <folder> <address:port>   on the calling computer: one number after the other over that one connection, the
                                         next one when the one before is confirmed. It ends when <folder> has a file `stop`:
                                         then the machine reads all of them again, from its disk and past its memory
  loads.py word net <talk.json> <listen.json> <utc>
  loads.py word disk <ask.json> <utc>    what became of it when the server crashed at this time (whole seconds, as the
                                         second Linux writes them). Ends with 0: RIGHT, 1: WRONG, 2: INCOMPLETE
  loads.py test                          the words against answers that are wrong on purpose, and both loads for a moment here

No connection is ever opened a second time: when it breaks, that is the answer.
"""
import hashlib
import json
import mmap
import os
import socket
import struct
import sys
import tempfile
import threading
import time

AT = os.environ.get("LOADS_AT", "")  # another place than / for the test
PAIR, LEDGER = 9000, 8080
BLOCK, FLYING = 65536, 64  # bytes of a block, and so many blocks may wait for their answer
ALL = (1 << 64) - 1
ROW = struct.Struct("<QQ32s16x")  # number, time, and what both have to give
REPLY = struct.Struct("<8Q")  # question, newest number on the disk, rows read again, wrong rows, MiB written beside it, read past the memory, who this is, 0
RATE, RING = 100, 256  # MiB a second, and MiB of the file that is written again and again
SILENT = 120  # seconds without an answer after which nobody waits any more


def whole(sock, size):
    got = bytearray()
    while len(got) < size:
        piece = sock.recv(size - len(got))
        if not piece:
            raise EOFError("closed by the other side")
        got += piece
    return bytes(got)


def keep(path, said):
    with open(path + ".new", "w") as f:
        json.dump(said, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".new", path)


def body(number):
    return struct.pack("<Q", number) + hashlib.sha256(struct.pack("<Q", number)).digest() * 2047 + bytes(24)


class Gap:
    """The longest time between two answers, by the clock of the day, and how many answers there were before it."""
    def __init__(self):
        self.last, self.count, self.said = time.time(), 0, dict(start=0, end=0, before=0)

    def answer(self):
        now = time.time()
        if now - self.last > self.said["end"] - self.said["start"]:
            self.said = dict(start=self.last, end=now, before=self.count)
        self.last, self.count = now, self.count + 1


def listen():
    server = socket.create_server(("", PAIR), backlog=1)
    print("listening", flush=True)
    sock, _ = server.accept()
    server.close()  # one connection and no second
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    blocks = wrong = 0
    end = "whole"
    try:
        while True:
            first = sock.recv(1)
            if not first:
                break
            got = first + whole(sock, BLOCK - 1)
            blocks += 1
            wrong += got != body(blocks)
            sock.sendall(got[:8])
    except (OSError, EOFError) as error:
        end = repr(error)
    sock.close()  # the other side waits for this before it writes down what it saw
    keep(AT + "/listen.json", dict(blocks=blocks, wrong=wrong, end=end))


def talk(address):
    for _ in range(100):
        try:
            sock = socket.create_connection((address, PAIR), timeout=2)
            break
        except OSError:
            time.sleep(0.1)
    else:
        sys.exit("nobody listens")
    sock.settimeout(None)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    room, gap, state = threading.Semaphore(FLYING), Gap(), dict(sent=0, end="")

    def send():
        try:
            while not os.path.exists(AT + "/stop") and not state["end"]:
                if room.acquire(timeout=1):
                    state["sent"] += 1
                    sock.sendall(body(state["sent"]))
            sock.shutdown(socket.SHUT_WR)
        except OSError as error:
            state["end"] = state["end"] or repr(error)

    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    print("talking", flush=True)
    wrong, told = 0, 0
    try:
        while True:
            first = sock.recv(1)
            if not first:
                break
            number, = struct.unpack("<Q", first + whole(sock, 7))
            gap.answer()
            wrong += number != gap.count
            room.release()
            if time.time() - told > 1:
                told = time.time()
                print(json.dumps(dict(at=told, answered=gap.count)), flush=True)
    except (OSError, EOFError) as error:
        state["end"] = state["end"] or repr(error)
    sender.join(5)
    keep(AT + "/talk.json", dict(sent=state["sent"], answered=gap.count, wrong=wrong, gap=gap.said, end=state["end"] or "whole"))


def beside(count):
    """Blocks of 1 MiB, brought to the disk eight at a time, over and over in one file."""
    piece, began, number = os.urandom(1 << 20), time.monotonic(), 0
    file = os.open(AT + "/load", os.O_RDWR | os.O_CREAT)
    while not count["over"]:
        os.pwrite(file, struct.pack("<Q", number) + piece[8:], (number % RING) << 20)
        number += 1
        if number % 8 == 0:
            os.fdatasync(file)
            count["mib"] = number
            late = time.monotonic() - began - number / RATE
            if late < 0:
                time.sleep(-late)
            elif late > 1:  # it does not make up for a time in which nothing could be written
                began += late


def again(path):
    """All rows from the disk itself: past the memory of this machine, or it would only say what it remembers."""
    file, room, text = os.open(path, os.O_RDONLY | os.O_DIRECT), mmap.mmap(-1, 1 << 20), bytearray()
    while got := os.preadv(file, [room], len(text)):
        text += room[:got]
        if got % 4096:
            break
    rows = wrong = 0
    for at in range(0, len(text), ROW.size):
        rows += 1
        try:
            number, when, sum_ = ROW.unpack_from(text, at)
            wrong += number != rows or sum_ != hashlib.sha256(struct.pack("<QQ", number, when)).digest()
        except struct.error:
            wrong += 1
    return rows, wrong


def write():
    me, written, count = int.from_bytes(os.urandom(7), "little"), 0, dict(mib=0, over=False)
    file = os.open(AT + "/ledger", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | os.O_DSYNC)
    beside_it = threading.Thread(target=beside, args=(count,), daemon=True)
    beside_it.start()
    server = socket.create_server(("", LEDGER), backlog=1)
    print("listening", flush=True)
    sock, _ = server.accept()
    server.close()
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    try:
        while True:
            question, = struct.unpack("<Q", whole(sock, 8))
            rows = wrong = direct = 0
            if question == ALL:
                count["over"] = True
                beside_it.join()
                os.sync()
                try:
                    rows, wrong = again(AT + "/ledger")
                    direct = 1
                except OSError as error:
                    print(repr(error), flush=True)
            else:
                when = time.time_ns()
                row = ROW.pack(question, when, hashlib.sha256(struct.pack("<QQ", question, when)).digest())
                if os.write(file, row) != ROW.size:
                    raise OSError("a part of a row")
                written = question
            sock.sendall(REPLY.pack(question, written, rows, wrong, count["mib"], direct, me, 0))
    except (OSError, EOFError) as error:
        print(repr(error), flush=True)


def ask(folder, at, rest=0.005):
    host, port = at.rsplit(":", 1)
    sock = socket.create_connection((host, int(port)), timeout=5)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.settimeout(SILENT)
    gap, said, who = Gap(), dict(confirmed=0, end="whole"), set()
    with open(folder + "/rows.jsonl", "w", buffering=1) as rows:
        told = 0
        try:
            while True:
                last = os.path.exists(folder + "/stop")
                question = ALL if last else gap.count + 1
                sock.sendall(struct.pack("<Q", question))
                answer = REPLY.unpack(whole(sock, REPLY.size))
                who.add(answer[6])
                if answer[0] != question:
                    raise ValueError("another answer")
                if last:
                    said |= dict(zip(("written", "rows", "wrong", "mib", "direct"), answer[1:6]))
                    break
                gap.answer()
                said["confirmed"] = gap.count
                if time.time() - told > 1:
                    told = time.time()
                    rows.write(json.dumps(dict(at=told, confirmed=gap.count, mib=answer[4])) + "\n")
                time.sleep(rest)
        except (OSError, EOFError, ValueError) as error:
            said["end"] = repr(error)
    keep(folder + "/ask.json", said | dict(gap=gap.said, processes=len(who)))


def silence(gap, count, crashed, least):
    """The longest silence has to be the crash, and a good many answers have to come after it."""
    if not gap["start"] - 2 <= crashed <= gap["end"] + 1:
        raise ValueError(f"the longest silence was from {gap['start']:.1f} to {gap['end']:.1f}, and not at {crashed}")
    if count - gap["before"] < least:
        raise ValueError(f"{count - gap['before']} answers after the crash, and {least} are the least")
    return f"{gap['before']} before the crash and {count - gap['before']} after it, longest silence {gap['end'] - gap['start']:.2f} s"


def word_net(talked, heard, crashed):
    if talked["end"] != "whole" or heard["end"] != "whole":
        return 1, f"WRONG the connection between the two machines ended: {talked['end']} and {heard['end']}"
    if talked["wrong"] or heard["wrong"] or not talked["sent"] == talked["answered"] == heard["blocks"]:
        return 1, f"WRONG {talked['sent']} blocks sent, {heard['blocks']} came, {heard['wrong']} of them wrong, {talked['answered']} answered, {talked['wrong']} answers wrong"
    return 0, f"RIGHT one connection between two machines went on: {heard['blocks']} blocks of 64 KiB, none missing and none wrong, {silence(talked['gap'], talked['answered'], crashed, 1000)}"


def word_disk(said, crashed):
    if said["end"] != "whole":
        return 1, f"WRONG the connection to the machine with the disk ended after {said['confirmed']} confirmed lines: {said['end']}"
    if said["processes"] != 1:
        return 1, f"WRONG {said['processes']} programs answered over the one connection"
    if said["direct"] != 1:
        raise ValueError("the lines were not read again from the disk itself")
    if said["wrong"] or not said["confirmed"] == said["written"] == said["rows"]:
        return 1, f"WRONG {said['confirmed']} lines were confirmed, {said['rows']} are on the disk, {said['wrong']} of them wrong"
    return 0, f"RIGHT {said['confirmed']} confirmed lines, all on the disk and none wrong, {silence(said['gap'], said['confirmed'], crashed, 100)}, beside {said['mib']} MiB written"


def word(kind, *files, crashed):
    try:
        said = []
        for file in files:
            with open(file) as f:
                said.append(json.load(f))
        code, text = dict(net=word_net, disk=word_disk)[kind](*said, int(crashed))
    except (OSError, ValueError, KeyError, TypeError) as error:
        code, text = 2, f"INCOMPLETE {error}"
    print(text)
    return code


def test():
    global AT, RATE, RING
    right = 0
    gap = dict(start=99.5, end=101.6, before=5000)
    talked, heard = dict(sent=9000, answered=9000, wrong=0, gap=gap, end="whole"), dict(blocks=9000, wrong=0, end="whole")
    said = dict(confirmed=9000, end="whole", written=9000, rows=9000, wrong=0, mib=800, direct=1, gap=gap, processes=1)
    cases = [("net", 0, {}, {}), ("net", 1, dict(end="ConnectionResetError"), {}), ("net", 1, {}, dict(end="EOFError")), ("net", 1, {}, dict(wrong=1)),
             ("net", 1, dict(wrong=1), {}), ("net", 1, {}, dict(blocks=8999)), ("net", 1, dict(answered=8999), {}), ("net", 2, dict(gap=gap | dict(start=96, end=98.8)), {}),
             ("net", 2, dict(gap=gap | dict(start=103)), {}), ("net", 2, dict(gap=gap | dict(before=8500)), {}), ("net", 2, dict(gap=None), {}),
             ("disk", 0, {}), ("disk", 1, dict(end="TimeoutError")), ("disk", 1, dict(processes=2)), ("disk", 2, dict(direct=0)), ("disk", 1, dict(rows=8999)),
             ("disk", 1, dict(wrong=1)), ("disk", 1, dict(rows=9001, written=9001)), ("disk", 2, dict(gap=gap | dict(before=8950))), ("disk", 2, dict(gap=gap | dict(end=98)))]
    with tempfile.TemporaryDirectory() as folder:
        for kind, expected, *changes in cases:
            files = []
            for number, (own, change) in enumerate(zip((talked, heard) if kind == "net" else (said,), changes)):
                files.append(f"{folder}/{number}.json")
                keep(files[-1], own | change)
            assert word(kind, *files, crashed=100) == expected, (kind, changes)
            right += 1
        assert word("net", folder + "/none.json", files[0], crashed=100) == 2
        # Both loads here, for a moment, with a wrong row and a missing one planted on the disk after it
        AT, RATE, RING = folder, 8, 8
        threads = [threading.Thread(target=run, args=args, daemon=True) for run, *args in ((listen,), (talk, "127.0.0.1"), (write,))]
        for thread in threads:
            thread.start()
        time.sleep(1)
        os.mkdir(folder + "/asked")
        threads.append(threading.Thread(target=ask, args=(folder + "/asked", f"127.0.0.1:{LEDGER}"), daemon=True))
        threads[-1].start()
        for _ in range(60):  # this computer's disk may be slow, and the word wants a hundred lines
            time.sleep(1)
            with open(folder + "/asked/rows.jsonl") as f:
                if json.loads(f.read().splitlines()[-1])["confirmed"] > 110:
                    break
        for stop in ("/stop", "/asked/stop"):
            open(folder + stop, "w").close()
        for thread in threads:
            thread.join(20)
            assert not thread.is_alive()
        seen = [json.load(open(folder + name)) for name in ("/talk.json", "/listen.json", "/asked/ask.json")]
        for number, own in enumerate(seen):
            if "gap" in own:  # nothing crashed here, so the silence is planted
                own["gap"] = dict(start=99.5, end=101.6, before=0)
            keep(f"{folder}/{number}.json", own)
        assert word("net", folder + "/0.json", folder + "/1.json", crashed=100) == 0, seen
        assert word("disk", folder + "/2.json", crashed=100) == 0, seen
        rows = seen[2]["rows"]
        assert again(folder + "/ledger") == (rows, 0)
        with open(folder + "/ledger", "r+b") as f:
            f.seek(ROW.size * 7 + 20)
            f.write(b"x")
        assert again(folder + "/ledger") == (rows, 1)
        with open(folder + "/ledger", "r+b") as f:
            text = f.read()
            f.seek(0)
            f.write(text[:ROW.size * 7] + text[ROW.size * 8:])
            f.truncate()
        assert again(folder + "/ledger") == (rows - 1, rows - 8)
        right += 6
    print(f"{right} right")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["listen"]:
            listen()
            threading.Event().wait()  # a machine ends with its program, and its file is still to be fetched
        case ["talk", address]:
            talk(address)
            threading.Event().wait()
        case ["write"]:
            write()
        case ["ask", folder, at]:
            ask(folder, at)
        case ["word", "net", talked, heard, crashed]:
            sys.exit(word("net", talked, heard, crashed=crashed))
        case ["word", "disk", said, crashed]:
            sys.exit(word("disk", said, crashed=crashed))
        case ["test"]:
            test()
        case _:
            sys.exit(__doc__)
