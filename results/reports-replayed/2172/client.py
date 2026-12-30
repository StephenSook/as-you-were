import socket, sys, threading, time
s = socket.create_connection((sys.argv[1], 7000)); every = float(sys.argv[2]); n = 0
def send():
    while True: time.sleep(every); s.send(b".")
if every: threading.Thread(target=send, daemon=True).start()  # a machine that also sends, once in so many seconds
while True:
    d = s.recv(65536)
    if not d: break
    n += len(d)
