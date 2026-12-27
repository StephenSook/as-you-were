"""Names the device behind each interrupt number (vector) of each processor, in the server's own Linux.

An interrupt that comes while Linux dies is delivered in the second Linux, which only knows its number. The kernel's
table of numbers is read through /proc/kcore; the places in its structs come from the kernel's own types (BTF).
"""
import re
import struct
import sys

BTF = "/sys/kernel/btf/vmlinux"
VECTORS = 256


def places(path):
    """The members of the kernel's structs that are needed here, in bytes: {(struct, member): place}."""
    raw = open(path, "rb").read()
    _, _, _, head, types, types_size, words, _ = struct.unpack_from("<HBBIIIII", raw)
    at, end, words = head + types, head + types + types_size, head + words

    def word(where):
        return raw[words + where:raw.index(b"\0", words + where)].decode()

    found = {}
    # What follows each kind of type: bytes in all, or bytes for each of its members.
    after = {1: (4, 0), 3: (12, 0), 6: (0, 8), 13: (0, 8), 14: (4, 0), 15: (0, 12), 17: (4, 0), 19: (0, 12)}
    while at < end:
        name, info, _ = struct.unpack_from("<III", raw, at)
        kind, many = info >> 24 & 31, info & 0xffff
        at += 12
        if kind in (4, 5):
            if word(name) in ("irq_desc", "irq_data"):
                for member in range(many):
                    called, _, bits = struct.unpack_from("<III", raw, at + 12 * member)
                    found[word(name), word(called)] = (bits & 0xffffff if info >> 31 else bits) // 8
            at += 12 * many
        else:
            once, each = after.get(kind, (0, 0))
            at += once + each * many
    return found


def memory(path):
    file = open(path, "rb")
    head = file.read(64)
    first, count = struct.unpack_from("<Q", head, 32)[0], struct.unpack_from("<H", head, 56)[0]
    file.seek(first)
    parts = [struct.unpack("<IIQQQQQQ", file.read(56)) for _ in range(count)]

    def read(address, size):
        address %= 2**64
        for _, _, offset, start, _, _, length, _ in parts:
            if start <= address and address + size <= start + length:
                file.seek(offset + address - start)
                return file.read(size)
        raise SystemExit(f"/proc/kcore has nothing at {address:#x}")
    return read


def main():
    place = places(BTF)
    number = place["irq_desc", "irq_data"] + place["irq_data", "irq"]
    symbols = {}
    for line in open("/proc/kallsyms"):
        address, _, name = line.split()[:3]
        if name in ("vector_irq", "__per_cpu_offset"):
            symbols[name] = int(address, 16)
    read = memory("/proc/kcore")
    names = {}
    for line in open("/proc/interrupts"):
        row = re.match(r" *(\d+):[ \d]*(.*)", line)
        if row:
            names[int(row[1])] = " ".join(row[2].split())
    processors = len(re.findall(r"^processor\b", open("/proc/cpuinfo").read(), re.M))
    for processor, offset in enumerate(struct.unpack(f"<{processors}Q",
                                                     read(symbols["__per_cpu_offset"], 8 * processors))):
        table = struct.unpack(f"<{VECTORS}q", read(symbols["vector_irq"] + offset, 8 * VECTORS))
        for vector, entry in enumerate(table):
            # A place that is free has a small number or a small error in it.
            if -4096 <= entry <= 4096:
                continue
            line, = struct.unpack("<I", read(entry + number, 4))
            print(f"{processor}.{vector} {line} {names.get(line, '-')}")


if __name__ == "__main__":
    sys.exit(main())
