"""Before each crash of a row the server is asked whether it is protected. If it says no, it is not crashed."""
import json
import time

if __package__:
    from .witness import save
else:
    from witness import save

READY = 180  # s. So long the next Linux has to say that it is protected. It takes the dead one's memory first.
# One call, so that all of it is of one Linux. `raise loaded` writes server.json.
ASK = ("cat /proc/sys/kernel/random/boot_id; nproc; sed -n 's/^MemTotal: *\\([0-9]*\\) kB$/\\1/p' /proc/meminfo; "
       "said=$(/usr/lib/raise/raise loaded 2>&1); echo $?; for f in server grow; do "
       "tr -d '\\n' 2> /dev/null < /run/raise/$f.json; echo; done; printf '%s\\n' \"$said\"")


def look(rig, number):
    """What this Linux says of itself, asked until it says that it is protected or READY is over."""
    begun = time.monotonic()
    while True:
        boot, cpus, memory, code, server, grown, *said = rig.again(rig.call, "ssh", ASK, timeout=30).split("\n")
        found = dict(round=number, boot=boot, cpus=int(cpus), memory_kb=int(memory), code=int(code),
                     server=json.loads(server or "null"), grown=json.loads(grown or "null"), said=[s for s in said if s])
        if protected(found) or time.monotonic() - begun > READY:
            return dict(found, at=time.time(), asked_for_ms=int((time.monotonic() - begun) * 1000))
        time.sleep(1)


def protected(found):
    """Both words of the server have to say so, and of this Linux."""
    server = found["server"] or {}
    return (found["code"] == 0 and server.get("boot") == found["boot"] and server.get("lacks") == []
            and not any(line.startswith("NOT PROTECTED") for line in found["said"]))


def looks_of(rig, root):
    """Before each crash, and once after the last one."""
    def before(number):
        found = look(rig, number)
        save(root / "looks.jsonl", found)
        if not protected(found):
            print(f"no crash {number}: the server says that it is not protected", *found["said"], sep="\n  ", flush=True)
        return protected(found)
    return before
