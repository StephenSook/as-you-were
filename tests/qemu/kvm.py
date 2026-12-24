#!/usr/bin/env python3
"""Runs one virtual processor for two instructions. A /dev/kvm that can be opened proves little: this has to work.

kvm.py [device]    ends with 0, or says what KVM did not do and ends with 1. server.sh runs it inside of a server too.
"""
import ctypes
import fcntl
import mmap
import os
import struct
import sys


def run(device="/dev/kvm"):
    """Raises OSError or RuntimeError with the step that failed."""
    kvm = os.open(device, os.O_RDWR | os.O_CLOEXEC)
    if fcntl.ioctl(kvm, 0xAE00) != 12:  # KVM_GET_API_VERSION
        raise RuntimeError("this is another KVM than the one that every Linux has")
    vm = fcntl.ioctl(kvm, 0xAE01, 0)  # KVM_CREATE_VM
    memory = mmap.mmap(-1, 4096)
    memory[:3] = b"\xb0\x2a\xf4"  # mov al, 42; hlt
    address = ctypes.addressof(ctypes.c_char.from_buffer(memory))
    fcntl.ioctl(vm, 0x4020AE46, struct.pack("<IIQQQ", 0, 0, 0x1000, 4096, address))  # KVM_SET_USER_MEMORY_REGION
    cpu = fcntl.ioctl(vm, 0xAE41, 0)  # KVM_CREATE_VCPU
    state = mmap.mmap(cpu, fcntl.ioctl(kvm, 0xAE04))  # KVM_GET_VCPU_MMAP_SIZE
    special = bytearray(312)
    fcntl.ioctl(cpu, 0x8138AE83, special)  # KVM_GET_SREGS: the code segment is the first in it
    struct.pack_into("<Q", special, 0, 0)
    struct.pack_into("<H", special, 12, 0)
    fcntl.ioctl(cpu, 0x4138AE84, special)  # KVM_SET_SREGS
    fcntl.ioctl(cpu, 0x4090AE82, struct.pack("<18Q", *[0] * 16, 0x1000, 2))  # KVM_SET_REGS: where to begin
    fcntl.ioctl(cpu, 0xAE80, 0)  # KVM_RUN
    why = struct.unpack_from("<I", state, 8)[0]
    if why != 5:  # KVM_EXIT_HLT
        raise RuntimeError(f"the virtual processor stopped for reason {why} and not at the end of its two instructions")
    registers = bytearray(144)
    fcntl.ioctl(cpu, 0x8090AE81, registers)  # KVM_GET_REGS
    if registers[0] != 42:
        raise RuntimeError("the virtual processor ran, but did not do what it was told")


if __name__ == "__main__":
    try:
        run(*sys.argv[1:2])
    except (OSError, RuntimeError) as error:
        sys.exit(f"KVM runs no virtual processor here: {error}")
