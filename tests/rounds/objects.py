#!/usr/bin/env python3
"""Every network object of a virtax server, one per line, so that two moments can be compared.

objects.py take                    prints them; runs on the server as root. Nothing is changed by it.
objects.py compare <one> <two>     what is only in one of the two files. Exit code 3 when something is: any other one but 0
                                   says that they were not compared.
  --drop <kind>                    the same without the lines of this kind; may be given again
  --second-linux                   <two> is from a Linux in which only the network was put back: see NOT_YET below
objects.py answer <file>           counts what the answer of raise-net put in this file calls lost. Exit code 1 when
                                   something is, or when there is no answer, or one without each map and each count
                                   that it has to have: the program itself ends with 0 then, because machines without
                                   some old connections are better than none.
objects.py maps <file> <commit>    how much memory the tables of virtax' packet programs take, from what
                                   `bpftool -j -f map show` printed on a server with an installation of this commit

A line begins with its kind: device, tap, address, route, rule, neighbour, sysctl, nft, pin, program, map, listen, lock,
module, file. What differs at every start and means nothing (numbers of devices and programs, counters, times) is left out
or put as a name: a device's number inside a map is written as the device's name.
"""
import collections
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

BPFTOOL = (sorted(glob.glob("/usr/lib/linux-tools-*/bpftool")) or ["bpftool"])[-1]
# What a connection leaves behind changes with every packet: counted, and written out only by the reader of the tables.
MOVING = {"VIRTAX_FLOWS", "VIRTAX_ANSWERS", "VIRTAX_OPENED", "VIRTAX_LEFT", "VIRTAX_ENTERED", "VIRTAX_BY_NODES",
          "VIRTAX_BY_MADE", "VIRTAX_SEEN", "VIRTAX_SSEEN", "VIRTAX_TRACE"}


def run(*command, ns=None):
    if ns:
        command = ("ip", "netns", "exec", ns) + command
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{' '.join(command)}: {done.stderr.strip()}")
    return done.stdout


def run_any(ns, *command):
    if ns:
        command = ("nsenter", f"--net=/run/netns/{ns}") + command
    return subprocess.run(command, capture_output=True, text=True).stdout


def lines_of(ns):
    where = ns or "host"
    links = json.loads(run("ip", "-d", "-j", "link", "show", ns=ns) or "[]")
    by_index = {link["ifindex"]: link["ifname"] for link in links}
    for link in links:
        name, info = link["ifname"], link.get("linkinfo", {})
        flags = " ".join(sorted(f for f in link["flags"] if f in ("UP", "NOARP", "PROMISC", "ALLMULTI")))
        # Only an address that a program chose is an object; what the kernel draws by lot is another one at every start.
        chosen = link.get("address", "")
        if name in ("vx-ing", "virtax-net-tun") or info.get("info_kind") == "bridge":
            chosen = "(random)"
        yield (f"device {where} {name} kind={info.get('info_kind', '-')} mac={chosen} mtu={link.get('mtu')} "
               f"flags={flags or '-'} queue={link.get('txqlen', '-')} qdisc={link.get('qdisc')} "
               f"queues={link.get('num_tx_queues')}/{link.get('num_rx_queues')} addrgen={link.get('inet6_addr_gen_mode')} "
               f"alias={json.dumps(link.get('ifalias'))} master={link.get('master', '-')} "
               f"data={json.dumps(info.get('info_data', {}), sort_keys=True)}")
        tun = f"/sys/class/net/{name}/tun_flags"
        if not ns and os.path.exists(tun):
            owner = open(f"/sys/class/net/{name}/owner").read().strip()
            group = open(f"/sys/class/net/{name}/group").read().strip()
            offloads = [line.strip() for line in run("ethtool", "-k", name).splitlines()
                        if re.match(r"\s*(tx-checksumming|tcp-segmentation-offload|tx-udp-segmentation|"
                                    r"generic-segmentation-offload|tx-tcp-.*segmentation|scatter-gather):", line)]
            yield f"tap {where} {name} flags={open(tun).read().strip()} owner={owner}/{group} open={held(name)} {'; '.join(offloads)}"
    for link in json.loads(run("ip", "-j", "address", "show", ns=ns) or "[]"):
        for at in link["addr_info"]:
            if at["family"] == "inet6" and at["scope"] == "link":
                continue
            yield (f"address {where} {link['ifname']} {at['local']}/{at['prefixlen']} scope={at['scope']} "
                   f"peer={at.get('address', '-')} dynamic={at.get('dynamic', False)}")
    for family in ("-4", "-6"):
        for route in run("ip", family, "route", "show", "table", "all", ns=ns).splitlines():
            if "fe80:" in route or "ff00::" in route:
                continue
            yield f"route {where} {family[1]} {re.sub(r' expires [0-9]+sec', '', ' '.join(route.split()))}"
        for rule in run("ip", family, "rule", "show", ns=ns).splitlines():
            yield f"rule {where} {family[1]} {' '.join(rule.split())}"
    for near in json.loads(run("ip", "-j", "neighbour", "show", ns=ns) or "[]"):
        yield f"neighbour {where} {near['dev']} {near['dst']} {near.get('lladdr', '-')} {'fixed' if 'PERMANENT' in near['state'] else 'learned'}"
    for line in run("sysctl", "-a", "--pattern", r"^net\.", ns=ns).splitlines():
        if re.search(r"nf_conntrack_count|stable_secret|\.nf_log|tcp_fastopen_key|rmem|wmem|tcp_mem|udp_mem|netns_count|"
                     r"route\.flush|tcp_max_orphans|perturb|bpf_jit_limit|drop_monitor|cdev", line):
            continue
        yield f"sysctl {where} {line}"
    chain = ""
    for line in run("nft", "-n", "-s", "list", "ruleset", ns=ns).splitlines():
        words = line.strip()
        if words.startswith(("table ", "chain ", "set ")):
            chain = words.rstrip(" {") if words.startswith("table ") else chain
        if words and words != "}":
            yield f"nft {where} {chain}: {words}"
    for kind in ("-t", "-u", "-w", "-0"):
        for line in run("ss", "-Hlnp", kind, ns=ns).splitlines():
            words = line.split()
            who = re.search(r'\("([^"]+)"', line)
            yield f"listen {where} {kind[1:]} {' '.join(words[3:5])} {who.group(1) if who else '-'}"
    for hook in json.loads(run(BPFTOOL, "-j", "net", "show", ns=ns)):
        for kind, attached in hook.items():
            order = collections.Counter()
            for one in attached:
                place = (one.get("devname"), one.get("kind"))
                order[place] += 1
                yield f"program {where} {kind} {one.get('devname')} {one.get('kind')} #{order[place]} {one.get('name')}"
    # The ingress node has a namespace of its own, and the numbers of devices in its maps are those of that namespace.
    for folder in sorted(glob.glob("/sys/fs/bpf/*/")):
        if (os.path.basename(folder.rstrip("/")) == "virtax-ingress") == bool(ns):
            yield from pinned(folder.rstrip("/"), by_index, ns)


def held(name):
    """How many open files are queues of the tap, and whose."""
    found = collections.Counter()
    for info in glob.glob("/proc/[0-9]*/fdinfo/*"):
        try:
            if re.search(rf"^iff:\s*{re.escape(name)}$", open(info).read(), re.M):
                found[open(f"/proc/{info.split('/')[2]}/comm").read().strip()] += 1
        except OSError:
            pass
    return ",".join(f"{who}*{count}" for who, count in sorted(found.items())) or "none"


def pinned(top, by_index, ns):
    """What lies under one folder of /sys/fs/bpf, with what the maps hold."""
    of = os.path.basename(top)
    for folder, _, files in sorted(os.walk(top)):
        yield f"pin folder {folder}"
        for name in sorted(files):
            path = f"{folder}/{name}"
            told = subprocess.run([BPFTOOL, "-j", "map", "show", "pinned", path], capture_output=True, text=True)
            if told.returncode:
                # This one ends with an error code also when it has told everything; an empty answer is the real failure.
                link = json.loads(run_any(ns, BPFTOOL, "-j", "link", "show", "pinned", path))
                yield f"pin {path} link={link['type']} on={link.get('devname')} {link['attach_type']}"
                continue
            shape = json.loads(told.stdout)
            entries = json.loads(run(BPFTOOL, "-j", "map", "dump", "pinned", path))
            if shape["type"].startswith("percpu"):
                entries = []
            yield (f"pin {path} map={shape['type']} key={shape['bytes_key']} value={shape['bytes_value']} "
                   f"most={shape['max_entries']} flags={shape['flags']}")
            if name in MOVING:
                yield f"map {of} {name} (moving) {'used' if any(any(byte != '0x00' for byte in e['value']) for e in entries) else 'empty'}"
                continue
            for entry in entries:
                key, value = (bytes(int(byte, 16) for byte in entry[part]) for part in ("key", "value"))
                if shape["type"] == "array" and not any(value):
                    continue
                yield f"map {of} {name} {told_as(name, key, value, by_index)}"


def told_as(name, key, value, by_index):
    def device(raw):
        return by_index.get(int.from_bytes(raw, "little"), f"(no device {int.from_bytes(raw, 'little')})")

    if name == "VIRTAX_TAPS":
        return f"{device(key)} = {dotted(value)}"
    if name == "VIRTAX_NETS":
        place = device(value[16:20]) if value[20] == 1 else dotted(value[16:20])
        return f"{dotted(key)} = network {value[:8].hex()} place {place} kind {value[20]} moved {value[21]}"
    if name == "VIRTAX_CONFIG":
        return (f"gateway {dotted(value[:4])} mask {dotted(value[4:8])} this {dotted(value[8:12])} underlay {dotted(value[12:16])} "
                f"tunnel {device(value[16:20])} device {device(value[20:24])} rest {value[24:].hex()}")
    if name == "VIRTAX_SINGLE_NODE_CONFIG":
        return f"address {dotted(value[:4])} veth {device(value[4:8])} card {device(value[8:12])} rest {value[12:].hex()}"
    if len(value) > 64:
        value = hashlib.sha256(value).digest()[:8]
    return f"{key.hex()} = {value.hex()}"


def dotted(raw):
    return ".".join(str(byte) for byte in raw[:4])


def around():
    """What no network namespace owns."""
    inodes = {}
    for folder, _, _ in os.walk("/sys/fs/bpf"):
        inodes[os.stat(folder).st_ino] = folder
    for line in open("/proc/locks"):
        words = line.split()
        if words[1] == "FLOCK" and int(words[5].split(":")[2]) in inodes:
            where = os.stat(inodes[int(words[5].split(":")[2])])
            if words[5].split(":")[:2] == [f"{os.major(where.st_dev):02x}", f"{os.minor(where.st_dev):02x}"]:
                yield f"lock {inodes[int(words[5].split(':')[2])]} {open(f'/proc/{words[4]}/comm').read().strip()}"
    for line in open("/proc/modules"):
        yield f"module {line.split()[0]}"
    for pattern in ("/etc/sysctl.d/*", "/etc/sysctl.conf", "/etc/modules-load.d/*", "/etc/modprobe.d/*", "/etc/systemd/network/*",
                    "/etc/netplan/*", "/etc/nftables.conf", "/run/netns/*", "/run/systemd/network/*", "/etc/udev/rules.d/*"):
        for path in sorted(glob.glob(pattern)):
            text = "" if path.startswith("/run/netns") else hashlib.sha256(open(path, "rb").read()).hexdigest()[:12]
            yield f"file {path} {text}".rstrip()


def take():
    found = list(around())
    for ns in [None] + sorted(os.path.basename(path) for path in glob.glob("/run/netns/*")):
        found += lines_of(ns)
    print("\n".join(sorted(found)))


# What is not the same in a second Linux in which only the network was put back. Each line has its reason; whatever is not
# here has to be the same.
NOT_YET = [
    (r"(listen|lock) ", "the programs of virtax and of the server do not run yet"),
    (r"neighbour .* learned$", "asked for again when it is needed"),
    (r"module ", "which ones are loaded shows in what works"),
    (r"map \S+ \S+ \(moving\) ", "connections, counted in rounds of their own"),
    (r"sysctl .*\.(tcp_ehash_entries|tcp_max_syn_backlog|tcp_max_tw_buckets|udp_hash_entries|nf_conntrack_expect_max|"
     r"inet_peer_threshold) ",
     "Linux takes them from the size of its memory"),
    (r"sysctl .*\.en\w+\.(promote_secondaries|accept_ra) ", "the server's own network service sets them"),
    (r"sysctl .*\.tcp_available_ulp ", "it lists modules, and tls comes with the first program that asks for it"),
    (r"address host en\w+ \S*:|route host 6 .* dev en", "IPv6 of a card; virtax' packets are IPv4 alone"),
]
OTHERWISE = [
    (r"(kind=veth .* queues=)\d+/\d+", r"\1(one for each processor)"),
    (r'("numqueues": )\d+', r"\1(the monitor's)"),
    (r"^(tap .* open=).*", r"\1(the monitor's, and it sets the offloads)"),
    (r" dynamic=(True|False)$", ""),
]


def in_a_second_linux(line):
    if any(re.match(pattern, line) for pattern, _ in NOT_YET):
        return None
    for pattern, instead in OTHERWISE:
        line = re.sub(pattern, instead, line)
    return line


def compare(arguments):
    drop, files, second = set(), [], False
    while arguments:
        one = arguments.pop(0)
        if one == "--drop":
            drop.add(arguments.pop(0))
        elif one == "--second-linux":
            second = True
        else:
            files.append(one)
    one, two = (collections.Counter(line for line in open(path).read().splitlines() if line.split(" ", 1)[0] not in drop)
                for path in files)
    if second:
        one, two = (collections.Counter(filter(None, map(in_a_second_linux, lines.elements()))) for lines in (one, two))
    if not one or not two:
        print("one of the two files is empty", file=sys.stderr)
        return 2
    gone, new = one - two, two - one
    for line in sorted(gone.elements()):
        print(f"- {line}")
    for line in sorted(new.elements()):
        print(f"+ {line}")
    print(f"{sum(one.values())} objects before, {sum(two.values())} after, {sum(gone.values())} gone, {sum(new.values())} new",
          file=sys.stderr)
    return 3 if gone or new else 0


# What `put` has to say of the connections: for each kind of network that a server has, of each of its maps.
MAPS = {"worker": ["VIRTAX_FLOWS", "VIRTAX_ANSWERS", "VIRTAX_OPENED", "VIRTAX_LEFT"],
        "ingress": ["VIRTAX_ENTERED", "VIRTAX_FLOWS"]}
COUNTS = {"opened": ["broken", "refused", "unfit"], "led": ["broken", "no_room", "unfit"]}


def unsaid(put):
    """The maps and counts that this answer does not have. A number that is not there is no zero."""
    opened, led = put.get("opened"), put.get("led")
    if not isinstance(opened, dict) or "lost" not in opened:
        yield from (f"opened: {count}" for count in COUNTS["opened"] if not isinstance((opened or {}).get(count), int))
    if isinstance(led, dict) and "lost" in led:
        return
    maps = {part["map"]: part for part in led or []}
    kinds = [kind for kind in MAPS if any(name.startswith(f"{kind}: ") for name in maps)]
    if not kinds:
        yield "every map"
    for name in (f"{kind}: {name}" for kind in kinds for name in MAPS[kind]):
        part = maps.get(name)
        if part is None:
            yield name
        elif not part.get("lost"):
            yield from (f"{name}: {count}" for count in COUNTS["led"] if not isinstance(part.get(count), int))


def answer(path):
    said = [json.loads(line) for line in open(path).read().splitlines() if line.startswith("{")]
    said = [one for one in said if "put" in one]
    if not said:
        print("no answer of raise-net put")
        return 1
    parts = [part for kind in ("opened", "led") for part in
             (lambda found: found if isinstance(found, list) else [found])(said[-1].get(kind, []))]
    lost = {what: sum(1 if isinstance(part.get(what), str) else part.get(what) or 0 for part in parts)
            for what in ("lost", "broken", "unfit", "no_room", "refused")}
    missing = list(unsaid(said[-1]))
    print(", ".join(f"{what} {count}" for what, count in lost.items()) + "".join(f"; not said: {one}" for one in missing))
    return 1 if missing or any(lost.values()) else 0


def maps(path, commit):
    """The kernel takes the memory of nearly all of them when they are made. A tree (lpm_trie) says 0 until it is filled."""
    tables = {}
    for one in json.load(open(path)):
        pins = [pin for pin in one.get("pinned", []) if pin.startswith("/sys/fs/bpf/virtax-")]
        if pins:
            tables[one["id"]] = (one["bytes_memlock"], one["max_entries"], os.path.basename(pins[0]))
    for size, entries, name in sorted(tables.values(), key=lambda one: (-one[0], one[2])):
        print(f"{size} bytes for {entries} entries: {name}")
    value = round(sum(size for size, *_ in tables.values()) / 1e6)
    print("FACT " + json.dumps({"id": "network-tables", "value": value, "unit": "MB of tables of virtax' packet programs",
                                "n": len(tables), "worst": value, "commit": commit, "run": "tests/rounds/objects.py maps"}))


if __name__ == "__main__":
    if sys.argv[1:] == ["take"]:
        take()
    elif len(sys.argv) >= 4 and sys.argv[1] == "compare":
        sys.exit(compare(sys.argv[2:]))
    elif len(sys.argv) == 3 and sys.argv[1] == "answer":
        sys.exit(answer(sys.argv[2]))
    elif len(sys.argv) == 4 and sys.argv[1] == "maps":
        maps(*sys.argv[2:])
    else:
        sys.exit(__doc__)
