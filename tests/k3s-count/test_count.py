"""Each change starts from its own copy. Never edit a recording in place."""

import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from count import count

# The recordings lie packed beside this file. Each run unpacks them into a folder of its own, which goes with it.
UNPACKED = TemporaryDirectory()
with tarfile.open(Path(__file__).with_name("rounds.tar.xz")) as packed:
    packed.extractall(UNPACKED.name, filter="data")
ROUNDS = Path(UNPACKED.name) / "rounds"


def read(path):
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def find(rows, **keys):
    matches = [r for r in rows if all(r.get(k) == v for k, v in keys.items())]
    assert len(matches) == 1, keys
    return matches[0]


def verdict(report):
    return report.splitlines()[-1]


def reject(folder, message):
    report = count(folder)
    assert verdict(report) == "NOT KNOWN", report
    assert message in report
    assert "invalid record (" not in report


@pytest.fixture
def copy():
    with TemporaryDirectory(dir=Path.cwd()) as root:
        yield shutil.copytree(ROUNDS / "a", Path(root) / "renamed")


def test_unchanged_copy(copy):
    result = count(copy)
    assert result.splitlines()[1:] == count(ROUNDS / "a").splitlines()[1:]
    assert verdict(result) == "WENT ON"
    assert "Download unknown" in result
    assert "Transaction survived=True, commit reply COMMIT" in result
    assert "Minute-old commit unknown" in result


@pytest.mark.parametrize(("what", "field", "value", "evidence"), [
    ("nodes", "bootID", "different", "boot changed"),
    ("pods", "uid", "different", "new pod"),
    ("pods", "containerID", "containerd://different", "new containerID"),
    ("pods", "restartCount", 1, "restartCount 0 -> 1 (+1)"),
    ("pods", "ready", False, "container continuity failed"),
])
def test_identity(copy, what, field, value, evidence):
    path = copy / "kube.jsonl"
    rows = read(path)
    item = find(rows, when="later", what=what)["items"][0]
    if what == "nodes":
        target = item["status"]["nodeInfo"]
    elif field == "uid":
        target = item["metadata"]
    else:
        target = item["status"]["containerStatuses"][0]
    assert target[field] != value
    target[field] = value
    write(path, rows)
    reject(copy, evidence)


def test_transient_restart(copy):
    path = copy / "kube.jsonl"
    rows = read(path)
    middle = find(rows, when="answered", what="pods")
    middle["items"][0]["status"]["containerStatuses"][0]["restartCount"] += 1
    write(path, rows)
    reject(copy, "0 -> 1 -> 0 (reset)")


def test_watch_ready_unknown(copy):
    path = copy / "watch-nodes.jsonl"
    rows = read(path)
    node = rows[0]["said"]["object"]
    find(node["status"]["conditions"], type="Ready")["status"] = "Unknown"
    write(path, rows)
    reject(copy, "not ready yes")


def test_not_ready_event(copy):
    path = copy / "kube.jsonl"
    rows = read(path)
    events = find(rows, when="later", what="events")["items"]
    next(e for e in events if e["reason"] == "NodeReady")["reason"] = "NodeNotReady"
    write(path, rows)
    reject(copy, "NodeNotReady events 0 -> 1")


@pytest.mark.parametrize(("field", "replacement", "message"), [
    ("socket", 123, "psql socket changed"),
    ("port", 456, "psql socket changed"),
    ("state", 8, "psql socket changed"),
])
def test_psql_connection(copy, field, replacement, message):
    path = copy / "clients.jsonl"
    rows = read(path)
    s = find(rows, client="psql", what="connection", when="after")["found"][0]
    assert s[field] != replacement
    s[field] = replacement
    write(path, rows)
    reject(copy, message)


@pytest.mark.parametrize(("client", "what", "change", "message"), [
    ("psql", "commit", "rollback", "commit reply ROLLBACK"),
    ("another psql", "hidden", "visible", "transaction or COMMIT not proved"),
    ("another psql", "writes", "missing", "missing or unexpected committed writes"),
    ("another psql", "bench", "missing", "missing or unexpected committed bench"),
    ("redis-cli", "count", "reset", "counter continuity failed"),
    ("another redis-cli", "count", "reset", "counter continuity failed"),
    ("another redis-cli", "server", "new run", "Redis identity changed"),
    ("curl", "ping", "short", "PING payload failed"),
    ("curl", "id", "changed", "PING payload failed"),
])
def test_client_reply(copy, client, what, change, message):
    path = copy / "clients.jsonl"
    rows = read(path)
    matching = [r for r in rows if r["client"] == client and r["what"] == what]
    asked = read(copy / "order.json")[0]["asked_ns"]
    post = [r for r in matching if r["sent_ns"] > asked]
    row = post[0] if change == "reset" else post[-1]
    said = row["said"]
    if change == "missing":
        values = said[0].split(",")
        values.remove("7")
        said[0] = ",".join(values)
    elif change == "short":
        assert said[0] == "$" + str(len(said[1]))
        said[1] = said[1][:-1]
    elif change == "new run":
        said[1] = "run_id:different"
    else:
        said[0] = {"reset": "0", "visible": "1", "rollback": "ROLLBACK", "changed": ":999"}[change]
    write(path, rows)
    reject(copy, message)


@pytest.mark.parametrize("kind", ["nodes", "pods"])
def test_watch_ended(copy, kind):
    path = copy / f"watch-{kind}.jsonl"
    rows = read(path)
    assert rows[-1]["ended"] == -15
    rows[-1]["ended"] = 1
    write(path, rows)
    reject(copy, kind + " watch broken")


@pytest.mark.parametrize("name", [
    "order.json", "kube.jsonl", "watch-nodes.jsonl", "watch-pods.jsonl",
    "psql.txt", "clients.jsonl", "one.log", "two.log",
])
def test_missing_file(copy, name):
    (copy / name).unlink()
    reject(copy, name + " missing")


@pytest.mark.parametrize("name", ["clients.jsonl", "watch-pods.jsonl", "kube.jsonl"])
def test_cut_off_line(copy, name):
    path = copy / name
    path.write_bytes(path.read_bytes()[:-5])
    reject(copy, "invalid or cut off")


@pytest.fixture
def modern(copy):
    """Add lease observations, settings and an old-row probe to a positive copy.

    There is no supplied ordered round with all these signals and continuity.
    Use the real control's lease values on the copy's query clock. The probe
    time and old row here are test data only.
    """
    path = copy / "kube.jsonl"
    rows = read(path)
    control = read(ROUNDS / "e" / "kube.jsonl")
    augmented = []
    for r in rows:
        augmented.append(r)
        if r["what"] == "events":
            lease = find(control, what="leases", when=r["when"])
            lease.update(sent_ns=r["t_ns"] + 1, t_ns=r["t_ns"] + 2)
            augmented.append(lease)
    write(path, augmented)
    shutil.copyfile(ROUNDS / "e" / "settings.json", copy / "settings.json")
    end = augmented[-1]["t_ns"]
    write(copy / "old.json", [dict(table="t", rows="1", sent_ns=end+1, t_ns=end+2)])
    result = count(copy)
    assert verdict(result) == "WENT ON", result
    assert "Minute-old commit present" in result
    return copy


@pytest.mark.parametrize(("change", "message"), [
    ("stalled", "no net advance"), ("backwards", "step back=True"), ("holder", "same=False")
])
def test_lease(modern, change, message):
    path = modern / "kube.jsonl"
    rows = read(path)
    specs = [next(i["spec"] for i in r["items"] if i["metadata"]["namespace"] == "kube-node-lease")
             for r in rows if r["what"] == "leases"]
    assert specs[0]["renewTime"] == specs[1]["renewTime"] != specs[2]["renewTime"]
    if change == "stalled":
        specs[-1]["renewTime"] = specs[0]["renewTime"]
    elif change == "backwards":
        specs[1]["renewTime"] = "2000-01-01T00:00:00Z"
    else:
        specs[1]["holderIdentity"] = "someone-else"
    write(path, rows)
    reject(modern, message)


@pytest.mark.parametrize("name", ["old.json", "settings.json"])
def test_incomplete_modern(modern, name):
    (modern / name).unlink()
    reject(modern, name)


@pytest.mark.parametrize(("result", "evidence"), [
    ({"table": "t", "rows": "0"}, "Minute-old commit absent"),
    ({"table": "f", "rows": None}, "Minute-old commit absent"),
    ({"ended": "TimeoutError"}, "Minute-old commit unknown"),
])
def test_old_probe(modern, result, evidence):
    path = modern / "old.json"
    old = read(path)[0]
    write(path, [dict(result, sent_ns=old["sent_ns"], t_ns=old["t_ns"])])
    reject(modern, evidence)


@pytest.mark.parametrize("fault", ["short", "wrong sum", "unfinished"])
def test_download(copy, fault):
    # The supplied curl stream contains no download. Add a labelled test fixture,
    # check the complete case first, then change one field of the result.
    path = copy / "clients.jsonl"
    rows = read(path)
    before, after = [r for r in rows if r["client"] == "curl" and r["what"] == "connection"]
    expected = {"bytes": 1024, "sha256": "a" * 64}
    transfer = dict(client="curl", what="download", asked=expected,
                    said={"complete": True, **expected}, sent_ns=before["t_ns"]+1,
                    t_ns=after["t_ns"]-1)
    rows.insert(rows.index(after), transfer)
    write(path, rows)
    assert verdict(count(copy)) == "WENT ON"
    if fault == "short":
        transfer["said"]["bytes"] -= 1
    elif fault == "wrong sum":
        transfer["said"]["sha256"] = "b" * 64
    else:
        transfer["said"]["complete"] = False
    write(path, rows)
    reject(copy, "complete and matched=False")


def test_rename_hosts(modern):
    for name in ["kube.jsonl", "watch-nodes.jsonl", "watch-pods.jsonl"]:
        path = modern / name
        text = path.read_text(encoding="utf-8")
        text = text.replace('"one"', '"east"').replace('"two"', '"west"')
        path.write_text(text, encoding="utf-8")
    report = count(modern)
    assert "Node east same boot" in report
    assert "Lease west holder west" in report
    assert verdict(report) == "WENT ON"


def test_different_counter_key(copy):
    path = copy / "clients.jsonl"
    rows = read(path)
    find(rows, client="another redis-cli", what="count")["asked"] = "GET unrelated"
    write(path, rows)
    reject(copy, "same key=False")


def test_old_row_is_independent_of_recent_loss(copy):
    shutil.copytree(ROUNDS / "c", copy, dirs_exist_ok=True)
    end = read(copy / "clients.jsonl")[-1]["t_ns"]
    write(copy / "old.json", [dict(table="t", rows="1", sent_ns=end+1, t_ns=end+2)])
    report = count(copy)
    assert verdict(report) == "STARTED AGAIN"
    assert "Minute-old commit present" in report
    assert "writes table absent" in report


def test_no_return(copy):
    path = copy / "kube.jsonl"
    rows = read(ROUNDS / "b" / "kube.jsonl")
    for r in rows:
        if r["when"] == "later":
            del r["items"]
            r["ended"] = "TimeoutError"
    # Keep the other files from the same restart recording.
    shutil.copytree(ROUNDS / "b", copy, dirs_exist_ok=True)
    write(path, rows)
    assert verdict(count(copy)) == "LOST"
    write(path, [r for r in rows if r["when"] != "later"])
    reject(copy, "incomplete kube questions later")


def test_command_all_rounds():
    folders = [ROUNDS / d for d in "abce"]
    result = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("count.py")), *folders],
                            text=True, capture_output=True, check=True)
    reports = result.stdout.strip().split("\n\n")
    assert [verdict(r) for r in reports] == ["WENT ON", "STARTED AGAIN", "STARTED AGAIN", "CALM"]
    assert all("Input problems" not in r for r in reports)
    assert "order gap" not in reports[-1].replace("no order gap", "")
    for report in reports[1:3]:
        assert report.count("boot changed") == 2
        assert report.count("same pod") == report.count("new containerID") == 3
        assert report.count("panic gap no later reply") == 3
        assert "writes table absent" in report
        assert "new GET empty" in report
    for folder, report in zip(folders[:3], reports):
        order = read(folder / "order.json")[0]["asked_ns"]
        for file, label in [("kube", "Kubernetes queries"), ("clients", "psql"),
                            ("clients", "redis-cli"), ("clients", "curl")]:
            times = [r["t_ns"] for r in read(folder / (file + ".jsonl"))
                     if "items" in r or (r.get("client") == label and "said" in r)]
            gap = min(t for t in times if t > order) - max(t for t in times if t < order)
            assert f"{label} | order gap {gap/1e6:.3f} ms" in report
