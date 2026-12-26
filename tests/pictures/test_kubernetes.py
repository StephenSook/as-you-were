"""Two small K3s rounds. Change one answer at a time and ask for both drawings again."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

import pytest

SPEC = importlib.util.spec_from_file_location("kubernetes", Path(__file__).with_name("kubernetes.py"))
k = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(k)
PLAIN, OURS = "1-plain", "1-ours"
BUILD = "abcdef01" * 5
AT = 1000
WITNESS = "1-panic/events.jsonl"
FOLDER = "1-panic-clients/"
KUBE, CLIENTS, OLD, TRIAL = (FOLDER + name for name in ("kube.jsonl", "clients.jsonl", "old.json", "trial.json"))


def item(name, **status):
    ready = dict(type="Ready", status="True", lastTransitionTime="2026-04-01T23:59:10Z")
    return dict(metadata=dict(uid=name + "-uid", name=name), spec={}, status=dict(conditions=[ready], **status))


def snapshot(when, ours, shift):
    new = when == "later" and not ours
    nodes, pods, leases = [], [], []
    for i, name in enumerate(("one", "two")):
        boot = f"{10 + i + shift + 2 * new:08x}-1234-1234-1234-123456789abc"
        nodes.append(item(name, nodeInfo=dict(bootID=boot)))
        leases.append(dict(metadata=dict(uid=name, name=name, namespace="kube-node-lease"),
                           spec=dict(holderIdentity=name, renewTime=f"2026-04-02T00:00:0{1 + int(when == 'later')}Z")))
    for i, role in enumerate(("postgres", "redis", "coredns")):
        start = f"2026-04-02T00:00:{11 + i + shift:02}Z" if new else f"2026-04-01T23:59:{10 + i + shift:02}Z"
        container = dict(name=role, containerID=f"containerd://{role}-{int(new)}", restartCount=int(new),
                         ready=True, state=dict(running=dict(startedAt=start)))
        pod = item(role + "-abc-def", containerStatuses=[container])
        pod["spec"]["nodeName"] = "two" if role == "redis" else "one"
        pods.append(pod)
    if when == "later":
        pods.reverse()
        nodes.reverse()
    return dict(nodes=nodes, pods=pods, events=[], leases=leases)


def kube(ours, shift):
    rows = []
    for when, t in (("before", 1), ("answered", 2000), ("later", 80_000_000_000)):
        for what, items in snapshot(when, ours, shift).items():
            reply = dict(ended="RuntimeError") if when == "answered" and not ours else dict(items=items)
            rows.append(dict(when=when, what=what, sent_ns=t, t_ns=t + 1, **reply))
            t += 2
    return rows


def clients(ours, shift):
    rows = []

    def ask(t, client, what, asked, said):
        answer = dict(ended=said) if isinstance(said, str) else dict(said=said)
        rows.append(dict(client=client, what=what, asked=asked, sent_ns=t - 2, t_ns=t, **answer))

    for i, client in enumerate(("psql", "redis-cli")):
        socket = dict(socket=20 + i, state=1, port=7000 + i, to_port=8000 + i)
        for when, t in (("before", 200), ("after", 1600)):
            found = [socket.copy()] if ours or when == "before" else []
            rows.append(dict(client=client, what="connection", when=when, found=found, t_ns=t))
    for t in ([220, 1610] if ours else [220]):
        ask(t, "redis-cli", "id", "CLIENT ID", ["54"])
        ask(t + 5, "redis-cli", "name", "CLIENT GETNAME", ["panic"])
    for n in (1, 2):
        ask(100 + 10 * n, "psql", "write", f"INSERT INTO panic.writes VALUES ({n});", ["INSERT 0 1"])
    ask(250, "psql", "begin", "BEGIN;", ["BEGIN"])
    ask(300, "psql", "row", "INSERT INTO panic.writes VALUES (0);", ["INSERT 0 1"])
    who = "SELECT pg_backend_pid(), pg_current_xact_id(), pg_postmaster_start_time(), clock_timestamp();"
    for t in [400, 800, 1100, 1700] if ours else [400, 800, 1100]:
        cells = f" 51 | {400 + shift + ours} | 2026-04-01 23:58:10+00 | 2026-04-01 23:59:55+00"
        ask(t, "psql", "who", who, [who[7:-1].replace("()", "").replace(",", " |"), "--+--+--+--", cells, "(1 row)"])
    total = 4 + shift + ours
    for n in range(1, total + 1):
        ask(1150 - 100 * (total - n), "redis-cli", "count", "INCR panic-count", [str(n)])
    if ours:
        ask(1800, "psql", "commit", "COMMIT;", ["COMMIT"])
        sql = "SELECT coalesce(string_agg(n::text, ',' ORDER BY n), 'none') FROM panic.writes"
        ask(1900, "another psql", "writes", sql, ["0,1,2,3"])
    else:
        ask(1300, "psql", "who", who, "ConnectionError")
        ask(1400, "redis-cli", "count", "INCR panic-count", "TimeoutError")
    for table in ("writes", "bench"):
        ask(1850, "another psql", "table", f"SELECT to_regclass('panic.{table}') IS NOT NULL", ["t" if ours else "f"])
    ask(1950, "another redis-cli", "count", "GET panic-count", [str(total) if ours else ""])
    return sorted(rows, key=lambda r: r["t_ns"])


def rounds(shift=0):
    files = {"orders.jsonl": []}
    for i, name in enumerate((PLAIN, OURS)):
        ours = name == OURS
        event = str(i + 1) * 32
        rev = BUILD if ours else "3" * 40
        version = "vx 0.2.4" + ("+ayw." + rev[:12] if ours else "") + ", built from " + rev + "."
        trial = dict(run=name, case="panic", seed=78 + i, round=1)
        order = dict(trial, rig="qemu", event_id=event, virtax=version, build=rev if ours else None,
                     at="2026-04-01T18:59:55.800-05:00", commit="a" * 40, caller_pid=7, qemu_pid=8)
        files["orders.jsonl"].append(order)
        files[name + "/" + WITNESS] = [
            dict(step="dispatch", data=dict(event_id=event)),
            dict(step="panic", data=dict(event_id=event, asked_ns=AT, planted="sysrq",
                                         line="Kernel panic - not syncing: sysrq triggered crash"))]
        files[name + "/" + TRIAL] = [dict(trial, takeover=ours, key_scan="checked", expected="PASS" if ours else "FAIL")]
        files[name + "/" + KUBE] = kube(ours, shift + i)
        files[name + "/" + CLIENTS] = clients(ours, shift)
        files[name + "/" + OLD] = [dict(table="t", rows="1", sent_ns=81_000_000_000, t_ns=81_000_000_001)]
    return files


@pytest.fixture
def files():
    return rounds()


def draw(tmp_path, files, success=True):
    series = tmp_path / "results/k3s"
    for name, rows in files.items():
        path = series / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="ascii")
    out = tmp_path / "out"
    status = k.main([str(series), "--into", str(out), "--no-png"])
    if not success:
        assert status == 1 and not out.exists()
        return
    assert status == 0
    assert sorted(f.name for f in out.iterdir()) == ["kubernetes-narrow.svg", "kubernetes.svg"]
    return [ET.fromstring(p.read_text(encoding="ascii")) for p in sorted(out.iterdir())]


@pytest.fixture
def refused(tmp_path, capsys, files):
    def check(reason=""):
        draw(tmp_path, files, False)
        message = capsys.readouterr().out
        assert message.startswith("no picture: ") and message.strip() != "no picture:"
        assert reason in message
    return check


def words(svg):
    return " ".join(" ".join(e.text.split()) for e in svg.findall("{*}text"))


def test_values_change_with_the_files(tmp_path):
    for shift in (0, 3):
        files = rounds(shift)
        version = f"0.2.{4 + shift}"
        build = str(6 + shift) * 40
        for order in files["orders.jsonl"]:
            order["virtax"] = order["virtax"].replace("0.2.4", version).replace(BUILD, build).replace(BUILD[:12], build[:12])
            if order["build"]:
                order["build"] = build
            order["at"] = order["at"].replace("18:59:55", f"18:59:{55 + shift}")
        files["orders.jsonl"] += [dict(run="2-plain"), dict(run="2-ours")]
        narrow, wide = draw(tmp_path / str(shift), files)
        assert words(narrow) == words(wide)
        alt = wide.find("{*}desc").text
        assert alt == narrow.find("{*}desc").text
        assert len(re.split(r"\. +", alt)) == 3
        plain, ours = words(wide).split("with As You Were")
        assert f"virtax v{version} alone" in plain and "Kubernetes mended itself" in plain
        assert "about 17 s" in plain and "about 17 s" in alt
        assert f"Redis counter {2+shift} -> gone" in plain and f"Timed out after {4+shift}" in plain
        assert f"Redis counter {3+shift} -> {5+shift}" in ours and "Same session answered COMMIT" in ours
        assert "Connection and transaction lost" in plain and "Counter gone" in plain
        assert f"build {build[:12]}" in ours and "1-ours on 2026-04-01" in ours and "1-plain on 2026-04-01" in ours
        for i, block in enumerate((plain, ours)):
            tx = 400 + shift + i
            assert f"transaction {tx} open -> {'committed' if i else 'gone'}" in block and f"transaction {tx} open to" in alt
            assert "A minute before clients began present" in block
            assert "Seconds before the crash " + ("present" if i else "gone") in block
            for j, node in enumerate(("one", "two")):
                boot = 10 + shift + i + j
                assert f"{node} {boot:08x} -> {boot + (0 if i else 2):08x}" in block
                assert f"{boot:08x}" in alt
            for j, role in enumerate(("postgres", "redis", "coredns")):
                first = f"23:59:{10+shift+i+j}"
                last = first if i else f"00:00:{11+shift+j}"
                assert f"{role} 0 -> {1-i} {first} -> {last}" in block
                assert f"{first} to {last}" in alt


def test_two_clocks(tmp_path, files):
    files["orders.jsonl"][0]["at"] = "2026-04-02T00:00:01Z"
    files[OURS + "/" + WITNESS][1]["data"]["asked_ns"] = 900
    for svg in draw(tmp_path, files):
        assert "about 12 s" in words(svg) and "1-plain on 2026-04-02" in words(svg)
        assert "Redis counter 2 -> 5" in words(svg).split("with As You Were")[1]


@pytest.mark.parametrize("side", [OURS, PLAIN])
@pytest.mark.parametrize("table, rows", [("t", "0"), ("f", None)])
def test_old_row_absent_on_either_side(tmp_path, files, side, table, rows):
    files[side + "/" + OLD][0].update(table=table, rows=rows)
    for svg in draw(tmp_path, files):
        blocks = words(svg).split("with As You Were")
        assert "A minute before clients began gone" in blocks[side == OURS]
        assert "A minute before clients began present" in blocks[side != OURS]
        assert "before clients began gone" in svg.find("{*}desc").text


def test_no_answer_at_all_after_the_order(tmp_path, files):
    files[PLAIN + "/" + WITNESS][1]["data"]["asked_ns"] = 1200
    for svg in draw(tmp_path, files):
        assert "Redis counter 4 -> gone" in words(svg)


def test_how_each_session_ended(tmp_path, files):
    rows = files[PLAIN + "/" + CLIENTS]
    answers(rows, "psql", "who")[-1]["ended"] = "TimeoutError"
    answers(rows, "redis-cli", "count")[-1]["ended"] = "ConnectionError"
    for svg in draw(tmp_path, files):
        assert "Lost connection after 4. Counter gone." in words(svg)
        assert "Timed out. Transaction lost." in words(svg)


def test_first_order_even_when_names_sort_another_way(tmp_path, files):
    for order in files["orders.jsonl"]:
        old = order["run"]
        new = old.replace("1-", "7-")
        order["run"] = new
        for path in list(files):
            if path.startswith(old):
                files[path.replace(old, new)] = files.pop(path)
        files[new + "/" + TRIAL][0]["run"] = new
    files["orders.jsonl"] += [dict(run=PLAIN), dict(run=OURS)]
    for svg in draw(tmp_path, files):
        assert "7-plain" in words(svg) and "7-ours" in words(svg)


@pytest.mark.parametrize("name", list(rounds()))
def test_missing_file(files, refused, name):
    del files[name]
    refused(Path(name).name)


@pytest.mark.parametrize("field", ["case", "round", "run", "at", "event_id", "build", "virtax", "rig", "seed"])
def test_missing_field(files, refused, field):
    del files["orders.jsonl"][0][field]
    refused()


@pytest.mark.parametrize("side", [PLAIN, OURS])
@pytest.mark.parametrize("field", [
    "asked_ns", "takeover", "items", "bootID", "restartCount", "containerID", "rows", "table", "found", "said", "socket"
])
def test_missing_evidence(files, refused, side, field):
    def records(path):
        return files[side + "/" + path]

    nodes, pods = records(KUBE)[8:10]
    who = answers(records(CLIENTS), "psql", "who")[0]
    link = answers(records(CLIENTS), "redis-cli", "connection")[0]
    container = pods["items"][0]["status"]["containerStatuses"][0]
    places = dict(asked_ns=records(WITNESS)[1]["data"], takeover=records(TRIAL)[0], items=nodes,
                  bootID=nodes["items"][0]["status"]["nodeInfo"], restartCount=container, containerID=container,
                  rows=records(OLD)[0], table=records(OLD)[0], found=link, said=who, socket=link["found"][0])
    del places[field][field]
    refused()


@pytest.mark.parametrize("fault, reason", [
    ("no plain", "names no plain"), ("no ours", "names no ours"), ("bad name", "bad round name"),
    ("duplicate", "two orders"), ("wrong rig", "virtual server"), ("bad version", "clear version"),
    ("other build", "another build"), ("plain build", "not virtax alone"), ("other version", "different versions"),
    ("time zone", "invalid record"), ("trial", "match its order"), ("event", "events.jsonl"),
    ("dispatch", "events.jsonl"), ("panic", "sysrq panic"), ("outside", "kube.jsonl"),
])
def test_order(files, refused, fault, reason):
    orders = files["orders.jsonl"]
    plain, ours = orders
    events = files[PLAIN + "/" + WITNESS]
    if fault == "no plain":
        orders.remove(plain)
    elif fault == "no ours":
        orders.remove(ours)
    elif fault == "bad name":
        plain["run"] = "x-plain"
    elif fault == "duplicate":
        orders.append(ours)
    elif fault == "wrong rig":
        plain["rig"] = "metal"
    elif fault == "bad version":
        plain["virtax"] = "unknown"
    elif fault == "other build":
        ours["build"] = "4" * 40
    elif fault == "plain build":
        plain["build"] = BUILD
    elif fault == "other version":
        plain["virtax"] = plain["virtax"].replace("0.2", "0.3")
    elif fault == "time zone":
        ours["at"] = ours["at"][:-6]
    elif fault == "trial":
        files[OURS + "/" + TRIAL][0]["takeover"] = False
    elif fault == "event":
        plain["event_id"] = "5" * 32
    elif fault == "dispatch":
        events[0]["data"]["event_id"] = "6" * 32
    elif fault == "panic":
        events[1]["data"]["line"] = "no crash"
    elif fault == "outside":
        events[1]["data"]["asked_ns"] = 0
    refused(reason)


@pytest.mark.parametrize("change", [
    dict(table="unknown"), dict(rows="2"), dict(table="f"), dict(sent_ns=82_000_000_000), dict(ended="TimeoutError")
])
def test_bad_old_row(files, refused, change):
    old = files[PLAIN + "/" + OLD][0]
    if "ended" in change:
        old.clear()
    old.update(change)
    refused("old.json")


@pytest.mark.parametrize("fault, reason", [
    ("no leases", "kube.jsonl"), ("partial leases", "kube.jsonl"), ("silent", "renew"),
    ("too soon", "too soon"), ("no answer", "no answer"), ("middle", "first look"),
    ("transition", "judge disagrees"), ("wrong nodes", "expected nodes"), ("wrong pods", "expected Postgres"),
])
def test_looks(files, refused, fault, reason):
    rows = files[OURS + "/" + KUBE]
    if fault == "no leases":
        rows[:] = [r for r in rows if r["what"] != "leases"]
    elif fault == "partial leases":
        rows.pop()
    elif fault == "silent":
        rows[-1]["items"][0]["spec"] = rows[7]["items"][0]["spec"]
    elif fault == "too soon":
        rows[8]["sent_ns"] = 3000
    elif fault == "no answer":
        rows[6].pop("items")
        rows[6]["ended"] = "RuntimeError"
    elif fault == "middle":
        rows[4]["items"][0]["status"]["nodeInfo"]["bootID"] = "00000000"
    elif fault == "transition":
        rows[8]["items"][0]["status"]["conditions"][0]["lastTransitionTime"] = "2026-04-02T00:00:00Z"
    elif fault == "wrong nodes":
        for r in files[PLAIN + "/" + KUBE]:
            if r["what"] == "nodes":
                for item in r.get("items", []):
                    if item["metadata"]["name"] == "one":
                        item["metadata"]["name"] = "three"
    elif fault == "wrong pods":
        for r in rows:
            if r["what"] == "pods":
                for item in r["items"]:
                    if item["metadata"]["name"].startswith("redis-"):
                        item["metadata"]["name"] = "other-pod"
                        item["status"]["containerStatuses"][0]["name"] = "other"
    refused(reason)


@pytest.mark.parametrize("side", [OURS, PLAIN])
@pytest.mark.parametrize("fault, reason", [
    ("uid", "another set"), ("name", "changed its name"), ("not ready", "not Ready"), ("bad boot", "bad bootID"),
    ("boot", "bootID tells"), ("node", "changed nodes"), ("extra", "container name"), ("id", "containerID tells"),
    ("before", "restarts"), ("after", "restarts"), ("start", "start times"), ("missing", "startedAt"),
])
def test_cluster(files, refused, side, fault, reason):
    rows = files[side + "/" + KUBE]
    node = rows[8]["items"][0]
    pod = rows[9]["items"][0]
    container = pod["status"]["containerStatuses"][0]
    old = rows[1]["items"][-1]["status"]["containerStatuses"][0]
    if fault == "uid":
        node["metadata"]["uid"] = "other"
    elif fault == "name":
        pod["metadata"]["name"] += "x"
    elif fault == "not ready":
        node["status"]["conditions"][0]["status"] = "False"
    elif fault == "bad boot":
        node["status"]["nodeInfo"]["bootID"] = "one"
    elif fault == "boot":
        boot = rows[0]["items"][-1]["status"]["nodeInfo"]["bootID"]
        node["status"]["nodeInfo"]["bootID"] = boot + ("f" if side == OURS else "")
    elif fault == "node":
        pod["spec"]["nodeName"] = "two"
    elif fault == "extra":
        pod["status"]["containerStatuses"].append(dict(container, name="other"))
    elif fault == "id":
        container["containerID"] = old["containerID"] + ("x" if side == OURS else "")
    elif fault == "before":
        old["restartCount"] = 1
    elif fault == "after":
        container["restartCount"] = 1 if side == OURS else 0
    elif fault == "start":
        container["state"]["running"]["startedAt"] = "2026-04-01T23:59:45Z"
    elif fault == "missing":
        del container["state"]["running"]["startedAt"]
    refused(reason)


def answers(rows, client, what):
    return [r for r in rows if r["client"] == client and r["what"] == what]


@pytest.mark.parametrize("client, what", [("psql", "who"), ("redis-cli", "count")])
@pytest.mark.parametrize("side", [OURS, PLAIN])
@pytest.mark.parametrize("fault, reason", [
    ("before", "no open"), ("after", "connection tells"), ("clock", "do not span"), ("ended", "did not end"),
    ("reversed", "before it was asked"), ("order", "no clear answer"),
])
def test_connection(files, refused, client, what, side, fault, reason):
    rows = files[side + "/" + CLIENTS]
    before, after = answers(rows, client, "connection")
    replies = answers(rows, client, what)
    if fault == "before":
        before["found"][0]["state"] = 7
    elif fault == "after":
        after["found"] = [] if side == OURS else before["found"]
    elif fault == "clock":
        before["t_ns"] = AT + 1
    elif fault == "ended":
        if side == OURS:
            replies[-1]["ended"] = "TimeoutError"
        else:
            rows.remove(replies[-1])
    elif fault == "reversed":
        replies[0]["sent_ns"] = replies[0]["t_ns"] + 1
    elif fault == "order":
        replies[0]["t_ns"] = replies[1]["t_ns"] + 1
    refused(reason)


@pytest.mark.parametrize("client, what", [("psql", "who"), ("redis-cli", "count")])
@pytest.mark.parametrize("fault, reason", [("early", "break off"), ("reason", "ended with"), ("both", "break off")])
def test_end(files, refused, client, what, fault, reason):
    last = answers(files[PLAIN + "/" + CLIENTS], client, what)[-1]
    if fault == "early":
        last.update(sent_ns=900, t_ns=901)
    elif fault == "reason":
        last["ended"] = "unknown"
    elif fault == "both":
        last["said"] = ["answer"]
    refused(reason)


@pytest.mark.parametrize("side", [OURS, PLAIN])
@pytest.mark.parametrize("fault, reason", [
    ("skipped", "next number"), ("id", "client id"), ("name", "client name"), ("new", "another Redis count"),
    ("no begin", "open transaction"), ("row", "open transaction"), ("bad who", "bad psql"),
    ("backend", "changed process"), ("tx", "changed process"), ("postmaster", "changed process"),
    ("no writes", "no recent"), ("insert", "not confirmed"), ("table", "table result"), ("duplicate", "answers for"),
    ("too long", "line is too long"),
])
def test_clients(files, refused, side, fault, reason):
    rows = files[side + "/" + CLIENTS]
    who = answers(rows, "psql", "who")
    if fault == "skipped":
        answers(rows, "redis-cli", "count")[2]["said"] = ["7"]
    elif fault in ("id", "name"):
        replies = answers(rows, "redis-cli", fault)
        if side == OURS:
            replies[-1]["said"] = ["another"]
        else:
            rows.append(replies[0])
    elif fault == "new":
        answers(rows, "another redis-cli", "count")[0]["said"] = ["4"]
    elif fault in ("no begin", "row"):
        answers(rows, "psql", fault.split()[-1])[0]["said"] = ["ERROR"]
    elif fault == "bad who":
        who[0]["said"][-1] = "(2 rows)"
    elif fault in ("backend", "tx", "postmaster"):
        cells = who[2]["said"][2].split("|")
        cells[("backend", "tx", "postmaster").index(fault)] = "876"
        who[2]["said"][2] = "|".join(cells)
    elif fault == "no writes":
        rows[:] = [r for r in rows if r["what"] != "write"]
    elif fault == "insert":
        answers(rows, "psql", "write")[0]["said"] = ["ERROR"]
    elif fault == "table":
        answers(rows, "another psql", "table")[0]["said"] = ["f" if side == OURS else "t"]
    elif fault == "duplicate":
        rows.append(answers(rows, "psql", "begin")[0])
    elif fault == "too long":
        for reply in who:
            if "said" in reply:
                reply["said"][2] = reply["said"][2].replace(" | 4", " | " + "4" * 20)
    refused(reason)


@pytest.mark.parametrize("fault, reason", [
    ("no reply", "no answer after"), ("last who", "socket check"), ("rollback", "did not commit"),
    ("early commit", "did not commit"), ("plain commit", "committed with"), ("lost rows", "committed rows"),
    ("read early", "read before"),
])
def test_after(files, refused, fault, reason):
    rows = files[OURS + "/" + CLIENTS]
    commit, = answers(rows, "psql", "commit")
    read, = answers(rows, "another psql", "writes")
    if fault == "no reply":
        for r in answers(rows, "redis-cli", "count"):
            r["t_ns"] -= 200
            r["sent_ns"] -= 200
    elif fault == "last who":
        rows.remove(answers(rows, "psql", "who")[-1])
    elif fault == "rollback":
        commit["said"] = ["ROLLBACK"]
    elif fault == "early commit":
        commit["sent_ns"] = AT - 1
    elif fault == "plain commit":
        files[PLAIN + "/" + CLIENTS].append(commit)
    elif fault == "lost rows":
        read["said"] = ["0,2,3"]
    elif fault == "read early":
        read["sent_ns"] = AT
    refused(reason)


def bounds(element):
    look, words = element.get("class"), element.text
    x, y = (float(element.get(key)) for key in ("x", "y"))
    sizes = {"head": 80, "head less": 74, "lead": 31, "name": 44, "note": 28, "small": 24, "mono": 22}
    override = re.search(r"font-size:(\d+)px", element.get("style", ""))
    size = int(override[1]) if override else sizes[look]
    if look == "mono":
        wide = size * k.draw.WIDE * len(words)
        assert wide == pytest.approx(float(element.get("textLength")))
    else:
        # Allow extra room for wide letters. Anybody is set at 72 percent width.
        wide = size * sum(0.32 if c in " iltfrI.,'" else 0.95 if c in "mwMW" else 0.61 for c in words)
        if look.startswith("head") or look == "name":
            wide *= 0.86
    if element.get("text-anchor") == "end":
        x -= wide
    return x, y - size * 0.82, x + wide, y + size * 0.2


def test_text_fits(tmp_path, files):
    for svg in draw(tmp_path, files):
        width, height = (int(svg.get(key)) for key in ("width", "height"))
        assert width in (720, 1600)
        marks, previous = [], []
        for rect in svg.findall("{*}rect"):
            x, y, w, h = (float(rect.get(key)) for key in ("x", "y", "width", "height"))
            assert 0 <= x < x + w <= width and 0 <= y < y + h <= height
            if rect.get("fill") in (k.draw.TEAL, k.draw.CORAL) and w > 6:
                marks.append((x, y, x + w, y + h))
        assert len(marks) == 4
        for e in svg.findall("{*}text"):
            assert all(" " <= c <= "~" for c in e.text)
            left, top, right, bottom = bounds(e)
            assert 0 <= left < right <= width and 0 <= top < bottom <= height, e.text
            for x, y, end, under in previous:
                assert right <= x or end <= left or under <= top or bottom <= y, e.text
            previous.append((left, top, right, bottom))
            if e.get("style") == "fill:" + k.draw.INK:
                x, y, end, under = marks.pop(0)
                assert x <= left and top >= y and end >= right and bottom <= under, e.text
        assert not marks


def test_the_pictures_are_those_that_the_rounds_give_today(tmp_path):
    root = Path(__file__).resolve().parents[2]
    there = root / "docs/pictures"
    assert k.main([str(root / "results/k3s"), "--into", str(tmp_path), "--no-png"]) == 0
    made = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert sorted(made) == ["kubernetes-narrow.svg", "kubernetes.svg"]
    for name, data in made.items():
        assert (there / name).read_bytes() == data, f"{name}: python3 tests/pictures/kubernetes.py results/k3s"
    digest = hashlib.sha256(made["kubernetes.svg"]).hexdigest()
    assert f"sha256 of the SVG: {digest}".encode() in (there / "kubernetes.png").read_bytes()
