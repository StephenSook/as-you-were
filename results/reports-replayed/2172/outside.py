"""outside.py: the server outside. Sends to whoever connects and writes down, twice a second, how much the other side has not taken yet, and how the connection ends."""
import fcntl, socket, struct, termios, threading, time
door = socket.create_server(("0.0.0.0", 7000), reuse_port=False)
def serve(s, who):
    said = 0
    def look():
        while True:
            try: left = struct.unpack("i", fcntl.ioctl(s.fileno(), termios.TIOCOUTQ, b"\0" * 4))[0]
            except (OSError, ValueError): return
            print(f"{time.time():.3f} {who} sent {said} left {left}", flush=True); time.sleep(0.5)
    threading.Thread(target=look, daemon=True).start()
    try:
        while True: said += s.send(b"x" * 1005 + b"\n"); time.sleep(0.05)
    except OSError as error: print(f"{time.time():.3f} {who} ENDED {type(error).__name__} {error} after {said}", flush=True)
while True:
    s, at = door.accept(); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); print(f"{time.time():.3f} {at[1]} connected", flush=True); threading.Thread(target=serve, args=(s, at[1]), daemon=True).start()
