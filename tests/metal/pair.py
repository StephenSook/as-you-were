# SPDX-License-Identifier: Apache-2.0
"""Does the private network between two rented servers carry what a cluster needs? To be asked before anything is installed.

usage: pair.py [--widths] <login> <address> <second address> <login> <address> <second address>

A login is a name for ssh, and SSH_CONFIG names the file that has it. The addresses are those of the private network. A card
that has no address yet is named with it, as 10.1.2.3/20@enp1s0f1: then it is switched on and gets that one too. Each server
gets its second address, as a control node beside a worker has one, and then every address asks every one of the other server,
in both directions:
  small   a ping, there and back
  full    a ping of 1,500 bytes, there and back
  tunnel  a datagram of 1,500 bytes to the port of virtax's tunnel, as the tunnel sends it for a full packet of a machine. It
          is read off the card of the other server, before any firewall
A card that takes less than 1,500 bytes at once sends the last two in two parts. With --widths both cards are set to 1,500
and to 1,450 one after the other, and all is asked with each.

No rule of a firewall is needed, none is changed, and nothing is written to a drive but that folder below. All that is
changed is taken back at the end, and it is looked whether that is so. When this program is cut off, each server takes it back
by itself ten minutes after the beginning, and a restart takes it back too. It refuses the card that leads to the internet, a
server with a machine on it, and one that somebody has taken with the folder /root/ayw-who.lock, which it takes itself.

It ends with 0 when all arrived, with 1 when something did not or was not taken back, and with 2 when nothing was tried."""
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import time

PORT = 6082  # GENEVE_PORT in virtax/worker/network/maps/src/lib.rs
FULL = 1500
LOCK, WHO = Path("/root/ayw-who.lock"), Path("/root/ayw-who")
UNIT = "ayw-pair"
PACKET_IP = 0x0800


# On the server. This file is what its Python reads, and the words after it say what to do.

def ip(*words):
    return subprocess.run(["ip", *words], check=True, capture_output=True, text=True).stdout


def card_of(address):
    """The card with this address, or the one that is named with it: its name, the address, and the length of its network."""
    if "@" in address:
        own, card = address.split("@")
        return card, *own.split("/")
    found = [(card["ifname"], address, own["prefixlen"]) for card in json.loads(ip("-j", "-4", "address", "show"))
             for own in card["addr_info"] if own["local"] == address]
    if len(found) != 1:
        sys.exit(f"{len(found)} cards have the address {address}")
    return found[0]


def busy():
    for process in Path("/proc").glob("[0-9]*/comm"):
        try:
            name = process.read_text().strip()
        except OSError:
            continue  # It has ended in between.
        if name.startswith(("virtax-vmm", "qemu-system")):
            return f"{name} runs here: a round, or a machine of somebody"
    return None


def look(card):
    """All that this program can change on a card, for the look before and after."""
    now = json.loads(ip("-j", "address", "show", "dev", card))[0]
    return dict(card=card, width=now["mtu"], up="UP" in now["flags"],
                all=sorted((own["local"], own["prefixlen"]) for own in now["addr_info"]))


def owner(card, address):
    """Does somebody on this network answer to the address? The ping only makes Linux ask for the card behind it."""
    subprocess.run(["ping", "-n", "-q", "-c", "2", "-w", "2", "-I", card, address], capture_output=True)
    return any("lladdr" in one for one in json.loads(ip("-j", "neighbour", "show", "to", address, "dev", card) or "[]"))


def undo(before, added):
    """The words that take it back. Each one also when the one before it failed."""
    card = before["card"]
    return "; ".join([*(f"ip address delete {own} dev {card}" for own in added), f"ip link set {card} mtu {before['width']}",
                      *([] if before["up"] else [f"ip link set {card} down"]), f"rmdir {LOCK}"])


def take(address, second):
    if os.geteuid():
        sys.exit("this needs root")
    if why := busy():
        sys.exit(why)
    card, own, length = card_of(address)
    before = look(card)
    if any(route["dev"] == card for route in json.loads(ip("-j", "-4", "route", "show", "default"))):
        sys.exit(f"{card} is the way to the internet, not a private card")
    new = [one for one in (own, second) if one != own or "@" in address]
    here = [one["local"] for some in json.loads(ip("-j", "-4", "address", "show")) for one in some["addr_info"]]
    for one in new:
        if one in here:
            sys.exit(f"the address {one} is here already")
    try:
        LOCK.mkdir()
    except FileExistsError:
        sys.exit("somebody has taken this server: " + (WHO.read_text().strip() if WHO.exists() else "no word who"))
    added = [f"{one}/{length}" for one in new]
    back = undo(before, added)
    try:
        # Before the change: whatever happens to the login, this takes it back.
        subprocess.run(["systemd-run", "--quiet", "--collect", f"--unit={UNIT}", "--on-active=600", "/bin/sh", "-c", back],
                       check=True)
        ip("link", "set", card, "up")
        for one in added:
            if owner(card, one.split("/")[0]):
                sys.exit(f"somebody else has the address {one.split('/')[0]}")
            ip("address", "add", one, "dev", card)
    except BaseException:
        give(back)
        raise
    print(json.dumps(dict(before=before, back=back, own=own)))


def give(back):
    subprocess.run(["systemctl", "stop", f"{UNIT}.timer"], check=False)
    subprocess.run(["/bin/sh", "-c", back], check=False, capture_output=True)


def hear(card, sender, own, seconds="4"):
    """Counts what comes from there for the tunnel's port: how many bytes, and in how many parts."""
    with socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(PACKET_IP)) as ear:
        ear.bind((card, PACKET_IP))
        print("hears", flush=True)
        parts, end = {}, time.monotonic() + float(seconds)
        while (left := end - time.monotonic()) > 0:
            ear.settimeout(left)
            try:
                packet, where = ear.recvfrom(65535)
            except TimeoutError:
                break
            if where[2] == socket.PACKET_OUTGOING or packet[9] != socket.IPPROTO_UDP:
                continue
            if (packet[12:16], packet[16:20]) != (socket.inet_aton(sender), socket.inet_aton(own)):
                continue
            head, whole = (packet[0] & 15) * 4, int.from_bytes(packet[2:4])
            begin = (int.from_bytes(packet[6:8]) & 0x1FFF) * 8
            if begin == 0 and int.from_bytes(packet[head + 2:head + 4]) != PORT:
                continue
            got = parts.setdefault(packet[4:6], {})
            got[begin] = whole - head
            if sum(got.values()) == FULL - 20:
                print(json.dumps(len(got)))
                return
    sys.exit(1)


def say(own, to):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as mouth:
        # As virtax's tunnel does it: a card that is too narrow may send it in parts.
        mouth.setsockopt(socket.IPPROTO_IP, 10, 0)  # IP_MTU_DISCOVER, IP_PMTUDISC_DONT
        mouth.bind((own, 0))
        for _ in range(5):
            mouth.sendto(bytes(FULL - 28), (to, PORT))
            time.sleep(.2)


def ping(own, to, size, way):
    done = subprocess.run(["ping", "-n", "-q", "-c", "5", "-i", "0.2", "-w", "4", "-I", own, "-M", way, "-s",
                           str(int(size) - 28), to], capture_output=True, text=True)
    sys.exit(done.returncode)


# Here.

def there(login, *words, **more):
    config = ["-F", os.environ["SSH_CONFIG"]] if os.environ.get("SSH_CONFIG") else []
    command = ["ssh", *config, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", login,
               shlex.join(["python3", "-I", "-", *map(str, words)])]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **more)
    process.stdin.write(Path(__file__).read_text(encoding="utf-8"))
    process.stdin.close()
    process.stdin = None  # communicate() would write to it.
    return process


def done(login, *words):
    process = there(login, *words)
    out, err = process.communicate(timeout=60)
    return process.returncode, out.strip(), err.strip()


def asked(login, card, own, other, other_card, to, width):
    """The three questions from one address to one of the other server."""
    way = "do" if width >= FULL else "dont"
    said = {"small": done(login, "ping", own, to, 84, "do")[0] == 0, "full": done(login, "ping", own, to, FULL, way)[0] == 0}
    ear = there(other, "hear", other_card, own, to)
    heard = ear.stdout.readline().strip() == "hears" and done(login, "say", own, to)[0] == 0
    out, _ = ear.communicate(timeout=30)
    said["tunnel"] = heard and ear.returncode == 0
    parts = f" in {out.strip()} part{'s' if out.strip() != '1' else ''}" if said["tunnel"] else ""
    return said, parts


def main(args):
    widths = "--widths" in args
    args = [word for word in args if word != "--widths"]
    if len(args) != 6 or any(word.startswith("-") for word in args):
        print(__doc__, file=sys.stderr)
        return 2
    sides = [dict(login=args[at], address=args[at + 1], second=args[at + 2]) for at in (0, 3)]
    taken, good = [], None
    try:
        for side in sides:
            code, out, err = done(side["login"], "take", side["address"], side["second"])
            if code:
                print(f"NOTHING WAS TRIED: {side['login']}: {(err or out or 'no login').splitlines()[-1]}")
                return 2
            side.update(json.loads(out))
            taken.append(side)
        for width in (1500, 1450) if widths else (None,):
            for side in sides if width else ():
                code, _, err = done(side["login"], "width", side["before"]["card"], width)
                if code:
                    print(f"{side['login']}: its card does not take {width} bytes: {err.splitlines()[-1]}")
            own = width or min(side["before"]["width"] for side in sides)
            print(f"cards at {own} bytes, a full packet goes {'whole' if own >= FULL else 'in two parts'}")
            all_well = True
            for one, other in (sides, sides[::-1]):
                for i, name in enumerate(("own", "second")):
                    for j, to in enumerate(("own", "second")):
                        said, parts = asked(one["login"], one["before"]["card"], one[name], other["login"],
                                            other["before"]["card"], other[to], own)
                        all_well = all_well and all(said.values())
                        print(f"  {one['login']} address {i + 1} to {other['login']} address {j + 1}: " +
                              ", ".join(f"{what} {'ok' if well else 'NO'}" for what, well in said.items()) + parts, flush=True)
            print(f"with cards at {own} bytes this network " + ("carries it all" if all_well else "DOES NOT CARRY ALL OF IT"))
            good = bool(good) or all_well
    finally:
        clean = True
        for side in taken:
            try:
                done(side["login"], "give", side["back"])
                code, out, _ = done(side["login"], "look", side["before"]["card"])
                same = code == 0 and json.loads(out) == side["before"]
            except subprocess.TimeoutExpired:
                same = False
            clean = clean and same
            print(f"{side['login']}: " + ("as it was before" if same else "NOT AS IT WAS BEFORE, look at it by hand"))
    return 0 if good and clean else 1


if __name__ == "__main__":
    on_server = dict(take=take, give=give, hear=hear, say=say, ping=ping,
                     look=lambda card: print(json.dumps(look(card))),
                     width=lambda card, width: print(ip("link", "set", card, "mtu", width)))
    if len(sys.argv) > 1 and sys.argv[1] in on_server:
        on_server[sys.argv[1]](*sys.argv[2:])
    else:
        sys.exit(main(sys.argv[1:]))
