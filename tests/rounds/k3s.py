"""Crash a server under a small Kubernetes: K3s in two machines of it, as its makers publish it. Then ask Kubernetes itself.

`one` is server and agent, `two` is an agent. Postgres is a pod on `one` and Redis a pod on `two`, each with a Service in
front. From outside each is reached by way of the other node, so a session needs both machines and the network between
their pods. The clients and their questions are those of stock.py: a transaction that is open over the crash, and a counter
that is in the memory of a pod alone. What Postgres commits is on the disk of its node.

Kubernetes is asked before the crash, as soon as the clients have their answers after it, and once more when more time has
gone by than it gives a silent node. How long that is stands in settings.json, by the configuration that runs. It is asked
for the leases too, with which each node says every few seconds that it is there. Two requests stay open all the time, in
which it tells of each change of a node or a pod. All that it says is kept whole: kube.jsonl, watch-nodes.jsonl and
watch-pods.jsonl. said.json is what is different at the end. With --takeover the server holds a second Linux of ours, and
nothing else differs between the two kinds."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import threading
import time

from faults import catalog, new_seeds, schedule
from run import locked_server
import stock
import stock_judge
from virtax import Rig, session, startup
from witness import clock, save

K3S = "docker.io/rancher/k3s:v1.37.4-k3s1@sha256:df13d70f3ae9f8b4fc60516ef6c78d6f7da7367e41016611ed9a7f2e9b804f9a"
SILENT = 75  # seconds to wait after the first answers: longer than Kubernetes waits for a silent node.
OLD = 60  # seconds that what is written gets before the clients begin. Linux on the server needs about 35, as Ubuntu sets it.
BACK = 400  # seconds for K3s and its pods to be there again after a start from their disks
# Kubernetes keeps its pods in cgroups, and nothing has mounted them here.
START = "mount -t cgroup2 cgroup2 /sys/fs/cgroup && exec k3s "
SERVER = ("server --node-name one --flannel-iface eth0 --disable-helm-controller "
          "--disable traefik,servicelb,metrics-server,local-storage")
NO_POLICIES = " --disable-network-policy"
ASKED = "nodes", "pods", "events", "leases"
PODS = {"postgres": ("one", 5432, 30432), "redis": ("two", 6379, 30379)}


def parts(name):
    """A Deployment and its Service. Kubernetes may start the pod on the other node when its own is gone."""
    node, port, outside = PODS[name]
    alive = dict(exec=dict(command=["redis-cli", "ping"] if name == "redis" else ["pg_isready", "-U", "postgres"]))
    container = dict(name=name, image=stock.IMAGES[name], ports=[dict(containerPort=port)],
                     readinessProbe=alive, livenessProbe=alive)
    volumes = []
    if name == "redis":  # Without a file on the disk, so what it has is in its memory alone.
        container["args"] = ["redis-server", "--save", "", "--appendonly", "no"]
    else:
        container["env"] = [dict(name="POSTGRES_HOST_AUTH_METHOD", value="trust")]
        # On the disk of its node. A container that Kubernetes starts again has an empty folder of its own.
        container["volumeMounts"] = [dict(name="data", mountPath="/var/lib/postgresql/data")]
        volumes = [dict(name="data", hostPath=dict(path="/var/lib/postgres", type="DirectoryOrCreate"))]
    wish = dict(weight=100, preference=dict(matchExpressions=[
        dict(key="kubernetes.io/hostname", operator="In", values=[node])]))
    spec = dict(containers=[container], volumes=volumes,
                affinity=dict(nodeAffinity=dict(preferredDuringSchedulingIgnoredDuringExecution=[wish])))
    label = dict(app=name)
    return [dict(apiVersion="apps/v1", kind="Deployment", metadata=dict(name=name),
                 spec=dict(replicas=1, selector=dict(matchLabels=label),
                           template=dict(metadata=dict(labels=label), spec=spec))),
            dict(apiVersion="v1", kind="Service", metadata=dict(name=name),
                 spec=dict(type="NodePort", selector=label, ports=[dict(port=port, nodePort=outside)]))]


def grace(settings):
    """For how many seconds Kubernetes waits for a silent node. K3s is one program, and each part of it answers for all."""
    waits = settings["controller"]["kubecontrollermanager.config.k8s.io"]["NodeLifecycleController"]
    return seconds(waits["NodeMonitorGracePeriod"])


def seconds(said):
    """What Go writes for a length of time, as 50s or 1m20s."""
    found = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", said)
    hours, minutes, rest = (int(n or 0) for n in found.groups())
    return 3600 * hours + 60 * minutes + rest


def ready(item):
    return any(c["type"] == "Ready" and c["status"] == "True" for c in item["status"].get("conditions", []))


def short(what, item):
    """What must not change of a node or a pod. The time of the last heartbeat changes by itself."""
    said = {c["type"]: [c["status"], c.get("lastTransitionTime")] for c in item["status"].get("conditions", [])}
    if what == "nodes":
        return said | dict(boot=item["status"]["nodeInfo"]["bootID"], taints=[t["key"] for t in item["spec"].get("taints", [])])
    said |= dict(node=item["spec"].get("nodeName"), phase=item["status"].get("phase"), started=item["status"].get("startTime"),
                 deleted=item["metadata"].get("deletionTimestamp"))
    for c in item["status"].get("containerStatuses", []):
        said[c["name"]] = [c.get("containerID"), c["ready"], c["restartCount"], c["state"]]
    return said


@contextmanager
def fetching(rig, folder):
    """A machine of a virtual server reaches this computer and nothing behind it. Its server does. So K3s fetches its images
    through a connection of ssh to the server. That one ends with the crash, and by then all images are on the disks."""
    info = dict(line.split("=", 1) for line in rig.call("show").splitlines())
    at = info["address"].rsplit(".", 1)[0] + ".1:1080"
    with subprocess.Popen(["ssh", "-N", "-D", at, "-i", folder.parent / "key", "-o", "BatchMode=yes",
                           "-o", "ExitOnForwardFailure=yes", "-o", f"UserKnownHostsFile={folder / 'known_hosts'}",
                           "root@" + info["address"]], stdin=subprocess.DEVNULL) as ssh:
        try:
            yield "socks5://" + at
        finally:
            ssh.kill()


class Cluster(stock.Databases):
    def __init__(self, private, by=""):
        self.config, self.token, self.machines, self.by = Path(private) / "config", secrets.token_hex(16), {}, by

    def begin(self, rig, owner, policies):
        disk = rig.make(owner, "disk", "from-image", K3S)["id"]
        rig.vx("disk", "wait", disk, timeout=300)
        disks = dict(one=disk, two=rig.make(owner, "disk", "copy", disk)["id"])
        net = rig.make(owner, "network", "create")["id"]
        if rig.callers():
            raise ValueError("this is for a virtual server: on a real one these ports would be open to others")

        def start(name, words, *size):
            rig.vx("disk", "wait", disks[name], timeout=300)
            self.machines[name] = rig.make(
                owner, "machine", "create", disks[name], "--name", owner.run + "-" + name, *size, "--net", "eth0=" + net,
                "--env", "K3S_TOKEN=" + self.token, "--env", "CONTAINERD_HTTPS_PROXY=" + self.by,
                "--command", "/bin/sh", "--wait", command=("--", "-c", START + words))["id"]

        def port(name, number):
            row = rig.make(owner, "port", "allocate", "ports", "tcp", "--to", f"{self.machines[name]}:eth0:{number}")
            return [str(row["address"]), str(row["port"])]

        def login():
            said = rig.vx("machine", "exec", self.machines["one"], "--", "cat", "/etc/rancher/k3s/k3s.yaml")
            made, n = re.subn(r"(?m)^( *)server: .*$", rf"\1server: https://{api}\n\1tls-server-name: localhost", said)
            if n != 1:
                raise ValueError("no login of K3s")
            self.config.touch(0o600)
            self.config.write_text(made)

        start("one", SERVER + NO_POLICIES * (not policies), "--cpus", "2", "--memory", "1536M")
        api = ":".join(port("one", 6443))
        wait(login)
        wait(lambda: self.nodes_ready("one"))
        node = json.loads(self.kubectl("get", "node", "one", "-o", "json"))
        inside, = [a["address"] for a in node["status"]["addresses"] if a["type"] == "InternalIP"]
        start("two", f"agent --node-name two --flannel-iface eth0 --server https://{inside}:6443",
              "--cpus", "1", "--memory", "768M")
        wait(lambda: self.nodes_ready("one", "two"))
        self.kubectl("apply", "-f", "-", given=json.dumps(dict(
            apiVersion="v1", kind="List", items=[part for name in PODS for part in parts(name)])))
        wait(self.pods_ready)
        # By way of the other node.
        self.postgres, self.redis = port("two", PODS["postgres"][2]), port("one", PODS["redis"][2])
        self.ready()
        if (self.cli("CONFIG", "GET", "appendonly").splitlines() != ["appendonly", "no"]
                or self.cli("CONFIG", "GET", "save") != "save"
                or self.sql("show fsync") != "on" or self.sql("show synchronous_commit") != "on"):
            raise ValueError("a setting of Redis or Postgres")
        # K3s has unpacked its images and written its keys within the last minute, and Linux writes such files to the disk
        # when it finds the time, the one in the machine and the one of the server. After a crash so soon a start from the
        # disks finds many of them empty, and K3s does not get up from that. In machines that have run for longer they are on
        # the disks, so here they are too before anything crashes. The row tells of what was committed that long before.
        self.write_old()
        for machine in self.machines.values():
            rig.vx("machine", "exec", machine, "--", "sync", timeout=120)
        time.sleep(OLD)

    def write_old(self):
        if self.sql("CREATE TABLE old (n int); INSERT INTO old VALUES (1) RETURNING n") != "1":
            raise ValueError("the old row was not written")

    def ask_old(self):
        """To `sql` an empty answer is none. Both questions have one that is not empty, whatever has become of the row."""
        there = self.sql("SELECT to_regclass('old') IS NOT NULL")
        return dict(table=there, rows=self.sql("SELECT count(*) FROM old") if there == "t" else None)

    def told(self, root):
        """Does a file hold the token with which a server can join this Kubernetes?"""
        found = [path for path in root.rglob("*") if path.is_file() and self.token.encode() in path.read_bytes()]
        if found:
            print(root, "holds the token of its Kubernetes. Keep this folder private.", flush=True)
        return found

    def ready(self, seconds=BACK):
        super().ready(max(seconds, BACK))

    def command(self, tool):
        return ["kubectl", "--kubeconfig", str(self.config)] if tool == "kubectl" else super().command(tool)

    def kubectl(self, *words, given=None):
        result = subprocess.run([*self.command("kubectl"), "--request-timeout=20s", *words], input=given,
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise RuntimeError(f"kubectl {words[0]} exited {result.returncode}")
        return result.stdout

    def all(self, what):
        return json.loads(self.kubectl("get", what, "-A", "-o", "json"))["items"]

    def settings(self, rig):
        """The configuration that runs: of what waits for a silent node, and of what reports for each node."""
        waits = rig.vx("machine", "exec", self.machines["one"], "--", "kubectl", "--server=https://127.0.0.1:10257",
                       "--insecure-skip-tls-verify", "get", "--raw", "/configz")
        found = dict(controller=json.loads(waits), **{
            node: json.loads(self.kubectl("get", "--raw", f"/api/v1/nodes/{node}/proxy/configz")) for node in ("one", "two")})
        if grace(found) >= SILENT:
            raise ValueError("Kubernetes would wait longer for a silent node than this does")
        return found

    def nodes_ready(self, *names):
        return sorted(n["metadata"]["name"] for n in self.all("nodes") if ready(n)) == sorted(names)

    def pods_ready(self):
        """Each pod is ready, and each of ours is on its own node."""
        pods = self.all("pods")
        nodes = {p["metadata"]["labels"].get("app"): p["spec"].get("nodeName") for p in pods}
        return len(pods) == 1 + len(PODS) and all(map(ready, pods)) and all(nodes.get(name) == PODS[name][0] for name in PODS)


def wait(done, seconds=300):
    """Until this raises nothing and is not False."""
    end = time.monotonic() + seconds
    while True:
        try:
            if done() is not False:
                return
            why = "not yet"
        except (*stock.LOST, ValueError, KeyError) as e:
            why = f"{type(e).__name__} {e}" if isinstance(e, (RuntimeError, ValueError)) else type(e).__name__
        if time.monotonic() > end:
            raise TimeoutError("K3s: " + why)
        time.sleep(1)


class Watch:
    """One request to Kubernetes that stays open. It answers with a line for each change, and each is kept as it came."""

    def __init__(self, stack, cluster, folder, what):
        self.path = folder / f"watch-{what}.jsonl"
        self.child = stack.enter_context(subprocess.Popen(
            [*cluster.command("kubectl"), "get", "--raw", f"/api/v1/{what}?watch=1"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        self.thread = threading.Thread(target=self.read, daemon=True)
        stack.callback(self.close)
        self.thread.start()

    def read(self):
        for line in self.child.stdout:
            try:
                said = json.loads(line)
            except ValueError:  # The rest of a line that broke off.
                said = line
            save(self.path, dict(t_ns=clock(), said=said))
        save(self.path, dict(t_ns=clock(), ended=self.child.wait(), why=self.child.stderr.read()))

    def close(self):
        self.child.terminate()
        self.thread.join(timeout=10)


class Clients(stock.Clients):
    """The clients of stock.py, and beside them the questions to Kubernetes."""

    def __init__(self, stack, db, book, case):
        super().__init__(stack, db, book, case)
        self.stack, self.folder = stack, book.path.parent

    def look(self, when):
        for what in ASKED:
            sent = clock()
            try:
                said = dict(items=self.db.all(what))
            except (*stock.LOST, ValueError) as e:
                said = dict(ended=type(e).__name__)
            save(self.folder / "kube.jsonl", dict(when=when, what=what, sent_ns=sent, t_ns=clock(), **said))

    def before(self):
        self.look("before")
        self.watches = {what: Watch(self.stack, self.db, self.folder, what) for what in ("nodes", "pods")}
        super().before()

    def after(self):
        self.look("answered")
        try:
            super().after()
        finally:  # Whatever became of the sessions, Kubernetes is asked.
            time.sleep(SILENT)
            still = {what: watch.child.poll() is None for what, watch in self.watches.items()}
            self.look("later")
            save(self.folder / "said.json", dict(different(self.folder), watch_still_open=still), "x")
            sent = clock()
            try:
                old = self.db.ask_old()
            except stock.LOST as e:
                old = dict(ended=type(e).__name__)
            save(self.folder / "old.json", dict(old, sent_ns=sent, t_ns=clock()), "x")

    def start_again(self, rig, out):
        """Not here: Postgres is no machine of its own."""


def different(folder):
    """What Kubernetes says otherwise at the end than before the crash."""
    rows = [json.loads(line) for line in (folder / "kube.jsonl").read_text().splitlines()]
    found = {(row["when"], row["what"]): {item["metadata"]["uid"]: item for item in row["items"]} if "items" in row else None
             for row in rows}
    said = {}
    for what in "nodes", "pods":
        before, later = found["before", what], found["later", what]
        if before is None or later is None:
            said[what] = "no answer"
            continue
        said[what] = dict(before=len(before), as_before=0, gone=[before[u]["metadata"]["name"] for u in before if u not in later],
                          new=[later[u]["metadata"]["name"] for u in later if u not in before], changed={})
        for uid in before.keys() & later.keys():
            was, now = short(what, before[uid]), short(what, later[uid])
            changed = {key: [was.get(key), now.get(key)] for key in sorted(was.keys() | now.keys())
                       if was.get(key) != now.get(key)}
            said[what]["as_before"] += not changed
            if changed:
                said[what]["changed"][before[uid]["metadata"]["name"]] = changed
    old, new = found["before", "events"] or {}, found["later", "events"]
    said["new_events"] = "no answer" if new is None else [
        {key: e.get(key) for key in ("type", "reason", "message", "count", "firstTimestamp", "lastTimestamp")}
        | dict(about=f"{e['involvedObject']['kind']}/{e['involvedObject'].get('name')}")
        for uid, e in new.items() if e != old.get(uid)]
    return said


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--server", type=int, required=True)
    p.add_argument("--takeover", action="store_true", help="the server holds a second Linux of ours")
    p.add_argument("--policies", action="store_true", help="leave K3s's own controller of network policies on, and only "
                   "see whether everything starts. Nothing crashes")
    args = p.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,20}", args.run):
        p.error("run id")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    rig = Rig(args.server, os.getenv("AYW_SERVER"))
    rig.takeover = args.takeover
    trials = [t for t in schedule(catalog(), new_seeds(1), args.takeover) if t["case"] in ("live", "panic")]
    save(root / "cases.json", [] if args.policies else trials, "x")
    save(root / "images.json", dict(stock.IMAGES, k3s=K3S), "x")
    stock.Clients = Clients
    # Nothing here stops and starts Postgres in the usual way, so the judge of stock.py does not ask for that.
    stock_judge.CHECKS = tuple(check for check in stock_judge.CHECKS if check is not stock_judge.started_again)
    good, leaks = True, []
    with (tempfile.TemporaryDirectory() as private, locked_server(rig) as bound,
          fetching(rig, bound[0]) as by, session("k3s-" + args.run) as owner, rig.keys(bound[0]) as keys):
        db = Cluster(private, by)
        try:
            with startup():
                rig.create(owner)
                db.begin(rig, owner, args.policies)
        finally:  # What K3s wrote says why when it did not start, and its machines are gone after this.
            stock.logs(rig, db, root)
        if args.policies:
            save(root / "kube.json", {what: db.all(what) for what in ASKED}, "x")
            return stock.KEY if db.told(root) else 0
        save(root / "settings.json", db.settings(rig), "x")
        for trial in trials:
            good &= stock.exercise(rig, bound, db, root, trial, keys, leaks)
            if db.told(root) or leaks:
                leaks.append(root)
                break
    return stock.KEY if leaks else 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
