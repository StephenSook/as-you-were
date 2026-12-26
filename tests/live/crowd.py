#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Many visitors of the live page at once, each with an address of its own, while the servers under it crash.

  crowd.py plan --seed <n> [--come <n>] [--hours <h>]
        What the seed says of the visitors who come and go.
  crowd.py run <new folder> --page <address:port> [--consoles <address:port>] --net <a.b> --seed <n> [--stay <n>] [--come <n>] [--hours <h>]
        `--stay` visitors come at the beginning and stay. `--come` places have one visitor after the other, who come and go when
        the seed says so, whatever the servers do at that moment. Every 2 s a newcomer asks for the page and for what is known. Two
        more listen to the consoles. The visitors' addresses are a.b.1.1 and on, so this computer has to have all of a.b.0.0/16.
        It ends when there is a file named `over` in the folder.

Each visitor does what the page does in a browser: one request, whose answer does not end. It checks the number of each line. It asks
no second time when the answer ends. What it hears is written down and not judged here: crowd_count.py does that.
A visitor whose time is over goes only in the moment in which the next line came in order, and not within 65 s after a silence of more
than 0.6 s. So nobody goes while nothing comes, and whoever was there at a panic has had the time to get his link.

  streams.jsonl     for each visitor: asked, opened, each time without a line of more than 0.3 s, each link of its chain as it came, once
                    a minute the last number, and its end: `left` when it went as the seed said, `over` when this program was told
                    to end, and `ended` for everything else
  newcomers.jsonl   the code of each answer and how long it took
  consoles.jsonl    each line of a console as it came, and each time of more than 1 s without a word

All times are seconds since 1970 by the clock of this computer, which plays the loop too."""
import argparse
import asyncio
import json
from pathlib import Path
import random
import resource
import sys
import time

GAP, QUIET, EACH, HOURS = 0.3, 1.0, 2.0, 5.0
# A silence after which a visitor stays, and for how long, in seconds.
LONG, AFTER = 0.6, 65
# In seconds: how long a place of `--come` is empty, and how long a visitor stays there.
EMPTY, STAYS = (0, 240), (60, 2400)
# How long a visitor waits until its answer begins, and a newcomer for all of one, in seconds. Who comes while a server is dead waits.
BEGINS, WHOLE = 60, 10


def plan(seed, come, hours):
    """For each place the visitors one after the other: when they come, in seconds after the beginning, and how long they stay."""
    draw, places = random.Random(seed), []
    for _ in range(come):
        at, place = 0.0, []
        while True:
            at += draw.uniform(*EMPTY)
            if at >= hours * 3600:
                break
            place.append((round(at, 1), round(draw.uniform(*STAYS), 1)))
            at += place[-1][1]
        places.append(place)
    return places


class Crowd:
    def __init__(self, args):
        self.args, self.over = args, args.folder / "over"
        self.page, self.consoles = ((one.rsplit(":", 1)[0], int(one.rsplit(":", 1)[1])) if one else None for one in (args.page, args.consoles))
        self.files = {name: (args.folder / f"{name}.jsonl").open("x", buffering=1) for name in ("streams", "newcomers", "consoles")}
        self.streams = 0

    def note(self, name, **what):
        self.files[name].write(json.dumps(dict(what, at=round(time.time(), 3))) + "\n")

    async def ask(self, to, path, own, wait):
        """The code of an answer, how long it is or None, and both ends of its connection."""
        async with asyncio.timeout(wait):
            reader, writer = await asyncio.open_connection(*to, local_addr=(own, 0), limit=1 << 20)
            try:
                # Each says that it is somebody else. A proxy has to throw that away.
                writer.write(f"GET {path} HTTP/1.1\r\nHost: page\r\nX-Real-IP: 198.51.100.7\r\n\r\n".encode())
                head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
            except BaseException:
                writer.transport.abort()
                raise
        fields = dict(line.lower().split(": ", 1) for line in head.split("\r\n")[1:] if ": " in line)
        return int(head.split()[1]), int(fields["content-length"]) if "content-length" in fields else None, reader, writer

    async def visit(self, own, stays=None):
        """One visitor. `stays` is how long, and None is to the end."""
        self.streams += 1
        me, number, last, silence, writer = self.streams, 0, None, None, None
        self.note("streams", visitor=me, own=own, what="asked", stays=stays)
        try:
            code, _, reader, writer = await self.ask(self.page, "/stream", own, BEGINS)
            if code != 200:
                return self.note("streams", visitor=me, what="refused", code=code)
            self.note("streams", visitor=me, what="opened")
            until = None if stays is None else time.monotonic() + stays
            told = time.monotonic()
            while True:
                line = await reader.readuntil(b"\n")
                if not line.startswith(b"data: "):
                    continue
                heard, said = time.time(), json.loads(line[6:])
                if said["n"] != number + 1:
                    return self.note("streams", visitor=me, what="ended", why=f"line {said['n']} came after {number}", n=number, last=round(last or 0, 3))
                number += 1
                if last and heard - last > GAP:
                    self.note("streams", visitor=me, what="gap", n=number, since=round(last, 3), s=round(heard - last, 3))
                    silence = heard if heard - last > LONG else silence
                last = heard
                if mine := said.get("mine"):
                    self.note("streams", visitor=me, what="link", number=mine["number"], survived=mine["survived"], link=mine["link"])
                if until and time.monotonic() >= until and (silence is None or heard - silence > AFTER):
                    return self.note("streams", visitor=me, what="left", n=number, last=round(last, 3))
                if time.monotonic() - told > 60:
                    told = time.monotonic()
                    self.note("streams", visitor=me, what="hears", n=number)
        except asyncio.CancelledError:
            self.note("streams", visitor=me, what="over", n=number, last=round(last or 0, 3))
            raise
        except (OSError, ValueError, KeyError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as error:
            self.note("streams", visitor=me, what="ended", why=f"{type(error).__name__}: {error}"[:200], n=number, last=round(last or 0, 3))
        finally:
            if writer:
                writer.transport.abort()

    async def place(self, own, visitors, begun):
        for at, stays in visitors:
            await asyncio.sleep(max(0, begun + at - time.monotonic()))
            await self.visit(own, stays)

    async def newcomers(self):
        n = 0
        while True:
            n += 1
            for path in ("/", "/state"):
                begun, code, writer = time.monotonic(), None, None
                try:
                    async with asyncio.timeout(WHOLE):
                        code, length, reader, writer = await self.ask(self.page, path, f"{self.args.net}.9.{1 + n % 250}", WHOLE)
                        await reader.readexactly(length or 0)
                except (OSError, ValueError, TimeoutError, asyncio.IncompleteReadError) as error:
                    code = type(error).__name__
                finally:
                    if writer:
                        writer.transport.abort()
                self.note("newcomers", path=path, code=code, s=round(time.monotonic() - begun, 3))
            await asyncio.sleep(EACH)

    async def ear(self, own):
        """Listens to the consoles, and asks again when that ends, as the page does."""
        while True:
            writer = None
            try:
                code, _, reader, writer = await self.ask(self.consoles, "/", own, WHOLE)
                self.note("consoles", own=own, what="opened", code=code)
                last = time.time()
                while code == 200:
                    async with asyncio.timeout(20):
                        line = await reader.readuntil(b"\n")
                    if not line.startswith(b"data: "):
                        continue
                    heard = time.time()
                    if heard - last > QUIET:
                        self.note("consoles", own=own, what="quiet", since=round(last, 3), s=round(heard - last, 3))
                    last = heard
                    for one in json.loads(line[6:])["lines"]:
                        self.note("consoles", own=own, what="line", server=one["server"], text=one["text"], read=one["at"], ago=one["ago"])
            except (OSError, ValueError, KeyError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as error:
                self.note("consoles", own=own, what="ended", why=type(error).__name__)
            finally:
                if writer:
                    writer.transport.abort()
            await asyncio.sleep(EACH)

    async def run(self):
        args = self.args
        while not self.over.exists():  # The door opens when the loop is ready, and not before.
            try:
                code, _, _, writer = await self.ask(self.page, "/", f"{args.net}.8.1", 5)
                writer.transport.abort()
                if code == 200:
                    break
            except (OSError, ValueError, TimeoutError, asyncio.IncompleteReadError):
                pass
            await asyncio.sleep(1)
        begun = time.monotonic()
        tasks = [asyncio.create_task(self.visit(f"{args.net}.{1 + n // 200}.{1 + n % 200}")) for n in range(args.stay)]
        tasks += [asyncio.create_task(self.place(f"{args.net}.7.{1 + n}", visitors, begun)) for n, visitors in enumerate(plan(args.seed, args.come, args.hours))]
        tasks.append(asyncio.create_task(self.newcomers()))
        if self.consoles:
            tasks += [asyncio.create_task(self.ear(f"{args.net}.8.{n}")) for n in (2, 3)]
        while not self.over.exists():
            for task in tasks:
                if task.done() and task.exception():
                    raise task.exception()
            await asyncio.sleep(0.5)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = p.add_subparsers(dest="what", required=True)
    for what in ("plan", "run"):
        r = does.add_parser(what)
        r.add_argument("--seed", type=int, required=True)
        r.add_argument("--come", type=int, default=49)
        r.add_argument("--hours", type=float, default=HOURS)
        if what == "run":
            r.add_argument("folder", type=Path)
            r.add_argument("--page", required=True)
            r.add_argument("--consoles")
            r.add_argument("--net", required=True)
            r.add_argument("--stay", type=int, default=150)
    args = p.parse_args()
    if args.what == "plan":
        for n, visitors in enumerate(plan(args.seed, args.come, args.hours), 1):
            print(f"place {n:2}:", ", ".join(f"{at / 60:.1f}+{stays / 60:.1f}" for at, stays in visitors))
        return 0
    if args.stay > 1200 or args.come > 250:
        p.error("at most 1,200 who stay and 250 places for those who come and go")
    args.folder.mkdir()
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(4096, most), most))
    asyncio.run(Crowd(args).run())
    return 0


if __name__ == "__main__":
    sys.exit(main())
