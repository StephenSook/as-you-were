"""The console of a real server, heard by another one: writes down what wire/ sends.

usage: listen.py <file> <port> <address of the server that is heard>

A console file on the other server cannot be written by the one that crashes. Only what comes from this one address
is taken. The file only grows. It ends when it is stopped.
"""
import os
import socket
import sys

SO_RCVBUFFORCE = 33  # Python has no name for it


def main(path, port, source):
    ear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # The server speaks fastest while it dies, and a datagram that finds no room is lost.
    ear.setsockopt(socket.SOL_SOCKET, SO_RCVBUFFORCE, 16 << 20)
    ear.bind(("", int(port)))
    out = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    while True:
        said, (who, _) = ear.recvfrom(65536)
        if who == source:
            os.write(out, said)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
