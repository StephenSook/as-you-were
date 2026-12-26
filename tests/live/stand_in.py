#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A stand-in for the proxy in front of the live page, as small as can be: for tests alone.

  stand_in.py <address> <port> <to address> <port>

It ends the visitor's connection and has one of its own to the page. It throws away what the visitor wrote as X-Real-IP and writes
the address there that it sees. It keeps nothing, and puts nothing together."""
import asyncio
import resource
import sys

HEAD = 30


async def pipe(reader, writer):
    try:
        while piece := await reader.read(1 << 16):
            writer.write(piece)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


async def visit(at, to, reader, writer):
    try:
        async with asyncio.timeout(HEAD):
            head = await reader.readuntil(b"\r\n\r\n")
            up, down = await asyncio.open_connection(*to, local_addr=(at, 0))
    except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
        writer.close()
        return
    kept = [line for line in head[:-4].split(b"\r\n") if not line.lower().startswith((b"x-real-ip:", b"connection:"))]
    down.write(b"\r\n".join([*kept, b"X-Real-IP: " + writer.get_extra_info("peername")[0].encode(), b"Connection: close"]) + b"\r\n\r\n")
    await asyncio.gather(pipe(reader, down), pipe(up, writer))


async def main(at, port, to, its_port):
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(8192, most), most))
    server = await asyncio.start_server(lambda reader, writer: visit(at, (to, int(its_port)), reader, writer), at, int(port), backlog=512)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    asyncio.run(main(*sys.argv[1:]))
