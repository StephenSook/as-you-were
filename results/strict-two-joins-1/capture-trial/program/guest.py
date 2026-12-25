# In the machine: one thread writes a line to its disk and waits until the disk confirms it (fsync), again and again.
# A caller gets: how many writes were confirmed, the longest time one took since "reset", how long ago the last one
# was, and the last writes that took more than 100 ms (count:ms).
import os, socket, threading, time
count = 0; longest = 0.0; last = time.monotonic(); slow = []; lock = threading.Lock()
def writes():
    global count, longest, last
    f = os.open("/confirmed.txt", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    while True:
        began = time.monotonic()
        os.write(f, b"%d\n" % (count + 1)); os.fsync(f)
        now = time.monotonic()
        with lock:
            count += 1; longest = max(longest, now - began); last = now
            if now - began > 0.1:
                slow.append("%d:%.0f" % (count, (now - began) * 1000)); del slow[:-6]
        time.sleep(0.002)
threading.Thread(target=writes, daemon=True).start()
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("0.0.0.0", 8080)); s.listen(8)
while True:
    c, _ = s.accept()
    try:
        word = c.recv(16).strip()
        with lock:
            if word == b"reset": longest = 0.0
            c.sendall(("%d %.1f %.1f %s\n" % (count, longest * 1000, (time.monotonic() - last) * 1000, ",".join(slow) or "-")).encode())
    except OSError:
        pass
    c.close()
