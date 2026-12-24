# SPDX-License-Identifier: Apache-2.0
# runs in the guest: every connection gets a line each 50 ms: this Linux's id, the moment by its own clock, a count
import socket, threading, time
boot = open('/proc/sys/kernel/random/boot_id').read().strip()
start = time.monotonic()
def one(peer):
    n = 0
    with peer:
        while True:
            peer.sendall(f'{boot} {time.monotonic()-start:.3f} {n}\n'.encode()); n += 1
            time.sleep(0.05)
server = socket.create_server(('', 8080))
while True:
    peer, _ = server.accept()
    threading.Thread(target=one, args=(peer,), daemon=True).start()
