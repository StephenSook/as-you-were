# SPDX-License-Identifier: Apache-2.0
"""Stands before talk.py in the program of a machine that crashes its server by itself, once a minute. CALL is one of the
two calls of guilty.c. On a server without that module each call is only refused."""
import ctypes
import mmap
import threading
import time


def ask():
    amd = "AuthenticAMD" in open("/proc/cpuinfo").read()
    code = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
    # mov rax, rdi; vmmcall or vmcall; ret
    code.write(b"\x48\x89\xf8" + (b"\x0f\x01\xd9" if amd else b"\x0f\x01\xc1") + b"\xc3")
    call = ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_ulong)(ctypes.addressof(ctypes.c_char.from_buffer(code)))
    while True:
        time.sleep(60)
        call(CALL)  # noqa: F821 - the line before this text says which


threading.Thread(target=ask, daemon=True).start()
