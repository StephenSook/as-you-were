# Runs in the machine. For each line with a number N it writes N pages of its memory, far from each other, and answers.
import socket

PAGES = 40000
memory = bytearray(PAGES * 4096)
for page in range(PAGES):
    memory[page * 4096] = 1
at = 0
count = 0
door = socket.create_server(("0.0.0.0", 8080))
while True:
    connection = door.accept()[0]
    with connection, connection.makefile("rw") as f:
        for line in f:
            for _ in range(int(line)):
                at = (at + 7919) % PAGES
                count += 1
                memory[at * 4096] = count & 255
            f.write(f"{count}\n")
            f.flush()
