#!/bin/bash
# ask.sh <machine> <look|reset>: what the machine's program says, asked inside the machine. One line.
timeout 10 vx machine exec "$1" -- python -I -c 'import socket,sys
s=socket.create_connection(("127.0.0.1",8080),3);s.sendall(sys.argv[1].encode());print(s.recv(4096).decode().strip())' "$2" 2>&1 | tail -1
