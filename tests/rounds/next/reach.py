# SPDX-License-Identifier: Apache-2.0
"""The program of a machine that has opened connections to the outside, one over each of its network cards: a line every
50 ms with a name, this Linux' own id and a number. The first card's has the machine's name, the next ones <name>-2 and so
on. What comes back is read and thrown away. When a connection ends it stays, and opens no other.

    reach.py <address> <port> <name>"""
import fcntl
import socket
import struct
import sys
import threading
import time

ADDRESS_OF = 0x8915  # SIOCGIFADDR
BOOT = open("/proc/sys/kernel/random/boot_id").read().strip()


def read(peer):
    while peer.recv(4096):
        pass


def address_of(card):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asks:
        try:
            return socket.inet_ntoa(fcntl.ioctl(asks, ADDRESS_OF, struct.pack("256s", card.encode()))[20:24])
        except OSError:
            return None  # ignored: a card without an address is none of the machine's nets


def over(card, address):
    """A connection of which every frame goes over this card alone, there and back."""
    peer = socket.socket()
    peer.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, card.encode())
    peer.bind((address, 0))
    peer.connect((sys.argv[1], int(sys.argv[2])))
    threading.Thread(target=read, args=(peer,), daemon=True).start()
    return peer


cards = [(card, address_of(card)) for _, card in socket.if_nameindex() if card != "lo"]
cards = [card for card in cards if card[1]]
peers = {sys.argv[3] + (f"-{at}" if at > 1 else ""): over(*card) for at, card in enumerate(cards, 1)}
number = 0
while peers:
    for name, peer in list(peers.items()):
        try:
            peer.sendall(f"{name} {BOOT} {number}\n".encode())
        except OSError:
            del peers[name]
    number += 1
    time.sleep(0.05)
threading.Event().wait()
