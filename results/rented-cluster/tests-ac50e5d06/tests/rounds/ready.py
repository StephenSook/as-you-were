"""Before each crash of a row the server is asked whether it is protected. If it says no, it is not crashed.

Its answer goes into a file that others get, and onto the screen. So nothing of it is kept as it came: only the fields that are
named in `kept`, and of its sentences only what `plain` knows to be no address.
"""
import json
import re
import time

if __package__:
    from .witness import save
else:
    from witness import save

READY = 180  # s. So long the next Linux has to say that it is protected. It takes the dead one's memory first.
# One call, so that all of it is of one Linux. `raise loaded` writes server.json. If it cannot, an older one stays there.
ASK = ("cat /proc/sys/kernel/random/boot_id /proc/uptime; nproc; "
       "sed -n 's/^MemTotal: *\\([0-9]*\\) kB$/\\1/p' /proc/meminfo; "
       "said=$(/usr/lib/raise/raise loaded 2>&1); echo $?; for f in server grow; do "
       "tr -d '\\n' 2> /dev/null < /run/raise/$f.json; echo; done; printf '%s\\n' \"$said\"")

# What may stay of a sentence: words of letters, short numbers and files of `raise`. An address of any kind, also of a card
# or of memory, has a digit beside a letter or a mark inside, and so has a name with a domain.
PLAIN = re.compile(r"\(?(?:[A-Za-z_']+(?:-[A-Za-z_']+){0,2}|\d{1,8}|/(?:run|usr/lib)/raise(?:/[a-z-]+(?:\.json)?)*|<cut>)\)?[.,:;]?")
BOOT = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


# Behind this one `raise` quotes a line of the kernel, so the sentence ends here.
HARDWARE = "the hardware of the dead Linux had reported an error"


def plain(line):
    if HARDWARE in line:
        return "NOT PROTECTED: " * line.startswith("NOT PROTECTED: ") + HARDWARE
    return " ".join(word if PLAIN.fullmatch(word) else "<cut>" for word in line.split())


def kept(found):
    """What is kept of an answer. The same again if it was cut already."""
    def numbers(data, *names):
        return {name: data[name] for name in names if type(data.get(name)) is int}

    server, grown = found["server"], found["grown"]
    return dict(numbers(found, "round", "up_ms", "cpus", "memory_kb", "code", "asked_for_ms"),
                boot=BOOT.fullmatch(found["boot"])[0], at=float(found["at"]), said=[plain(line) for line in found["said"]],
                server=server and dict(numbers(server, "at_ms"), lacks=[plain(why) for why in server["lacks"]],
                                       boot=(BOOT.fullmatch(server["boot"]) or [None])[0]),
                grown=grown and dict(numbers(grown, "cpus", "memory_kb", "micros"),
                                     reasons=[plain(why) for why in grown["reasons"]]))


def answer(text):
    boot, up, cpus, memory, code, server, grown, *said = text.split("\n")
    return dict(boot=boot, up_ms=round(float(up.split()[0]) * 1000), cpus=int(cpus), memory_kb=int(memory), code=int(code),
                server=json.loads(server or "null"), grown=json.loads(grown or "null"), said=[line for line in said if line])


def look(rig, number):
    """What this Linux says of itself, asked until it says that it is protected or READY is over."""
    begun = time.monotonic()
    while True:
        text = rig.again(rig.call, "ssh", ASK, timeout=30)
        try:
            found = kept(dict(answer(text), round=number, at=time.time(),
                              asked_for_ms=int((time.monotonic() - begun) * 1000)))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            # The error itself would show what was read.
            raise ValueError("the server's answer about its protection does not read") from None
        if protected(found) or time.monotonic() - begun > READY:
            return found
        time.sleep(1)


def protected(found):
    """Both words of the server have to say so, of this Linux and since it was asked."""
    server = found["server"] or {}
    return (found["code"] == 0 and server.get("boot") == found["boot"] and server.get("lacks") == []
            and server.get("at_ms", -1) >= found["up_ms"]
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
