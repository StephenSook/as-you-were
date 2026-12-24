"""The serial console of a rented server, as its provider gives it, into the file that server.sh reads.

usage: <what gives the console> | hear.py <file>

Whole lines only, at once, and the file only grows. The lines in which a firewall names strangers that knocked are left
out, so that no address of theirs gets into a record.
"""
import os
import sys


def main(path):
    out = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    rest = b""
    while data := os.read(0, 65536):
        *lines, rest = (rest + data).split(b"\n")
        said = b"".join(line + b"\n" for line in lines if b"[UFW " not in line)
        if said:
            os.write(out, said)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
