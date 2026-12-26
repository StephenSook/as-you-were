#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Tells the live page what the servers' consoles say, at the moment they say it, from the computer around the servers.

    console.py <port> <who> <each> <visitor> A=<console file> B=<console file>

While the Linux under the page's machine is dead that machine says nothing, and the page could only be silent. This program does
not run in the servers and does not know what the loop plans. A line comes from it when a server has written it, with the time at
which it was read here, and otherwise twice a second a word that has no line in it: so the page can say when this stream is late
or gone. Only the lines of SHOWN leave this computer. Nobody can ask it for anything else, and it writes to nothing.

<who>      who may come: `all`, or the address of a proxy alone. For anybody else the connection ends at once
<each>     so many connections for one address, 0 for no bound
<visitor>  the line of a request in which a proxy writes the visitor's address, and then <each> is for that one. `-` for no such
           line. Only for a <who> that is that proxy alone: whoever comes past it would write there what he likes"""
import asyncio
from collections import deque
import json
import os
from pathlib import Path
import re
import socket
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guest  # noqa: E402

# What the page shows of a server's console: these lines as they are, and no others.
SHOWN = (r"sysrq: Trigger a crash", r"Kernel panic - not syncing: .*", r"raise-first: all \d+ processors of the dead Linux stopped.*",
         r"raise-next: +\d+ ms machine mch_[0-9a-f]+ goes on", r"raise-first: it went on in a second Linux with .*")
STAMP = r"(?:\[ *\d+\.\d+\] )?"
# An address of a server has no place on a public page. None of these lines has one, and one that does is left out.
ADDRESS = re.compile(r"\d+\.\d+\.\d+\.\d+|(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
# In seconds: how often the files are read, how often a word goes out, how old a line may be for a newcomer, how long a request
# may take, and how long a visitor may confirm nothing.
LOOK, BEAT, RECENT, HEAD, GONE = 0.02, 0.5, 30, 10, 60
# So many streams, so many connections that have not asked yet, and so many bytes that wait for one.
STREAMS, SHORT, LATE = 200, 200, 1 << 16
# After so many seconds a connection that has not asked yet can lose its place to a newcomer.
YIELD = 1
visitors, asking, lines = {}, {}, deque(maxlen=100)


def shown(console):
    every = [line.rstrip() for line in console.replace("\r", "").replace("\0", "").split("\n")]
    return [line for line in every if any(re.fullmatch(STAMP + one, line) for one in SHOWN) and not ADDRESS.search(line)]


class Tail:
    """One console from now on. The file is opened once, while this program may still read it."""

    def __init__(self, name, path):
        self.name, self.file, self.rest = name, os.open(path, os.O_RDONLY | os.O_CLOEXEC), b""
        self.at = os.fstat(self.file).st_size

    def new(self):
        if os.fstat(self.file).st_size < self.at:  # It was begun anew.
            self.at, self.rest = 0, b""
        piece = os.pread(self.file, 1 << 18, self.at)
        self.at += len(piece)
        *whole, self.rest = (self.rest + piece).split(b"\n")
        self.rest = self.rest[-4096:]
        return shown(b"\n".join(whole).decode(errors="replace")) if whole else []


def send(writer, some, now):
    one = visitors[writer]
    one["n"] += 1
    said = [dict(server=line["server"], text=line["text"], at=line["at"], ago=round(now - line["read"], 3)) for line in some]
    writer.write(f"data: {json.dumps(dict(n=one['n'], lines=said))}\n\n".encode())
    if writer.transport.get_write_buffer_size() > LATE:
        guest.cut(writer)


async def tick(tails):
    due = 0.0
    while True:
        now = time.monotonic()
        some = [dict(server=tail.name, text=text, at=round(time.time(), 3), read=now) for tail in tails for text in tail.new()]
        lines.extend(some)
        if some or now >= due:
            due = now + BEAT
            for writer in list(visitors):
                send(writer, some, now)
        await asyncio.sleep(LOOK)


def held_by(address):
    """How many connections this address has, with those that have not asked yet."""
    return sum(one["address"] == address for one in (*asking.values(), *visitors.values()))


def enters(writer, who, each):
    """Whether this connection gets a place to ask from. Behind a proxy nobody knows whose it is before it has asked."""
    address = (writer.get_extra_info("peername") or ("",))[0]
    if who not in ("all", address) or each and not guest.NAMED and held_by(address) >= each:
        return False
    if len(asking) >= SHORT:
        oldest = next(iter(asking))
        if time.monotonic() - asking[oldest]["since"] < YIELD:
            return False
        del asking[oldest]
        guest.cut(oldest)
    asking[writer] = dict(address=None if guest.NAMED else address, since=time.monotonic())
    return True


async def talk(who, each, reader, writer):
    if not enters(writer, who, each):
        return guest.cut(writer)
    try:
        writer.get_extra_info("socket").setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, GONE * 1000)
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HEAD)
        if not re.match(rb"GET /(\?\S*)? HTTP/1\.\d\r\n", head) or writer not in asking:  # Its place may have gone to another one just now.
            return guest.answer(writer, 404, b"there is nothing here", more="Connection: close\r\n")
        address = guest.visitor(head) if guest.NAMED else asking[writer]["address"]
        if each and guest.NAMED and held_by(address) >= each:
            return guest.answer(writer, 503, b"one address has all its places", more="Connection: close\r\n")
        if len(visitors) >= STREAMS:
            return guest.answer(writer, 503, b"every place is taken", more="Connection: close\r\n")
        writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nCache-Control: no-store\r\nX-Accel-Buffering: no\r\n"
                     f"Access-Control-Allow-Origin: *\r\n{guest.SAFE}Connection: close\r\n\r\n".encode())
        del asking[writer]
        visitors[writer], now = dict(address=address, n=0), time.monotonic()
        send(writer, [line for line in lines if now - line["read"] < RECENT], now)
        while await reader.read(1024):
            pass
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, OSError):
        pass
    finally:
        visitors.pop(writer, None)
        asking.pop(writer, None)
        writer.close()


def makes_no_sense(who, each, named):
    """Why these words would give a bound for each visitor that is none, or None."""
    if named and who == "all":
        return f"the line {named} is a proxy's word, so this has to be for one address alone: others would write there what they like"
    if named == "forwarded":
        return "a proxy may hand on Forwarded as the visitor wrote it"
    if each and who != "all" and not named:
        return "all visitors have the one address of the proxy: without <visitor>, <each> would be a bound for all of them together"
    return None


async def main():
    port, who, each, guest.NAMED = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4].lower().strip("-")
    if wrong := makes_no_sense(who, each, guest.NAMED):
        print(f"console.py: {wrong}", file=sys.stderr)
        sys.exit(2)
    tails = [Tail(*one.split("=", 1)) for one in sys.argv[5:]]
    door = await asyncio.start_server(lambda reader, writer: talk(who, each, reader, writer), "0.0.0.0", port, limit=8192, backlog=256)
    if os.getuid() == 0:
        os.setgroups([])
        os.setgid(65534)
        os.setuid(65534)
    async with door:
        await tick(tails)


if __name__ == "__main__":
    asyncio.run(main())
