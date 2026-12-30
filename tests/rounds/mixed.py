# SPDX-License-Identifier: Apache-2.0
"""A cluster in which not every server has our build: where do its machines go, and what does virtax say of each server?

A protected server tells the control nodes its kept region as its memory (virtax/worker/bin/src/measure.rs). Whoever changes a
cluster to our build does it one server after the other. So for a while control nodes as virtax publishes them choose servers by
what our worker tells, and one of our servers stands beside a plain one. The same is asked four times here:

  ours       our build on all three servers, and both workers have a kept region
  controls   the three control nodes are those that virtax publishes
  plain      and server 3 is a plain one: the worker, the monitor and the module as published, and no kept region
  back       the control nodes are ours again, and server 3 stays plain

Each time machines of 512 MiB are made, and no server is named for them, until virtax has had no room for one for a minute. Then
every one of them has to answer, and all are removed.

  mixed.py <new folder> <our release, unpacked> <virtax as published>     three.sh mixed calls it with these

mixed.jsonl gets a line for each of the four, and `wrong` in it says what is not as it has to be. The servers are no good for
another test afterwards, and three.sh is told so."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cluster import DESK, SERVERS, WORKERS, prepare
from key_search import searched_after
from virtax import Rig
from witness import save

MIB = 1 << 20
EACH = 512  # MiB
PLAIN = WORKERS["worker-3"]
MOST = 40  # machines. A plain server of this size has room for about 32 of them.
# As the control nodes say it when a node applies the cluster's changes in another way than they do.
APART = "with another build than this one"


def on(n, command, timeout=120):
    return Rig(n).call("ssh", command, timeout=timeout)


def lay(n, name, file):
    """A file of this computer, in the server's folder /root/mixed."""
    with file.open("rb") as f:
        subprocess.run(["bash", Rig(n).script, "ssh", str(n), f"umask 077; mkdir -p mixed; cat > mixed/{name}"], stdin=f,
                       check=True, timeout=300, capture_output=True)


def until(what, probe, seconds=180):
    end = time.monotonic() + seconds
    while True:
        try:
            if said := probe():
                return said
        except (RuntimeError, ValueError, subprocess.SubprocessError):
            pass  # A server that starts gives no answer yet.
        if time.monotonic() > end:
            raise TimeoutError(what)
        time.sleep(1)


def all_there():
    said = json.loads(on(DESK, "timeout 6 vx node list --json", timeout=15))
    alive = {row["name"] for row in said["members"] if row["health"] == "alive" and row["membership"] == "serving"}
    return said.get("leader") and set(WORKERS) <= alive


def controls(kind):
    """One after the other, so that two of the three always agree."""
    for n in SERVERS:
        on(n, f"install -m 755 mixed/{kind}-virtax-control /usr/local/bin/virtax-control && systemctl restart virtax-control")
        time.sleep(5)
        until(f"the cluster after the control node on server {n - 59}", all_there)


def plain_server():
    on(PLAIN, """set -e
systemctl stop virtax-worker
install -m 755 mixed/published-virtax-worker /usr/local/bin/virtax-worker
install -m 755 mixed/published-virtax-vmm /usr/local/bin/virtax-vmm
dpkg --install --force-downgrade mixed/module.deb > mixed/module.txt 2>&1
bash /root/raise/tree/raise/install/remove.sh > mixed/remove.txt 2>&1""", timeout=900)
    boot = on(PLAIN, "cat /proc/sys/kernel/random/boot_id")
    try:
        on(PLAIN, "systemctl reboot")
    except RuntimeError:
        pass  # The connection ends with the server.
    until("server 3 after its restart", lambda: on(PLAIN, "cat /proc/sys/kernel/random/boot_id", timeout=15) != boot, 400)
    until("the cluster with a plain server 3", all_there, 300)


def server(name):
    """What virtax says of this worker, and what the server says itself."""
    node = json.loads(on(DESK, f"timeout 6 vx node get {name} --json", timeout=15))
    own = on(WORKERS[name], "awk '/^MemTotal:|^MemAvailable:/ {print $2}' /proc/meminfo; "
                            "if [ -x /usr/local/sbin/raise ]; then raise status --json | jq -c .region; fi").splitlines()
    region = json.loads(own[2]) if len(own) > 2 else None
    return dict(total=node["memoryTotal"], in_use=node.get("memoryInUse") or 0, given=node.get("memoryGiven") or 0,
                overcommit=node.get("overcommit"), linux=int(own[0]) * 1024, linux_free=int(own[1]) * 1024,
                region_left=region and region["left"])


def machine(base, net):
    """Its name, or none when there was no room for a minute."""
    said = on(DESK, f"""disk=$(vx disk copy {base} --json | jq -er .id) && timeout 60 vx disk wait $disk > /dev/null || exit 1
end=$((SECONDS + 60))
while :; do
  code=0
  timeout 100 vx machine create $disk --cpus 1 --memory {EACH}M --net eth0={net} --wait --json -- sleep infinity > said 2> why ||
    code=$?
  [ $code != 0 ] || {{ jq -er .id said; exit; }}
  [ $code = 5 ] || {{ cat why >&2; exit 1; }}
  [ $SECONDS -lt $end ] || {{ vx disk remove $disk > /dev/null; exit 0; }}
  sleep 5
done""", timeout=400).strip()
    return said or None


def ask(kind):
    time.sleep(25)  # Two reports of each worker.
    empty = {name: server(name) for name in WORKERS}
    base, net = on(DESK, "cat python.disk").strip(), json.loads(on(DESK, "vx network create --json"))["id"]
    made = []
    while len(made) < MOST and (one := machine(base, net)):
        made.append(one)
    time.sleep(25)
    full = {name: server(name) for name in WORKERS}
    rows = {row["id"]: row for row in json.loads(on(DESK, "vx machine list --json"))["machines"]}
    count = {name: sum(rows[one]["on"] == name for one in made) for name in WORKERS}
    silent = [one for one in made
              if on(DESK, f"timeout 20 vx machine exec {one} -- true > /dev/null 2>&1 && echo yes || echo no").strip() != "yes"]
    # ignored: grep ends with 1 when it counted no line, and the number is read
    apart = {str(n - 59): int(on(n, f"journalctl -b -u virtax-control -o cat --no-pager | grep -c '{APART}' || true"))
             for n in SERVERS}
    for one in made:
        on(DESK, f"vx machine stop {one} --force --wait > /dev/null; vx machine remove {one} --disks boot > /dev/null")
    on(DESK, f"vx network remove {net} > /dev/null")
    row = dict(kind=kind, empty=empty, full=full, machines=count, silent=len(silent), apart=apart)
    row["wrong"] = wrong(row)
    return row


def wrong(row):
    """What is not as it has to be, in words."""
    found = []
    if row["silent"]:
        found.append(f"{row['silent']} machines do not answer")
    if any(row["apart"].values()):
        found.append("a control node says that a node applies the changes in another way")
    for name, now in row["empty"].items():
        then, count = row["full"][name], row["machines"][name]
        if now["region_left"] is None:
            if now["total"] != now["linux"] or now["overcommit"] != 2:
                found.append(f"{name} is a plain server and is shown as something else")
            continue
        # A little of the region is taken before any machine is there.
        if not 0 <= now["total"] - now["region_left"] <= 64 * MIB or then["total"] != now["total"]:
            found.append(f"{name}: its memory is not shown as its region")
        if now["overcommit"] != 1:
            found.append(f"{name}: its region is not promised once")
        if count * EACH * MIB > now["total"]:
            found.append(f"{name} got more machines than its region has room for")
        if (count + 1) * EACH * MIB <= now["total"] and then["linux_free"] > 512 * MIB:
            found.append(f"{name} has room for one more machine and did not get it")
    if not sum(row["machines"].values()) < MOST:
        found.append("virtax had room to the end, so nothing is known of a full server")
    return found


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    out, ours, published = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir()
    release, = published.glob("releases/*")
    with tarfile.open(release / "virtax-server-linux-x86_64.tar.gz") as packed:
        for name in ("virtax-control", "virtax-worker", "virtax-vmm"):
            packed.extract(packed.getmember(f"./bin/{name}"), out / "published", filter="data")
    # From now on the servers are neither those of our release nor those of the published one.
    (Path(os.environ["AYW_STATE"]) / f"cluster-{os.environ['AYW_NET']}" / "prepared").write_text("changed by mixed.py\n")
    for n in SERVERS:
        lay(n, "ours-virtax-control", ours / "virtax-control")
        lay(n, "published-virtax-control", out / "published/bin/virtax-control")
    for name in ("virtax-worker", "virtax-vmm"):
        lay(PLAIN, f"published-{name}", out / "published/bin" / name)
    module, = release.glob("virtax-host-dkms_*_all.deb")
    lay(PLAIN, "module.deb", module)
    until("the cluster", all_there)
    prepare()
    bad = 0
    with searched_after(out):
        for kind, change in (("ours", None), ("controls", lambda: controls("published")), ("plain", plain_server),
                             ("back", lambda: controls("ours"))):
            if change:
                change()
            row = ask(kind)
            save(out / "mixed.jsonl", row)
            bad += bool(row["wrong"])
            print(kind, row["machines"], "; ".join(row["wrong"]) or "as it has to be", flush=True)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
