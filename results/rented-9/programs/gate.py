#!/usr/bin/python3 -IS
"""gate.py: the one thing that the key of the server that asks may do on the server that crashes. sshd starts it in the place of every order (command= in authorized_keys).

gate.json beside it has the orders of the test program: as they stand, or as a pattern for a number, a name or an id. Everything else is refused with 126. Each refusal is
written down and on the drive at once. What was let through is written down too, but a crash can lose the notes of the seconds before it. An
order that takes a program over the login (python3 -I -) gets it only when its SHA-256 is one of those in the list. An order without a program gets no input at all.
  gate.py --check     reads one order from its input and says what would be done with it. Nothing is done"""
import hashlib, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))


def which(order, rules):
    """The name of the rule that this order fits, and the sums of the programs that it may bring, or None."""
    for name, rule in rules.items():
        if order == rule.get("is") or "like" in rule and re.fullmatch(rule["like"], order, re.S):
            return name, rule.get("programs", [])
    return None, []


def note(text):
    try:
        with open(HERE + "/gate.log", "a") as file:
            file.write(f"{time.strftime('%FT%TZ', time.gmtime())} {text}\n")
            if text.startswith("REFUSED"):
                file.flush()
                os.fsync(file.fileno())
    except OSError:
        pass  # A dying Linux, or a full drive: the order counts, not the note.


def main():
    rules = json.load(open(HERE + "/gate.json"))
    if sys.argv[1:] == ["--check"]:
        name, programs = which(sys.stdin.read(), rules)
        print(f"{name or 'REFUSED'}{' with a program' if programs else ''}")
        return 0 if name else 126
    order = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    name, programs = which(order, rules)
    if not name:
        note(f"REFUSED {order[:120]!r}")
        sys.stderr.write("this key may not do that\n")
        return 126
    if programs:
        data = sys.stdin.buffer.read(2 << 20)
        if hashlib.sha256(data).hexdigest() not in programs:
            note(f"REFUSED {name}: another program, {len(data)} bytes")
            sys.stderr.write("this key may not bring that program\n")
            return 126
        source = os.memfd_create("program")
        os.write(source, data)
        os.lseek(source, 0, 0)
    else:
        source = os.open(os.devnull, os.O_RDONLY)
    note(name)
    os.dup2(source, 0)
    os.execv("/bin/bash", ["bash", "-c", order])


if __name__ == "__main__":
    sys.exit(main())
