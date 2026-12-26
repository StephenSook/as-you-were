# Runs where vx is, and does what a person with virtax alone can do with its points. It takes one of the machine every so many
# seconds, as https://docs.virtax.dev/build/fork says: capture, wait until it is ready, copy its boot disk. Then it pins the
# point to the other worker (https://docs.virtax.dev/build/start-instantly), which answers at once and is waited for by
# nothing. All that can be done before is done before. It also asks the machine five times a second. When no answer came for
# NOTICED seconds it starts a machine from the newest point that is ready then, on the other worker, and routes the public port
# to that, as https://docs.virtax.dev/build/rollback says. Each step is one line of JSON, and so is each thing that it made or
# removed: whoever tidies up goes by these lines.
import json
import re
import socket
import subprocess
import sys
import threading
import time

NOTICED, KEPT = 2, 3
# What vx ends with when it refuses as things are, or when the cluster cannot answer now. The same can work a moment later.
LATER = 4, 7
told = json.loads(sys.argv[2])
lost, lock, ready = threading.Event(), threading.Lock(), []


class Failed(Exception):
    pass


BAD = Failed, OSError, ValueError, KeyError, StopIteration, subprocess.TimeoutExpired


def say(what, **more):
    with lock:
        print(json.dumps(dict(what=what, t=time.monotonic(), **more)), flush=True)


def vx(*words, again=0, seconds=120, each=None):
    """What vx says. What can work a moment later is asked again for `again` seconds. `each` is called before each try."""
    end = time.monotonic() + again
    while True:
        if each:
            each()
        done = subprocess.run(["vx", *words, "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=seconds)
        if done.returncode == 0:
            return json.loads(done.stdout)
        said = (done.stderr + done.stdout).strip()
        why = f"vx {' '.join(words[:2])} ended with {done.returncode}: {said[-400:]}"
        if words[:2] == ("machine", "create"):
            # One that did not start can be there all the same.
            for machine in sorted(set(re.findall(r"\bmch_\w+", said))):
                say("left", machine=machine)
        if done.returncode not in LATER or time.monotonic() > end:
            raise Failed(why)
        say("refused", why=why)
        time.sleep(0.2)


def remove(one):
    if one["copy"]:
        vx("disk", "remove", one["copy"], again=5)
        say("removed", id=one["copy"])
    vx("point", "remove", one["id"], again=5)
    say("removed", id=one["id"])


def point(number):
    """Takes one, and says whether it can be used."""
    name, one = f"{told['name']}-{number}", dict(point=number, id=None, copy=None, whole=False, done=threading.Event())
    try:
        one["id"] = vx("machine", "capture", told["machine"], "--name", name, again=told["every"],
                       each=lambda: say("asked", point=number))["id"]
        say("captured", point=number, id=one["id"])
        disks = vx("point", "wait", one["id"])["disks"]
        ready.append(one)
        say("ready", point=number)
        one["copy"] = vx("disk", "copy", next(disk["disk"] for disk in disks if disk["name"] == "boot"), "--name", name, again=10)["id"]
        say("copying", point=number, disk=one["copy"])
        vx("disk", "wait", one["copy"])
        one["whole"] = True
        say("copied", point=number)
    except BAD as error:
        say("failed", point=number, why=f"{type(error).__name__}: {error}")
        return False
    finally:
        one["done"].set()
        if not one["whole"] and not lost.is_set():
            # "Remove the point and capture a new one", says the page of a point that never becomes ready.
            if one in ready:
                ready.remove(one)
            if one["id"]:
                quietly(remove, one)
    if not lost.is_set():
        quietly(pin, one)
    while len(ready) > KEPT and not lost.is_set():
        quietly(remove, ready.pop(0))
    return True


def pin(one):
    vx("point", "pin", one["id"], "--on", told["on"])
    say("pinned", point=one["point"])


def quietly(does, one):
    """What helps and is not needed: when it fails, that is written down."""
    try:
        does(one)
    except BAD as error:
        say("not done", what_for=does.__name__, point=one["point"], why=f"{type(error).__name__}: {error}")


def take():
    number, slot, begin = 0, 0, time.monotonic()
    while not lost.is_set():
        number += 1
        if point(number):
            slot += 1
            lost.wait(max(0, begin + slot * told["every"] - time.monotonic()))
        else:
            lost.wait(1)


def watch():
    """Returns when the machine has not answered for so long. Each question has a connection of its own, and one begins every
    0.2 s, also while others still wait. So a try that hangs does not make this any later."""
    heard, q = [time.monotonic()], 0

    def one(q):
        try:
            with socket.create_connection((told["address"], told["port"]), 1) as s, s.makefile("rw") as f:
                f.write(json.dumps(dict(who="keeper", q=q)) + "\n")
                f.flush()
                json.loads(f.readline())
                heard.append(time.monotonic())
        except (OSError, ValueError):
            pass

    while (left := heard[-1] + NOTICED - time.monotonic()) > 0:
        q += 1
        threading.Thread(target=one, args=(q,), daemon=True).start()
        time.sleep(min(0.2, left))


def again():
    """From the newest point that is ready. If the copy of its disk is still being made, that is waited for: it takes no time."""
    for one in reversed(list(ready)):
        one["done"].wait(30)
        if one["whole"]:
            break
    else:
        raise Failed("no point is ready")
    say("starts", point=one["point"])
    made = vx("machine", "create", one["copy"], "--point", one["id"], "--name", f"{told['name']}-again",
              "--net", f"eth0={told['net']}", "--on", told["on"], "--wait", again=20)
    say("runs", machine=made["id"])
    vx("port", "route", told["port_id"], "--to", f"{made['id']}:eth0:8080", again=20)
    say("routed")


threading.Thread(target=take, daemon=True).start()
watch()
lost.set()
say("lost")
try:
    again()
except BAD as error:
    say("not started", why=f"{type(error).__name__}: {error}")
