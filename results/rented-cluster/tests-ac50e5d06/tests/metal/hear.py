"""The serial console of a rented server, as its provider gives it, into the file that server.sh reads.

usage: <what gives the console> | hear.py <file>

Whole lines only, at once, and the file only grows. The lines in which a firewall names strangers that knocked are left
out, so that no address of theirs gets into a record. When a new Linux takes the port over, one sign is torn: a byte that
no text has comes out, and the new Linux' first line right behind it. So such a byte ends a line. A prompt for a login ends
one too: what Linux says next stands right behind it, minutes later, and has to be found as a line of its own.
"""
import os
import re
import sys

# What is no UTF-8 is read as one of these.
TORN = re.compile("[\0\udc80-\udcff]+")
PROMPT = re.compile(rb"(?:^|(?<=[\r\n]))\S+ login: ")


def whole(line):
    return PROMPT.sub(rb"\g<0>\n", TORN.sub("\n", line.decode("utf-8", "surrogateescape")).encode())


def main(path):
    out = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    rest = b""
    while data := os.read(0, 65536):
        *lines, rest = (rest + data).split(b"\n")
        said = b"".join(whole(line) + b"\n" for line in lines if b"[UFW " not in line)
        if said:
            os.write(out, said)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
