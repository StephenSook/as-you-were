"""Gives one processor of a test server no time for a while, as a busy computer under a virtual server can.

hold.py <the server's process> <number of the processor> <ms>

Only the thread that runs this processor stops, whatever the processor does at that moment. What is sent to it comes when
it goes on. When this program ends early, Linux lets the thread go on by itself.
"""
import ctypes
import os
import pathlib
import sys
import time

SEIZE, INTERRUPT, DETACH = 0x4206, 0x4207, 17
EVERY_THREAD = 0x40000000  # __WALL

libc = ctypes.CDLL(None, use_errno=True)
libc.ptrace.argtypes = (ctypes.c_long, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)


def ptrace(request, thread):
    if libc.ptrace(request, thread, None, None):
        error = ctypes.get_errno()
        sys.exit(f"ptrace {request:#x} of thread {thread}: {os.strerror(error)}")


def main(server, processor, ms):
    found = [path.read_text() for path in pathlib.Path("/sys/kernel/debug/kvm").glob(f"{int(server)}-*/vcpu{int(processor)}/pid")]
    if len(found) != 1:
        sys.exit(f"process {server} has {len(found)} processors with the number {processor}, and not one")
    thread = int(found[0])
    ptrace(SEIZE, thread)
    ptrace(INTERRUPT, thread)
    os.waitpid(thread, EVERY_THREAD)
    since = time.monotonic()
    time.sleep(int(ms) / 1000)
    ptrace(DETACH, thread)
    print(f"processor {processor} had no time for {(time.monotonic() - since) * 1000:.0f} ms")


if __name__ == "__main__":
    main(*sys.argv[1:])
