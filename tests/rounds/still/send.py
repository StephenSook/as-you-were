#!/usr/bin/env python3
"""Sends 20 packets a second to a port of this computer, each with other bytes. Usage: send.py <port>"""

import os
import socket
import sys
import time

out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
while True:
    try:
        out.sendto(os.urandom(1400), ("127.0.0.1", int(sys.argv[1])))
    except ConnectionRefusedError:
        pass  # the server is not there right now
    time.sleep(0.05)
