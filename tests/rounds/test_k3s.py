# SPDX-License-Identifier: Apache-2.0
"""What k3s.py makes of the words of Kubernetes, and that it keeps them as they came. No Kubernetes runs here."""
from contextlib import ExitStack
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import pytest

import k3s
import k3s_judge
import stock_judge
from stock_judge import RUN

THIRD = Path(__file__).parent.parent / "k3s-count"
AT, LATER = "2026-12-25T20:00:00Z", "2026-12-25T20:05:00Z"
STARTED = dict(running=dict(startedAt=AT))


def node(name):
    conditions = [dict(type=kind, status=status, lastTransitionTime=AT, lastHeartbeatTime=AT)
                  for kind, status in (("Ready", "True"), ("MemoryPressure", "False"))]
    return dict(metadata=dict(uid="node-" + name, name=name), spec={},
                status=dict(nodeInfo=dict(bootID="boot-" + name), conditions=conditions))


def pod(name):
    container = dict(name=name, containerID="containerd://1", ready=True, restartCount=0, state=STARTED)
    return dict(metadata=dict(uid="pod-" + name, name=name), spec=dict(nodeName="one"),
                status=dict(phase="Running", startTime=AT, containerStatuses=[container],
                            conditions=[dict(type="Ready", status="True", lastTransitionTime=AT)]))


def event(uid, count=1):
    return dict(metadata=dict(uid=uid), type="Warning", reason="Unhealthy", message="no answer", count=count,
                involvedObject=dict(kind="Pod", name="redis"))


@pytest.fixture
def asked(tmp_path):
    """The same answers before the crash and at the end. `change` gets those of the end."""
    def ask(change=lambda later: None):
        before = dict(nodes=[node("one"), node("two")], pods=[pod("postgres"), pod("redis")], events=[event("old")])
        later = copy.deepcopy(before)
        change(later)
        with (tmp_path / "kube.jsonl").open("w") as f:
            for when, said in ("before", before), ("later", later):
                for what, items in said.items():
                    f.write(json.dumps(dict(when=when, what=what, **(dict(items=items) if items is not None
                                                                     else dict(ended="RuntimeError")))) + "\n")
        return k3s.different(tmp_path)
    return ask


def test_nothing_changed(asked):
    def beat(later):
        later["nodes"][0]["status"]["conditions"][0]["lastHeartbeatTime"] = LATER
    same = dict(before=2, as_before=2, gone=[], new=[], changed={})
    assert asked(beat) == dict(nodes=same, pods=same, new_events=[])


def test_a_node_that_was_not_ready_for_a_moment_is_named(asked):
    def away(later):
        later["nodes"][1]["status"]["conditions"][0]["lastTransitionTime"] = LATER
    found = asked(away)["nodes"]
    assert (found["as_before"], found["changed"]) == (1, dict(two=dict(Ready=[["True", AT], ["True", LATER]])))


def test_a_node_with_another_linux_or_a_taint_is_named(asked):
    def other(later):
        later["nodes"][0]["status"]["nodeInfo"]["bootID"] = "another"
        later["nodes"][1]["spec"]["taints"] = [dict(key="node.kubernetes.io/unreachable")]
    assert asked(other)["nodes"]["changed"] == dict(
        one=dict(boot=["boot-one", "another"]), two=dict(taints=[[], ["node.kubernetes.io/unreachable"]]))


def test_a_container_that_was_started_again_is_named(asked):
    def again(later):
        later["pods"][1]["status"]["containerStatuses"][0].update(restartCount=1, containerID="containerd://2")
    found = asked(again)["pods"]
    assert found["as_before"] == 1
    assert found["changed"] == dict(redis=dict(redis=[["containerd://1", True, 0, STARTED],
                                                      ["containerd://2", True, 1, STARTED]]))


def test_a_pod_in_the_place_of_another_is_not_the_same_pod(asked):
    def replace(later):
        later["pods"][0]["metadata"].update(uid="another", name="postgres-2")
    found = asked(replace)["pods"]
    assert (found["as_before"], found["gone"], found["new"]) == (1, ["postgres"], ["postgres-2"])


def test_new_events_are_those_that_are_new_or_came_again(asked):
    def more(later):
        later["events"] = [event("old", 2), event("new")]
    assert [(e["about"], e["count"]) for e in asked(more)["new_events"]] == [("Pod/redis", 2), ("Pod/redis", 1)]


def test_no_answer_is_not_the_same_as_no_change(asked):
    assert asked(lambda later: later.update(dict.fromkeys(later))) == dict.fromkeys(("nodes", "pods", "new_events"), "no answer")


def test_it_waits_as_long_as_its_judge_asks():
    assert k3s.SILENT >= k3s_judge.BARS["seconds"]


def test_only_postgres_has_a_disk():
    """A container that is started again begins with an empty folder. Only what lies on the disk of its node is still there."""
    for name, folders in ("postgres", ["/var/lib/postgresql/data"]), ("redis", []):
        spec = k3s.parts(name)[0]["spec"]["template"]["spec"]
        container, = spec["containers"]
        on_the_node = {v["name"] for v in spec["volumes"] if v["hostPath"]["path"].startswith("/var/lib/")}
        assert [m["mountPath"] for m in container.get("volumeMounts", []) if m["name"] in on_the_node] == folders


@pytest.mark.parametrize("said,long", [("50s", 50), ("1m20s", 80), ("2h0m1s", 7201)])
def test_how_long_kubernetes_waits_for_a_silent_node(said, long):
    # As K3s v1.37.4 answers, the parts that this does not need left out.
    parts = {"cloudcontrollermanager.config.k8s.io": dict(NodeLifecycleController=dict(NodeMonitorPeriod="5s")),
             "componentconfig": dict(kind="KubeSchedulerConfiguration"),
             "kubecontrollermanager.config.k8s.io": dict(NodeLifecycleController=dict(NodeMonitorGracePeriod=said))}
    assert k3s.grace(dict(controller=parts, one=parts, two={})) == long


def test_a_watch_keeps_each_line_as_it_came_also_when_it_breaks(tmp_path):
    kubectl = tmp_path / "kubectl"
    kubectl.write_text("""#!/bin/sh
echo '{"type": "MODIFIED", "object": {"n": 1}}'
printf '{"type": "MODI'
echo 'unexpected EOF' >&2
exit 1
""")
    kubectl.chmod(0o755)

    class Kubernetes:
        def command(self, tool):
            return [str(tmp_path / tool)]
    with ExitStack() as stack:
        k3s.Watch(stack, Kubernetes(), tmp_path, "pods").thread.join(timeout=10)
    whole, broken, end = (json.loads(line) for line in (tmp_path / "watch-pods.jsonl").read_text().splitlines())
    assert (whole["said"], broken["said"]) == (dict(type="MODIFIED", object=dict(n=1)), '{"type": "MODI')
    assert (end["ended"], end["why"]) == (1, "unexpected EOF\n")


@pytest.mark.parametrize("table,rows,found", [("t", "1", True), ("t", "0", False), ("f", "", False)])
def test_the_old_row_is_written_and_asked_for_with_words_that_have_an_answer(tmp_path, table, rows, found):
    """This psql says nothing to a statement that gives no row, as the real one does, and `sql` takes that for a failure."""
    psql = tmp_path / "psql"
    psql.write_text(f"""#!/bin/sh
case "$2" in
*RETURNING*) echo 1 ;;
*to_regclass*) echo {table} ;;
*count*) [ {table} = t ] && echo {rows} ;;
esac
""")
    psql.chmod(0o755)
    cluster = k3s.Cluster(tmp_path)
    cluster.command = lambda tool: [str(tmp_path / tool)]
    cluster.write_old()
    (tmp_path / "old.json").write_text(json.dumps(cluster.ask_old()) + "\n")
    assert k3s_judge.old_row(tmp_path / "old.json") is found


def test_a_file_with_the_token_of_the_kubernetes_is_found(tmp_path):
    cluster = k3s.Cluster(tmp_path)
    (tmp_path / "one.log").write_text("level=info\n")
    assert cluster.told(tmp_path) == []
    (tmp_path / "two.log").write_text(f"--token {cluster.token}\n")
    assert cluster.told(tmp_path) == [tmp_path / "two.log"]


def test_the_program_of_the_third_count_is_the_one_that_its_page_names():
    """It was written before the first round, so it must not change after it."""
    assert hashlib.sha256((THIRD / "count.py").read_bytes()).hexdigest() in (THIRD / "README.md").read_text()


@pytest.fixture
def given():
    spec = importlib.util.spec_from_file_location("given", THIRD / "given.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def a_run(root, orders=1):
    root.mkdir(parents=True)
    (root / "settings.json").write_bytes(b'{"a": 1}\n')
    for case, asked in ("live", []), ("panic", [7_000] * orders):
        (root / f"1-{case}").mkdir()
        steps = [dict(step="dispatch", data={})] + [dict(step="panic", data=dict(asked_ns=ns)) for ns in asked]
        (root / f"1-{case}" / "events.jsonl").write_text("".join(json.dumps(s) + "\n" for s in steps))
        (root / f"1-{case}-clients").mkdir()
        for name in "clients.jsonl", "old.json", "verdict.json":
            (root / f"1-{case}-clients" / name).write_bytes(f"{case} {name}\r\n".encode())
    return root


def test_the_third_count_gets_each_case_as_it_was_written(tmp_path, given, capsys):
    a_run(tmp_path / "1-ours")
    with tarfile.open(tmp_path / "1-plain.tar.xz", "w:xz") as packed:
        packed.add(a_run(tmp_path / "there" / "1-plain"), "1-plain")
    given.main([tmp_path / "1-ours", tmp_path / "1-plain.tar.xz"], tmp_path / "out")
    for run in "1-ours", "1-plain":
        for case, asked in ("live", None), ("panic", 7_000):
            folder = tmp_path / "out" / f"{run}-{case}"
            assert sorted(p.name for p in folder.iterdir()) == ["clients.jsonl", "old.json", "order.json", "settings.json"]
            assert json.loads((folder / "order.json").read_text()) == dict(asked_ns=asked)
            assert (folder / "clients.jsonl").read_bytes() == f"{case} clients.jsonl\r\n".encode()
    assert "1-plain-panic: no kube.jsonl" in capsys.readouterr().err


def test_the_third_count_gets_no_crash_that_was_not_ordered(tmp_path, given, capsys):
    """It would take one without an order for a round in which nothing was to happen, and say CALM."""
    given.main([a_run(tmp_path / "1-ours", orders=0)], tmp_path / "out")
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["1-ours-live"]
    assert "1-ours 1-panic: no order to crash" in capsys.readouterr().err


def test_the_third_count_gets_no_round_with_two_orders(tmp_path, given):
    with pytest.raises(SystemExit, match="1-ours 1-panic: 2 orders to crash"):
        given.main([a_run(tmp_path / "1-ours", orders=2)], tmp_path / "out")


def test_the_words_of_the_third_count_are_those_that_it_says_today(tmp_path, given):
    results = THIRD.parent.parent / "results/k3s"
    runs = sorted(p for p in results.iterdir() if RUN.fullmatch(p.name.removesuffix(".tar.xz")))
    given.main(runs, tmp_path / "given")
    cases = sorted((tmp_path / "given").iterdir())
    assert len(cases) == 2 * len(runs) > 0
    said = subprocess.run([sys.executable, "-I", THIRD / "count.py", *cases], capture_output=True, text=True, check=True)
    assert said.stdout == (results / "third-count.txt").read_text()


def test_the_six_orders_are_those_of_the_plan():
    """The plan was public before the first of them. Also a round that broke off has to stand here."""
    results = THIRD.parent.parent / "results/k3s"
    planned = re.findall(r"^  (\d-\w+) NEW$", (results / "orders.txt").read_text(), re.M)
    orders = [json.loads(line) for line in (results / "orders.jsonl").read_text().splitlines()]
    assert len(planned) == 6 and [order["run"] for order in orders] == planned
    build, tests = (re.search(words + r"([0-9a-f]{40})\.", (results / "orders.txt").read_text())[1]
                    for words in ("with our build\n", "Tests of commit "))
    assert {order["commit"] for order in orders} == {tests}
    assert {order["build"] for order in orders if order["run"].endswith("ours")} == {build}


def test_the_six_rounds_say_today_what_they_said(capsys, monkeypatch):
    monkeypatch.chdir(THIRD.parent.parent)  # The page names the command as it is typed there.
    results = Path("results/k3s")
    k3s_judge.main(results, True)
    said = capsys.readouterr().out
    facts = [json.loads(line[5:]) for line in said.splitlines() if line.startswith("FACT ")]
    assert {f["id"]: (f["value"], f["n"]) for f in facts if not f["id"].startswith("k3s-wait-")} == {
        "k3s-went-on-ours": (3, 3), "k3s-kubernetes-saw-nothing-ours": (3, 3),
        "k3s-went-on-plain": (0, 3), "k3s-kubernetes-saw-nothing-plain": (0, 3)}


@pytest.mark.parametrize("name", ["1-ours", "2-ours", "3-ours"])
def test_an_answer_of_the_dying_linux_in_a_counted_round_is_refused(tmp_path, name):
    """In copies of the counted rounds with our build. The round itself passes, and no copy does."""
    results = THIRD.parent.parent / "results/k3s"
    kept = SimpleNamespace(iterdir=lambda: [p for p in results.iterdir() if p.name not in k3s_judge.PAPERS])
    run = stock_judge.unpacked(kept, tmp_path / "out")[name]
    clients, witness = stock_judge.places(run, "panic")
    order = stock_judge.Talk(run, "panic").ordered()
    ms = 1_000_000

    def asked(edit=None, ends=None):
        """What the judge says of a copy. `edit` gets the looks and gives them back, and `ends` is when both watches end."""
        folder = Path(shutil.copytree(clients, tmp_path / "copy"))
        lines = {file: [json.loads(line) for line in (folder / file).read_text().splitlines()]
                 for file in ("kube.jsonl", *k3s_judge.WATCHES.values())}
        if edit:
            lines["kube.jsonl"] = edit(lines["kube.jsonl"])
        for file in k3s_judge.WATCHES.values() if ends else ():
            *said, end = lines[file]
            lines[file] = [*(line for line in said if line["t_ns"] <= ends), dict(end, t_ns=ends)]
        for file, rows in lines.items():
            (folder / file).write_text("".join(json.dumps(row) + "\n" for row in rows))
        try:
            return k3s_judge.report(folder, order, k3s.different)["verdict"]
        except ValueError:  # Its summary does not fit what is left of the looks.
            return "INCOMPLETE"
        finally:
            shutil.rmtree(folder)

    def early(*places):
        return lambda rows: [dict(row, sent_ns=order + (2 * places.index(i) + 1) * ms, t_ns=order + (2 * places.index(i) + 2) * ms)
                             if i in places else row for i, row in enumerate(rows)]

    assert asked() == "PASS"
    assert [asked(early(i)) for i in range(4, 12)] == ["INCOMPLETE"] * 8
    assert [asked(lambda rows, i=i: [row for n, row in enumerate(early(i)(rows)) if n < 4 or n == i]) for i in range(4, 12)] == ["INCOMPLETE"] * 8
    assert asked(early(4, 5, 6, 7)) == asked(early(*range(4, 12))) == asked(ends=order + 20 * ms) == "INCOMPLETE"
