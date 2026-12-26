# SPDX-License-Identifier: Apache-2.0
# Runs in the machine and serves the page of this folder. It takes GET and nothing else. Which of its few answers is wanted
# is all that it reads of a request, and behind a proxy the address that the proxy says. That is kept as long as the visitor's
# stream is open, and longer for one whose browser reported a loss. Nothing else that a visitor sends is kept, and nothing of it
# is shown or handed on.
#
#   /            the page, and its files beside it
#   /stream      one answer that does not end: a numbered line ten times a second, and what is known when that changes. Its first
#                line has the visitor's own number and the end of a chain of hashes. The chain begins at a secret that is drawn here
#                for this visitor. After each panic the visitor gets the link before: whoever has the end can check that it leads
#                there, and nobody could have made it who does not have what this memory held before the panic
#   /state       what is known, once, as JSON
#   /lost/NUMBER/END/SECONDS
#                a browser says that it lost the stream with this number, and how long ago it last heard something. Only that
#                visitor knows the end of the chain. It counts once, and it changes nothing but the count of losses
#   OWN          a small one for the loop outside: how often it was asked, which start of the machine answers, its memory.
#                Nobody else knows its path, and whoever asks for it keeps its place when all are taken
#
# The loop outside writes what it does into STATE, by `vx machine exec`. The visitors have no way to that file.
# Beside that it holds memory that never changes and memory that changes all the time, and looks at all of it every few seconds.
import asyncio
from collections import deque, OrderedDict
import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import struct
import sys
import termios
import threading
import time

HOME, STATE, PORT, OWN = "/www", "/state.json", 8080, "/ask"
# At most so many streams are open, and so many other connections, and so many of both from one address. That last one is 0, so
# no bound, unless the loop outside knows that visitors can be told apart. Behind a proxy all come from its address. NAMED is
# the line of a request in which the proxy writes the visitor's own, in place of whatever the visitor wrote there. Then the
# bound is one for the streams of each visitor.
STREAMS, SHORT, EACH, NAMED = 200, 200, 0, ""
# The address of our own site, whose page may read /state from a visitor's browser. Without one no other page may.
SITE = ""
# The address of console.py, which tells the page what the servers' consoles say while this machine cannot. A second stream, and
# the only other place that the page may ask.
CONSOLE = ""
# Outside of a machine nobody knows who writes STATE. The page then has a mark on it that says so.
MADE_UP = False
# In seconds, and in bytes how much a request may have and how much may wait for a visitor who does not read.
TICK, HEAD, LATE = 0.1, 8192, 1 << 18
# In ticks: how long a visitor may neither ask nor take what was written, how long a closed connection may take to go, and
# after how long one that is still can lose its place to a newcomer.
WAIT, LEAVE, YIELD = 600, 50, 10
MIB, PAGE, LOOK = 1 << 20, 4096, 5
STILL, BUSY = 64, 16 * MIB // PAGE
# So many panics a visitor's chain is good for, and each so many links one is kept: the others are counted again from there.
LINKS, KEEP = 6000, 100
# So many streams that ended are remembered, and so many losses one visitor may report. A loss is one of a panic when the browser
# last heard something in the seconds from before it to after it.
KNOWN, LOSSES, NEAR = 5000, 20, (-5, 60)
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/page.css": ("page.css", "text/css; charset=utf-8"),
         "/page.js": ("page.js", "text/javascript; charset=utf-8"), "/hears.js": ("hears.js", "text/javascript; charset=utf-8"),
         "/beside.js": ("beside.js", "text/javascript; charset=utf-8"),
         "/anybody.woff2": ("anybody.woff2", "font/woff2"), "/instrument.woff2": ("instrument.woff2", "font/woff2"),
         "/martian.woff2": ("martian.woff2", "font/woff2")}
SAFE = ("Content-Security-Policy: default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self'; font-src 'self'; "
        "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'\r\n"
        "X-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\n")
NAMES = {200: "OK", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed", 503: "Service Unavailable"}

boot, run = open("/proc/sys/kernel/random/boot_id").read().strip(), secrets.token_hex(8)
asked, places, read = 0, {}, {}
looked = dict(times=0, still=STILL, still_bad=0, busy=BUSY, busy_bad=0, ever_bad=0, up=0.0)
told = dict(text=None, at=0.0, mark=None, number=0, crashes=None)
# Of all streams since this program began: `opened`, those that went through a panic at least once (`carried`), and the losses that
# browsers reported, with those beyond LOSSES in `unheard`. `last` is about the last panic: how many streams were open then, how
# many went on, which means that the other side has confirmed what was sent since, and how many ended before that. A tab that is
# closed looks the same from here as a connection that broke.
tally = dict(opened=0, carried=0, lost=0, near=0, unheard=0, last=None)
# `apart` has the moments of the losses that belong to no panic so far. A panic can be told after its losses.
ended, reports, panics, apart = OrderedDict(), OrderedDict(), deque(maxlen=1000), deque(maxlen=1000)


def up():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def memory():
    """Both kinds of memory, for as long as this runs. What each page has to hold is noted apart from it."""
    global looked
    still = [os.urandom(MIB) for _ in range(STILL)]
    sums = [hashlib.sha256(piece).digest() for piece in still]
    busy, numbers, turn = bytearray(BUSY * PAGE), [0] * BUSY, 0
    at_next = 0.0
    while True:
        for _ in range(64):
            turn += 1
            at = turn * 7 % BUSY
            numbers[at] = turn
            busy[at * PAGE:at * PAGE + 8] = busy[at * PAGE + PAGE - 8:at * PAGE + PAGE] = turn.to_bytes(8, "little")
        time.sleep(0.01)
        if up() < at_next:
            continue
        begun = up()
        bad = sum(hashlib.sha256(piece).digest() != had for piece, had in zip(still, sums))
        wrong = sum(busy[at * PAGE:at * PAGE + 8] != (want := numbers[at].to_bytes(8, "little")) or
                    busy[at * PAGE + PAGE - 8:at * PAGE + PAGE] != want for at in range(BUSY))
        # `up` is when the look began: one that began after a crash saw what the crash left.
        looked = dict(looked, times=looked["times"] + 1, still_bad=bad, busy_bad=wrong,
                      ever_bad=looked["ever_bad"] + bad + wrong, up=begun)
        at_next = begun + LOOK


def hear():
    """What the loop outside wrote last. A half or a wrong one is left out, and the one before stays."""
    try:
        said = os.stat(STATE)
        mark = (said.st_mtime_ns, said.st_ino)
        if mark == told["mark"] or said.st_size > 16384:
            return
        with open(STATE) as file:
            loop = json.load(file)
        text = json.dumps(loop, separators=(",", ":"))
        crashes, ago = int(loop.get("crashes") or 0), float(loop.get("ago") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return
    if told["crashes"] is not None and crashes > told["crashes"]:
        panicked(up() - ago)
    told.update(text=text, at=up(), mark=mark, number=told["number"] + 1, crashes=crashes)


def panicked(at):
    """The Linux under this machine panicked at this moment, says the loop. Every stream that was open then has to go on."""
    panics.append(at)
    last = tally["last"] = dict(open=0, on=0, ended=0)
    for one in places.values():
        if one["kind"] == "stream" and one["opened"] <= at:
            last["open"] += 1
            one.update(survived=one["survived"] + 1, last=last, news=True, until=sum(confirmed(one["writer"])))
    for one in ended.values():
        if one["opened"] <= at < one["ended"]:
            last["open"] += 1
            last["ended"] += 1
    for heard in [heard for heard in apart if around(heard, at)]:
        apart.remove(heard)
        tally["near"] += 1


def around(heard, at):
    return NEAR[0] <= heard - at <= NEAR[1]


def confirmed(writer):
    """How many bytes the other side has confirmed so far, as the kernel counts them, and how many are written and are not yet."""
    s = writer.get_extra_info("socket")
    try:
        (so_far,) = struct.unpack_from("Q", s.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 128), 120)
        (waits,) = struct.unpack("i", fcntl.ioctl(s.fileno(), termios.TIOCOUTQ, bytes(4)))
    except (OSError, ValueError):  # It is gone already.
        return -1, 1
    return so_far, waits + writer.transport.get_write_buffer_size()


def lost(number, end, seconds, address):
    """A browser reports the loss of its stream. The code of the answer to it."""
    one = ended.get(number) or next((one for one in places.values() if one["number"] == number), None)
    if one is None or not hmac.compare_digest(one["end"].hex(), end):
        return 404
    if one["reported"]:
        return 200
    if NAMED and reports.get(address, 0) >= LOSSES:
        tally["unheard"] += 1
        return 503
    one["reported"] = True
    reports[address] = reports.pop(address, 0) + 1
    if len(reports) > KNOWN:
        reports.popitem(last=False)
    tally["lost"] += 1
    heard = up() - seconds
    if any(around(heard, at) for at in panics):
        tally["near"] += 1
    else:
        apart.append(heard)
    if number not in ended:  # The path broke, and this side had not heard of it.
        cut(one["writer"])
    return 200


def state():
    """All that the page shows. `age` is how long ago the loop said it, by the clock of this machine."""
    return (f'{{"boot":"{boot}","run":"{run}","up":{up():.1f},"open":{streams()},"tally":{json.dumps(tally)},"look":{json.dumps(looked)},"console":{json.dumps(CONSOLE)},"made_up":{json.dumps(MADE_UP)},'
            f'"age":{up() - told["at"]:.1f},"loop":{told["text"] or "null"}}}')


def streams():
    return sum(one["kind"] == "stream" for one in places.values())


def answer(writer, code, body=b"", kind="text/plain; charset=utf-8", more=""):
    writer.write(f"HTTP/1.1 {code} {NAMES[code]}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\n"
                 f"Cache-Control: no-store\r\n{SAFE}{more}\r\n".encode() + body)


def cut(writer):
    """Ends a connection at once. Without the reset the kernel would keep it, and go on offering what nobody takes."""
    try:
        writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    except OSError:  # It is gone already.
        pass
    writer.transport.abort()


def visitor(head):
    """Who asks, by the word of the proxy. An IPv6 visitor has a whole network of 64 bits. Without one clear word it is "", and
    all of those are one visitor."""
    said = [value for name, _, value in (line.partition(b":") for line in head.split(b"\r\n")[1:]) if name.strip().lower() == NAMED.encode()]
    try:
        (one,) = said
        address = ipaddress.ip_address(one.strip().decode("ascii"))
    except ValueError:
        return ""
    address = getattr(address, "ipv4_mapped", None) or address
    return str(address if address.version == 4 else ipaddress.ip_network((address, 64), strict=False))


async def place(writer):
    """A place for this connection, or none. When all are taken, whoever has been still for longest loses its own."""
    address = (writer.get_extra_info("peername") or ("",))[0]
    while True:
        if EACH and not NAMED and sum(one["address"] == address for one in places.values()) >= EACH:
            return None
        short = [one for one in places.values() if one["kind"] == "short"]
        if len(short) < SHORT:
            places[writer] = dict(kind="short", address=address, writer=writer, still=0, leaves=False, gone=asyncio.Event(), n=0, known=None, number=None)
            return places[writer]
        stillest = max((one for one in short if not one["leaves"]), key=lambda one: one["still"], default=None)
        if stillest is None or stillest["still"] < YIELD:
            return None
        stillest["leaves"] = True
        cut(stillest["writer"])
        await stillest["gone"].wait()


async def leave(writer, one):
    """Closes the connection. Its place is free when the connection is gone and not before. tick() sees to it that it goes."""
    one.update(leaves=True, still=0)
    writer.close()
    try:
        await writer.wait_closed()
    except OSError:
        pass
    del places[writer]
    if one["kind"] == "stream":
        if one["last"]:
            one["last"]["ended"] += 1
        ended[one["number"]] = dict(opened=one["opened"], ended=up(), end=one["end"], reported=one["reported"])
        if len(ended) > KNOWN:
            ended.popitem(last=False)
    one["gone"].set()


async def tick():
    """Every stream gets its next number, and whoever has been still for too long goes.

    How long that is, is counted here and not read from a clock. When the server under this machine has crashed, all of the
    machine's clocks make one step forward by the time that it stood still. A clock would call everybody late at that moment.
    This counts one tick for it, and makes up no numbers for the time."""
    due = time.monotonic()
    while True:
        due = max(due + TICK, time.monotonic())
        await asyncio.sleep(due - time.monotonic())
        hear()
        for writer, one in places.items():
            # The stream has gone through the panic when what waited since is confirmed.
            if one["kind"] == "stream" and one["last"] and not one["leaves"] and confirmed(writer)[0] >= one["until"]:
                one["last"]["on"] += 1
                tally["carried"] += one["survived"] == 1
                one["last"] = None
        known = (told["number"], looked["times"] // 6, tally["lost"], *(tally["last"] or {}).values())
        whole = None
        for writer, one in list(places.items()):
            one["still"] += 1
            if one["kind"] == "stream" and not one["leaves"]:
                one["n"] += 1
                line = f'{{"n":{one["n"]}'
                if one["news"]:
                    line += f',"mine":{json.dumps(mine(one))}'
                    one["news"] = False
                if one["known"] != known:
                    one["known"], whole = known, whole or state()
                    line += f',"state":{whole}'
                writer.write(f"data: {line}}}\n\n".encode())
                if writer.transport.get_write_buffer_size() == 0:
                    one["still"] = 0
            if one["still"] > (LEAVE if one["leaves"] else WAIT) or writer.transport.get_write_buffer_size() > LATE:
                cut(writer)


def mine(one):
    """What only this visitor gets: its number, the link of its chain that is due, and how many panics its stream went through."""
    went = one["survived"]
    link = None
    if went <= LINKS:
        kept, more = divmod(LINKS - went, KEEP)
        link = hashed(one["links"][kept], more).hex()
    return dict(number=one["number"], survived=went, link=link)


def hashed(link, times):
    for _ in range(times):
        link = hashlib.sha256(link).digest()
    return link


def chain():
    """Each KEEP-th link of a new chain, from its secret to its end."""
    links = [secrets.token_bytes(32)]
    for _ in range(LINKS // KEEP):
        links.append(hashed(links[-1], KEEP))
    return links


async def stream(reader, writer, one, head):
    if NAMED:
        one["address"] = visitor(head)
        if EACH and sum(other["kind"] == "stream" and other["address"] == one["address"] for other in places.values()) >= EACH:
            return answer(writer, 503, b"one address gets no more", more="Connection: close\r\n")
    if streams() >= STREAMS:
        return answer(writer, 503, b"every place is taken", more="Connection: close\r\n")
    # What waits for a visitor who does not read is small, in the kernel too.
    writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16384)
    writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nCache-Control: no-store\r\n"
                 f"X-Accel-Buffering: no\r\n{SAFE}Connection: close\r\n\r\n".encode())
    tally["opened"] += 1
    links = chain()
    one.update(kind="stream", still=0, number=tally["opened"], links=links, end=links[-1], opened=up(), survived=0, last=None, news=True, reported=False)
    # What a visitor still sends is thrown away. This ends when the visitor goes, or when tick() ends it.
    while await reader.read(1024):
        pass


async def talk(reader, writer):
    global asked
    writer.transport.set_write_buffer_limits(0)  # So drain() waits until all of an answer is on its way.
    one = await place(writer)
    if one is None:
        return cut(writer)
    try:
        while True:
            head = await reader.readuntil(b"\r\n\r\n")
            one["still"] = 0
            words = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
            if len(words) != 3 or not words[2].startswith("HTTP/1."):
                return answer(writer, 400, more="Connection: close\r\n")
            if words[0] != "GET":
                return answer(writer, 405, more="Allow: GET\r\nConnection: close\r\n")
            path = words[1].split("?", 1)[0]
            if path == "/stream":
                return await stream(reader, writer, one, head)
            if path == OWN:
                one["kind"] = "own"
                asked += 1
                answer(writer, 200, json.dumps(dict(count=asked, boot=boot, run=run, up=round(up(), 3), open=len(places), streams=streams(), tally=tally,
                                                    look=looked)).encode(), "application/json")
            elif path == "/state":
                answer(writer, 200, state().encode(), "application/json", more=f"Access-Control-Allow-Origin: {SITE}\r\n" if SITE else "")
            elif path.startswith("/lost/"):
                _, _, number, end, seconds, *more = [*path.split("/"), "", ""]
                known = number.isdecimal() and seconds.isdecimal() and max(len(number), len(seconds)) < 10 and end.isascii() and more == ["", ""]
                code = lost(int(number), end, int(seconds), visitor(head) if NAMED else one["address"]) if known else 404
                answer(writer, code, json.dumps(dict(counted=code == 200, lost=tally["lost"], near=tally["near"])).encode(), "application/json")
            elif path in FILES:
                name, kind = FILES[path]
                try:
                    if name not in read:  # Read once: no visitor makes this machine read its disk again and again.
                        with open(f"{HOME}/{name}", "rb") as file:
                            read[name] = file.read()
                    answer(writer, 200, read[name], kind)
                except OSError:
                    answer(writer, 404, b"not there yet")
            else:
                answer(writer, 404, b"there is nothing here")
            await writer.drain()
            one["still"] = 0
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError):
        pass
    finally:
        await leave(writer, one)


async def main():
    door = await asyncio.start_server(talk, "0.0.0.0", PORT, limit=HEAD, backlog=256)
    async with door:
        await tick()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        OWN, EACH, NAMED = sys.argv[1], int(sys.argv[2]), sys.argv[3].lower().strip("-")
        SITE, CONSOLE = sys.argv[4].strip("-"), sys.argv[5].strip("-")
        SAFE = SAFE.replace("connect-src 'self'", f"connect-src 'self' {CONSOLE}".rstrip())
    if len(sys.argv) > 6:  # Only for a try outside of a machine.
        HOME, STATE, PORT, MADE_UP = sys.argv[6], sys.argv[7], int(sys.argv[8]), True
    if os.getuid() == 0:
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
    threading.Thread(target=memory, daemon=True).start()
    asyncio.run(main())
