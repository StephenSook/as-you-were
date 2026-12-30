# SPDX-License-Identifier: Apache-2.0
"""What k3s_judge.py says of a round that these tests make up themselves, and of each one that differs from it in one thing."""
from copy import deepcopy
import json
import sys
import tarfile
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import k3s_judge as judge

AT, LATER = "2026-12-25T20:00:00Z", "2026-12-25T20:02:00Z"
ORDER = 5_000_000_000
BACK = ORDER + 2_000_000_000  # When the clients had answers again.
MS = 1_000_000
LAST = 85_000_000_008


def item(name):
    ready = dict(type="Ready", status="True", lastTransitionTime=AT)
    return dict(metadata=dict(name=name, uid="uid-" + name), status=dict(conditions=[ready]), spec={})


def node(name):
    obj = item(name)
    obj["status"]["nodeInfo"] = dict(bootID="boot-" + name)
    return obj


def pod(name, where="one", *others):
    obj = item(name)
    obj["spec"]["nodeName"] = where
    obj["status"].update(phase="Running", startTime=AT, containerStatuses=[
        dict(name=n, containerID="containerd://" + n, restartCount=0, ready=True, state=dict(running=dict(startedAt=AT)))
        for n in (name, *others)])
    return obj


def warning(uid, count=1):
    return dict(metadata=dict(uid=uid), type="Warning", reason="Unhealthy", count=count, message="no answer",
                firstTimestamp=AT, lastTimestamp=AT, involvedObject=dict(kind="Pod", name="redis"))


def lease(name, at, place="kube-node-lease"):
    return dict(metadata=dict(name=name, namespace=place, uid=f"lease-{place}-{name}"),
                spec=dict(holderIdentity=name, leaseDurationSeconds=40, renewTime=f"2026-12-25T20:{at}.000000Z"))


def watch(at, obj, what="MODIFIED"):
    return dict(t_ns=at, said=dict(type=what, object=deepcopy(obj)))


def write(path, lines):
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def played():
    before = dict(nodes=[node("one"), node("two")],
                  pods=[pod("postgres", "one", "sidecar"), pod("redis", "two"), pod("dns")], events=[warning("old")])
    lines = []
    for when, start, at in ("before", 1, "00:50"), ("answered", 9_999_999_992, "00:50"), ("later", 85_000_000_000, "02:10"):
        leases = [lease("one", at), lease("two", at), lease("one", "00:01", "kube-system")]
        for i, (what, items) in enumerate(dict(before, leases=leases).items()):
            sent = start + i * 2
            lines.append(dict(when=when, what=what, sent_ns=sent, t_ns=sent + 2, items=deepcopy(items)))
    watches = {}
    for what in ("nodes", "pods"):
        watches[what] = [watch(100 + i, obj, "ADDED") for i, obj in enumerate(before[what])]
        watches[what] += [watch(ORDER, before[what][0]), dict(t_ns=LAST + 2, ended=-15, why="")]
    nodes, pods, events, leases = [row["items"] for row in lines[-4:]]
    clients = [dict(client=client, what=what, asked="?", said=["!"], sent_ns=ORDER - MS, t_ns=BACK)
               for client, what in (("psql", "who"), ("redis-cli", "count"), ("curl", "ping"))]
    return SimpleNamespace(lines=lines, watches=watches, clients=clients, nodes=nodes, pods=pods, events=events, leases=leases, at=ORDER,
                           node=nodes[1], pod=pods[0], container=pods[0]["status"]["containerStatuses"][1],
                           seen=watches["nodes"][-2], seen_pod=watches["pods"][-2], cut=None)


def same(n):
    return dict(before=n, as_before=n, gone=[], new=[], changed={})


def save(folder, r):
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "kube.jsonl", r.lines)
    write(folder / "clients.jsonl", r.clients)
    for what in ("nodes", "pods"):
        write(folder / f"watch-{what}.jsonl", r.watches[what])
    still = {what: bool(lines) and lines[-1]["t_ns"] > LAST for what, lines in r.watches.items()}
    write(folder / "said.json", [dict(nodes=same(2), pods=same(3), new_events=[], watch_still_open=still)])
    write(folder / "old.json", [dict(table="t", rows="1")])
    if r.cut:
        path = folder / r.cut
        path.write_bytes(path.read_bytes()[:-5])
    return judge.report(folder, r.at)


def ready(obj):
    return obj["status"]["conditions"][0]


def test_everything_stayed_as_before(tmp_path):
    r = played()
    r.nodes.reverse()
    r.pods.reverse()
    r.pod["status"]["containerStatuses"].reverse()
    ready(r.node).update(lastHeartbeatTime=LATER)
    r.lines[0]["items"][1]["spec"]["taints"] = [dict(key="gone")]
    assert save(tmp_path, r) == dict(verdict="PASS", reasons=["kubernetes_saw_nothing"], nodes="2/2", pods="3/3",
                                     open=dict(nodes=True, pods=True), warnings=0, old=True)


FAIL = {
    "nodes_changed": {
        "node-uid": lambda r: r.node["metadata"].update(uid="new"),
        "boot": lambda r: r.node["status"]["nodeInfo"].update(bootID="new"),
        "node-ready": lambda r: ready(r.node).update(status="False"),
        "node-since": lambda r: ready(r.node).update(lastTransitionTime=LATER),
        "taint": lambda r: r.node["spec"].update(taints=[dict(key="away", effect="NoSchedule")]),
        "extra-node": lambda r: r.nodes.append(node("three")),
        "lost-node": lambda r: r.nodes.pop(),
    },
    "pods_changed": {
        "pod-uid-same-name": lambda r: r.pod["metadata"].update(uid="new"),
        "moved": lambda r: r.pod["spec"].update(nodeName="two"),
        "container-id": lambda r: r.container.update(containerID="containerd://new"),
        "restart-same-id": lambda r: r.container.update(restartCount=1),
        "started": lambda r: r.container["state"]["running"].update(startedAt=LATER),
        "lost-container": lambda r: r.pod["status"]["containerStatuses"].pop(),
        "pod-ready": lambda r: ready(r.pod).update(status="Unknown"),
        "pod-since": lambda r: ready(r.pod).update(lastTransitionTime=LATER),
        "extra-pod": lambda r: r.pods.append(pod("extra")),
        "lost-pod": lambda r: r.pods.pop(),
        "deleting": lambda r: r.pod["metadata"].update(deletionTimestamp=LATER),
    },
    "node_silent": {
        "lease-stands-still": lambda r: r.leases[1]["spec"].update(renewTime="2026-12-25T20:00:50.000000Z"),
        "lease-goes-back": lambda r: r.leases[0]["spec"].update(renewTime="2026-12-25T20:00:40.000000Z"),
        "renewed-by-another": lambda r: r.leases[1]["spec"].update(holderIdentity="one"),
        "renewed-by-another-since-the-crash": lambda r: [line["items"][1]["spec"].update(holderIdentity="one")
                                                         for line in (r.lines[7], r.lines[11])],
        "another-lease": lambda r: r.leases[0]["metadata"].update(uid="new"),
    },
    "node_in_watch": {
        "node-recovered": lambda r: ready(r.seen["said"]["object"]).update(status="False"),
        "node-deleted": lambda r: r.seen["said"].update(type="DELETED"),
        "other-node": lambda r: r.seen["said"]["object"]["metadata"].update(uid="new"),
    },
    "pod_in_watch": {
        "pod-recovered": lambda r: ready(r.seen_pod["said"]["object"]).update(status="False"),
        "pod-deleted": lambda r: r.seen_pod["said"].update(type="DELETED"),
        "pod-deleting": lambda r: r.seen_pod["said"]["object"]["metadata"].update(deletionTimestamp=LATER),
        "other-pod": lambda r: r.seen_pod["said"]["object"]["metadata"].update(uid="new"),
    },
}


def no_answer(line):
    line.pop("items")
    line.update(ended="RuntimeError")


def early(*rows):
    """These were asked and answered within 20 ms after the order to crash, by the Linux that was about to end."""
    def change(r):
        for i, n in enumerate(rows):
            r.lines[n].update(sent_ns=ORDER + (2 * i + 1) * MS, t_ns=ORDER + (2 * i + 2) * MS)
    return change


INCOMPLETE = {
    "missing_nodes": {
        "bad-boot": lambda r: r.node["status"]["nodeInfo"].update(bootID=[]),
        "blank-boot": lambda r: r.node["status"]["nodeInfo"].update(bootID=" "),
        "one-at-start": lambda r: r.lines[0]["items"].pop(),
        "not-ready-before": lambda r: ready(r.lines[0]["items"][0]).update(status="False"),
        "no-transition": lambda r: ready(r.node).pop("lastTransitionTime"),
    },
    "missing_pods": {
        "no-pods-at-start": lambda r: r.lines[1]["items"].clear(),
        "bool-count": lambda r: r.container.update(restartCount=False),
        "negative-count": lambda r: r.container.update(restartCount=-1),
        "bad-start": lambda r: r.container["state"]["running"].update(startedAt="yesterday"),
        "no-container": lambda r: r.pod["status"].pop("containerStatuses"),
        "empty-containers": lambda r: r.pod["status"].update(containerStatuses=[]),
    },
    "missing_leases": {
        "no-lease": lambda r: r.leases.pop(1),
        "no-lease-before": lambda r: r.lines[3]["items"].pop(0),
        "never-renewed": lambda r: r.leases[0]["spec"].pop("renewTime"),
        "bad-renewal": lambda r: r.leases[0]["spec"].update(renewTime="soon"),
        "no-holder": lambda r: r.leases[1]["spec"].update(holderIdentity=""),
    },
    "missing_order": {
        "before-questions": lambda r: setattr(r, "at", 0),
        "after-replies": lambda r: setattr(r, "at", LAST),
    },
    "missing_watch": {
        "cut-watch": lambda r: setattr(r, "cut", "watch-pods.jsonl"),
        "empty-watch": lambda r: r.watches["nodes"].clear(),
        "bad-object": lambda r: r.seen["said"].update(object=[]),
        "bad-watch-time": lambda r: r.seen.update(t_ns="later"),
        "backwards": lambda r: r.seen.update(t_ns=1),
        "second-end": lambda r: r.watches["nodes"].append(r.watches["nodes"][-1]),
        "bad-exit": lambda r: r.watches["nodes"][-1].update(ended=True),
        "bad-why": lambda r: r.watches["nodes"][-1].update(why=None),
        "end-and-said": lambda r: r.watches["nodes"][-1].update(said={}),
        "bad-watch": lambda r: r.seen.update(said=None),
    },
    "watch_ended": {
        "ended-in-the-crash": lambda r: r.watches["pods"][-1].update(t_ns=ORDER + 20 * MS, ended=1),
        "ended-one-ns-too-soon": lambda r: r.watches["nodes"][-1].update(t_ns=LAST),
    },
    "missing_comeback": {
        "no-clients": lambda r: r.clients.clear(),
        "one-had-no-answer": lambda r: r.clients[1].update(said=None) or r.clients[1].pop("said"),
        "one-never-waited": lambda r: r.clients[2].update(sent_ns=BACK - MS),
        "cut-clients": lambda r: setattr(r, "cut", "clients.jsonl"),
    },
    "asked_before_the_comeback": {
        "first-answer": early(4),
        "whole-look": early(4, 5, 6, 7),
        "in-the-same-moment": lambda r: r.clients[0].update(t_ns=r.lines[4]["sent_ns"]),
    },
    "too_soon": {"one-ns-short": lambda r: r.lines[8].update(sent_ns=84_999_999_999)},
    "missing_answers": {
        "cut-look": lambda r: setattr(r, "cut", "kube.jsonl"),
        "missing-look": lambda r: r.lines.pop(4),
        "extra-look": lambda r: r.lines.append(r.lines[-1]),
        "bad-items": lambda r: r.lines[5].update(items={}),
        "bad-status": lambda r: r.lines[5]["items"][0].update(status=[]),
        "bad-spec": lambda r: r.lines[4]["items"][1].update(spec=None),
        "bad-name": lambda r: r.node["metadata"].update(name=[]),
        "ended-with-items": lambda r: r.lines[5].update(ended="RuntimeError"),
        "bad-time": lambda r: r.lines[5].update(t_ns=True),
        "out-of-order": lambda r: r.lines[5].update(sent_ns=1),
        "reply-before-send": lambda r: r.lines[5].update(t_ns=1),
        "duplicate-uid": lambda r: r.pods.append(r.pod),
        "path": lambda r: r.lines[1].update(what="../other"),
        **{f"unanswered-{i}": lambda r, i=i: no_answer(r.lines[i]) for i in range(12)},
    },
    "missing_summary": {"cut-summary": lambda r: setattr(r, "cut", "said.json")},
}


CASES = [pytest.param(verdict, reason, change, id=name) for verdict, cases in (("FAIL", FAIL), ("INCOMPLETE", INCOMPLETE))
         for reason, changes in cases.items() for name, change in changes.items()]


@pytest.mark.parametrize("verdict,reason,change", CASES)
def test_one_change(tmp_path, verdict, reason, change):
    r = played()
    change(r)
    out = save(tmp_path, r)
    assert (out["verdict"], out["reasons"]) == (verdict, [reason])


def test_all_that_kubernetes_saw_is_told_also_when_an_answer_is_missing(tmp_path):
    r = played()
    for line in r.lines[4:8]:
        no_answer(line)
    r.events.append(warning("Rebooted"))
    r.container.update(restartCount=1)
    ready(r.node).update(lastTransitionTime=LATER)
    ready(r.seen["said"]["object"]).update(status="False")
    out = save(tmp_path, r)
    assert (out["verdict"], out["reasons"]) == ("FAIL", ["nodes_changed", "node_in_watch", "pods_changed"])
    assert (out["nodes"], out["pods"], out["warnings"]) == ("1/2", "2/3", 1)


@pytest.mark.parametrize("look,told", [(2, None), (6, 0), (10, None)])
def test_new_warnings_need_the_look_before_and_the_last_one(tmp_path, look, told):
    r = played()
    no_answer(r.lines[look])
    assert save(tmp_path, r)["warnings"] == told


@pytest.mark.parametrize("ends", [True, False])
def test_a_watch_can_break_off_in_the_middle_of_a_line_and_only_at_its_end(tmp_path, ends):
    r = played()
    r.watches["nodes"].insert(-1 if ends else -2, dict(t_ns=ORDER, said='{"type":"MODI'))
    out = save(tmp_path, r)
    assert out["reasons"] == ["kubernetes_saw_nothing" if ends else "missing_watch"]


def test_each_reason_has_a_case():
    for verdict, cases in (("FAIL", FAIL), ("INCOMPLETE", INCOMPLETE)):
        assert {reason for p in judge.BARS["points"] for reason in p[verdict]} == {k for k, v in cases.items() if v}


@pytest.mark.parametrize("at,verdict", [(ORDER - 1, "PASS"), (ORDER, "FAIL"), (LAST, "FAIL"), (LAST + 1, "PASS")])
def test_window(tmp_path, at, verdict):
    r = played()
    r.seen.update(t_ns=at)
    r.seen["said"].update(type="DELETED")
    assert save(tmp_path, r)["verdict"] == verdict


def test_early_end_and_warnings_are_told(tmp_path):
    r = played()
    r.watches["pods"][-1].update(t_ns=ORDER + 1, ended=1, why="unexpected EOF\n")
    r.events[0]["count"] += 1
    out = save(tmp_path, r)
    assert (out["verdict"], out["reasons"], out["warnings"]) == ("INCOMPLETE", ["watch_ended"], 0)
    r.lines[6]["items"].extend([warning("once"), warning("twice")])
    r.events.extend([warning("twice", 2), warning("later"), dict(warning("normal"), type="Normal")])
    out = save(tmp_path, r)
    assert judge.line("1-ours", "panic", out).split() == [
        "1-ours", "panic", "INCOMPLETE", "2/2", "3/3", "yes/no", "3", "yes", "watch_ended"]


@pytest.mark.parametrize("answer,told", [
    ('{"table": "t", "rows": "1"}\n', "yes"), ('{"table": "t", "rows": "0"}\n', "no"), ('{"table": "f", "rows": null}\n', "no"),
    ('{"table": "t", "rows": null}\n', "-"), ('{"table": "", "rows": "1"}\n', "-"), ('{"ended": "RuntimeError"}\n', "-"),
    ('{"table": "t", "rows": "1"', "-"), (None, "-")])
def test_the_old_row_is_told_and_fails_nothing(tmp_path, answer, told):
    save(tmp_path, played())
    (tmp_path / "old.json").unlink()
    if answer:
        (tmp_path / "old.json").write_text(answer)
    assert judge.line("1-ours", "panic", judge.report(tmp_path, ORDER)).split()[-2:] == [told, "kubernetes_saw_nothing"]


def test_summary_is_checked_even_if_a_watch_is_missing(tmp_path):
    save(tmp_path, played())
    today = dict(nodes=same(2), pods=same(3), new_events=[])
    assert judge.report(tmp_path, ORDER, lambda _: today)["verdict"] == "PASS"
    (tmp_path / "watch-nodes.jsonl").unlink()
    today["nodes"]["before"] = 1
    with pytest.raises(ValueError, match="said.json"):
        judge.report(tmp_path, ORDER, lambda _: today)


@pytest.mark.parametrize("still", [dict(nodes=True), dict(nodes=True, pods=1)])
def test_bad_watch_flags(tmp_path, still):
    save(tmp_path, played())
    write(tmp_path / "said.json", [dict(nodes=same(2), pods=same(3), new_events=[], watch_still_open=still)])
    out = judge.report(tmp_path, ORDER)
    assert (out["verdict"], out["reasons"]) == ("INCOMPLETE", ["missing_summary"])


def test_flags_alone_are_no_summary(tmp_path):
    save(tmp_path, played())
    write(tmp_path / "said.json", [dict(watch_still_open=dict(nodes=True, pods=True))])
    out = judge.report(tmp_path, ORDER)
    assert (out["verdict"], out["reasons"]) == ("INCOMPLETE", ["missing_summary"])


def run(root, name, change=lambda r: None):
    folder = root / name
    save(folder / "1-live-clients", played())
    r = played()
    change(r)
    save(folder / "1-panic-clients", r)
    witness = folder / "1-panic"
    witness.mkdir()
    write(witness / "events.jsonl", [dict(step="dispatch", data=dict(event_id=name)),
                                     dict(step="panic", data=dict(event_id=name, asked_ns=ORDER))])
    return folder


def counts(text):
    facts = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT ")]
    return {f["id"]: (f["value"], f["n"]) for f in facts}


def test_count_every_order_and_no_live_round(tmp_path):
    changes = {"1-ours": lambda r: None, "2-ours": FAIL["nodes_changed"]["boot"], "3-ours": FAIL["pods_changed"]["moved"],
               "1-plain": FAIL["node_in_watch"]["node-recovered"], "2-plain": INCOMPLETE["too_soon"]["one-ns-short"]}
    runs = {name: run(tmp_path, name, change) for name, change in changes.items()}
    orders = {name: dict(run=name, commit="c" * 40) for name in [*runs, "4-ours"]}
    text = judge.table(tmp_path, runs, orders, None, set(orders))
    assert counts(text) == {"k3s-kubernetes-saw-nothing-ours": (1, 4), "k3s-kubernetes-saw-nothing-plain": (0, 2)}
    assert text.count("no_crash") == len(runs)
    assert "4-ours panic    INCOMPLETE" in text and "missing_answers" in text
    assert "1/2    3/3" in text and "2/2    2/3" in text
    assert not counts(judge.table(tmp_path, runs, {}, None, set()))


def test_a_round_that_the_other_judge_leaves_out_is_in_no_number_here(tmp_path):
    runs = {name: run(tmp_path, name) for name in ("1-ours", "1-plain", "2-plain")}
    orders = {"event-" + name: dict(run=name, commit="c" * 40) for name in [*runs, "3-plain", "4-plain"]}
    inside = judge.counted("""\
round           verdict     went on  psql_ms  redis-cli_ms  curl_ms  reasons
1-ours live     PASS        -        -        -             -        no_crash
1-ours panic    PASS        yes      1        1             1        sessions_went_on
1-plain live    PASS        -        -        -             -        no_crash
1-plain panic   INCOMPLETE  -        -        -             -        missing_sessions no_result:lack_of_memory
2-plain panic   FAIL        no       -        -             -        psql_ended
3-plain         -           no       -        -             -        its_files_are_not_here
4-plain         -           -        -        -             -        its_files_are_not_here pair_left_out:region_too_small

The orders to crash were given in this order: 1-ours, 1-plain
""", orders)
    assert inside == {"event-1-ours", "event-2-plain", "event-3-plain"}
    for name, folder in runs.items():
        path = folder / "1-panic/events.jsonl"
        path.write_text(path.read_text().replace(name, "event-" + name))
    text = judge.table(tmp_path, runs, orders, None, inside)
    assert counts(text) == {"k3s-kubernetes-saw-nothing-ours": (1, 1), "k3s-kubernetes-saw-nothing-plain": (1, 2)}
    assert [line.split()[0] for line in text.splitlines() if line.endswith("not_counted")] == ["1-plain", "4-plain"]


@pytest.mark.parametrize("damage", ["cut", "wrong-event"])
def test_a_crash_needs_its_own_time(tmp_path, damage):
    name = "1-plain"
    folder = run(tmp_path, name)
    orders = {name: dict(run=name, commit="c" * 40)}
    assert counts(judge.table(tmp_path, {name: folder}, orders, None, {name})) == {"k3s-kubernetes-saw-nothing-plain": (1, 1)}
    path = folder / "1-panic/events.jsonl"
    path.write_text('{"step":"panic"' if damage == "cut" else path.read_text().replace(name, "another", 1))
    text = judge.table(tmp_path, {name: folder}, orders, None, {name})
    assert "missing_order" in text and counts(text) == {"k3s-kubernetes-saw-nothing-plain": (0, 1)}


def test_series_and_check(tmp_path, monkeypatch):
    """Use both real readers. The clients and the Go replay have tests of their own."""
    root, name = tmp_path / "k3s", "1-plain"
    root.mkdir()
    folder = run(tmp_path, name)
    plan = [dict(case=c, round=1, seed=7, takeover=False) for c in ("live", "panic")]
    write(folder / "cases.json", [plan])
    write(root / "orders.jsonl", [dict(plan[1], run=name, event_id=name, rig="qemu", virtax="vx", build="b", commit="c" * 40)])
    with tarfile.open(root / "1-plain.tar.xz", "w:xz") as tar:
        tar.add(folder, name)
    for paper in "orders.txt", "README.md", "third-count.txt":
        (root / paper).write_text("words\n")
    unused = ("fcntl", "termios") if sys.platform == "win32" else ()
    with patch.dict(sys.modules, {k: SimpleNamespace() for k in unused}):
        import stock_judge as stock
        checks = stock.CHECKS

        def sessions(run, case):
            assert stock.CHECKS == tuple(c for c in checks if c is not stock.started_again)
            return dict(verdict="FAIL", reasons=["psql_ended"], waited_ms=None)

        monkeypatch.setattr(stock, "report", sessions)
        monkeypatch.setattr(stock.record, "build", lambda path: path)
        judge.main(root, False)
        assert stock.CHECKS == checks
        target = root / "again.txt"
        assert counts(target.read_text()) == {"k3s-went-on-plain": (0, 1), "k3s-kubernetes-saw-nothing-plain": (1, 1)}
        assert "stock" not in target.read_text()  # Only k3s_judge.py says the same again.
        judge.main(root, True)
        target.write_text("different\n")
        with pytest.raises(SystemExit, match="differs"):
            judge.main(root, True)
        assert target.read_text() == "different\n"
        (root / "2-plain-first-try").mkdir()
        with pytest.raises(ValueError, match="no run of this series"):  # What is not named is not passed over.
            judge.main(root, False)
        (root / "2-plain-first-try").rmdir()

        # No crash was ordered for ours of this pair, because its machines did not fit. So the other one is in no number.
        ours = run(root, "1-ours")
        write(ours / "cases.json", [[dict(trial, takeover=True) for trial in plan]])
        write(ours / "1-panic-clients/region.json", [dict(keeps=True, machines=[2], pages=1)])
        (ours / "1-panic/events.jsonl").unlink()
        judge.main(root, False)
        text = target.read_text()
        assert not counts(text)
        assert [line.split()[0] for line in text.splitlines() if line.endswith("not_counted")] == ["1-ours", "1-plain"]
