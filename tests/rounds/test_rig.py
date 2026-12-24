"""Which server was it, and who saw it crash? A virtual server is watched by the computer under it. A
real one has no computer under it: there another server has to hear its last words."""
import json
import shutil

import pytest

from conftest import change
import faults
import judge
import record
import run
from test_accept import console, meta, step


@pytest.fixture
def real(metal, tmp_path):
    return shutil.copytree(metal / "1-panic", tmp_path / "real")


@pytest.fixture
def virtual(recovered, tmp_path):
    return shutil.copytree(recovered / "1-panic", tmp_path / "virtual")


def test_both_kinds_of_a_server(metal, real, virtual, replay):
    assert replay(real, all=True)["rig"] == "metal" and replay(real) == ("PASS", "crash_survived")
    assert replay(virtual, all=True)["rig"] == "qemu"
    for row in record.rows(metal / "rounds.jsonl"):
        assert row["rig"] == "metal" and row["hits"] == 1 and row["verdict"] == "PASS"
        assert replay(metal / f"{row['round']}-{row['case']}")[0] == "PASS"


OTHER = "11111111-2222-3333-4444-555555555555"


@pytest.mark.parametrize("edit,verdict,reason", [
    # Another server answers at the same address: its host key is another one.
    (lambda m: m.update(server_id_after="0" * 64), "FAIL", "server_replaced"),
    # Who heard the crash has to be somebody else, and one and the same.
    (lambda m: m.update(listener_id_before=m["server_id_before"], listener_id_after=m["server_id_before"]),
     "INCOMPLETE", "missing_listener"),
    (lambda m: m.update(listener_id_after="0" * 64), "INCOMPLETE", "missing_listener"),
    (lambda m: m.update(listener_boot_after=OTHER), "INCOMPLETE", "missing_listener"),
    (lambda m: m.update(listener_boot_before=m["server_boot_before"], listener_boot_after=m["server_boot_before"]),
     "INCOMPLETE", "missing_listener"),
    (lambda m: m.update(listener_boot_before=m["server_boot_after"], listener_boot_after=m["server_boot_after"]),
     "INCOMPLETE", "missing_listener"),
    (lambda m: m.pop("listener_boot_before"), "INCOMPLETE", "missing_server"),
    (lambda m: m.update(listener_boot_after="yes"), "INCOMPLETE", "missing_server"),
    (lambda m: m.update(server_id_before="an address"), "INCOMPLETE", "missing_server"),
    (lambda m: m.pop("listener_id_after"), "INCOMPLETE", "missing_server"),
    # It is one kind or the other, with what belongs to it.
    (lambda m: m.pop("rig"), "INCOMPLETE", "missing_server"),
    (lambda m: m.update(rig="cloud"), "INCOMPLETE", "missing_server"),
    (lambda m: m.update(rig="qemu"), "INCOMPLETE", "missing_server"),
    (lambda m: m.update(qemu_pid=1), "INCOMPLETE", "missing_server")])
def test_a_lie_about_a_real_server(real, replay, edit, verdict, reason):
    meta(edit)(real)
    assert replay(real) == (verdict, reason)


def test_a_virtual_server_is_not_taken_for_a_real_one(virtual, replay):
    meta(lambda m: m.update(rig="metal"))(virtual)
    assert replay(virtual) == ("INCOMPLETE", "missing_server")


@pytest.mark.parametrize("kind", ["real", "virtual"])
@pytest.mark.parametrize("edit", [
    lambda s: [x for x in s if "round" not in x],
    lambda s: [x.replace("round ", "round 0") for x in s],
    lambda s: [x[:-32] + "0" * 32 if "round" in x else x for x in s],
    # A line of this round that came only after the crash is not on the console that crashed.
    lambda s: [s[1], s[0]] + s[2:]])
def test_the_line_of_the_round_is_on_the_console(request, replay, kind, edit):
    """Before the crash the server itself says the round's random name. So this console is that of this
    server, and it can be heard."""
    raw = request.getfixturevalue(kind)
    console(edit)(raw)
    assert replay(raw) == ("INCOMPLETE", "missing_planted_line")


def test_the_names_of_other_callers(virtual, replay):
    """Several machines on one server have a caller each, and all of them name their round before one crash."""
    other = "[   11.000000] as-you-were round " + "7" * 32
    for edit in (lambda s: [other] + s, lambda s: [other, s[0], other.replace("7", "8")] + s[1:]):
        console(edit)(virtual)
        assert replay(virtual) == ("PASS", "crash_survived")


@pytest.mark.parametrize("kind", ["real", "virtual"])
def test_a_console_without_the_crash(request, replay, kind):
    """A console by network can lose a line. That is no fault of the server, and no proof either."""
    raw = request.getfixturevalue(kind)
    console(lambda s: [x for x in s if "sysrq" not in x])(raw)
    assert replay(raw)[0] == "INCOMPLETE"


@pytest.mark.parametrize("name", ["second_linux", "kernel_changed"])
def test_a_linux_that_was_there_before_the_crash(real, replay, name):
    """How long it runs is asked for. So another server in its place, or one that never crashed, shows."""
    assert record.rows(real / "events.jsonl")
    step(name, lambda d: d.update(up_ms=d["up_ms"] + 60_000))(real)
    assert replay(real) == ("FAIL", "started_before_the_crash")
    step(name, lambda d: d.pop("up_ms"))(real)
    assert replay(real)[0] == "INCOMPLETE"


def test_no_address_and_no_key_in_any_file(metal, stand):
    said = stand(kind="metal").call("show")
    secret = [s.split("=", 1)[1] for s in said.splitlines() if s.split("=")[0].endswith(("address", "key"))]
    assert len(secret) == 4
    for p in metal.rglob("*"):
        if p.is_file():
            assert not any(s in p.read_text() for s in secret), p


@pytest.mark.parametrize("line", ["listener_address=server.example", "listener_key=ssh-ed25519 AAAAserver",
                                  "address=", "listener_boot=none", "folder=/"])
def test_a_driver_that_names_no_other_server(stand, line):
    rig = stand(kind="metal")
    assert run.target(rig) == run.target(rig)
    rig.shown.append(line)
    with pytest.raises(ValueError):
        run.target(rig)


def test_a_console_that_is_not_that_of_the_server(stand, tmp_path, monkeypatch):
    """Nothing is crashed before the server's own words were heard."""
    rig = stand(takeover=True)
    rig.deaf = True
    monkeypatch.setattr(faults, "HEARD", 0.5)
    w = rig.witness(tmp_path / "raw", "caller")
    with pytest.raises(RuntimeError, match="console"):
        faults.random_panic(rig, w, faults.boot(rig), "0" * 32)
    w.close()
    assert rig.call("console", "--size") == str(len(rig.text)) and "panic" not in rig.text
    assert not [e for e in w.steps if e["step"] == "dispatch"]


def test_the_packed_round_says_which_kind(metal, played, tmp_path, checker):
    for source, name, nested, real_one in ((metal / "1-panic", "run-metal", False, True),
                                           (played / "1-panic", "run-qemu", True, False)):
        record.pack(source, tmp_path / name, checker)
        made = json.loads((tmp_path / name / "meta.json").read_text())
        assert (made["rig"], made["nested"], made["real"]) == (name[4:], nested, real_one)


def test_two_kinds_are_not_one_number(played, tmp_path, checker):
    from conftest import SEEDS
    from witness import save
    root = tmp_path / "results"
    checks = shutil.copytree(played, root / "witness-checks")
    save(checks / "cases.json", list(record.schedule(record.catalog(), SEEDS)), "x")
    assert record.controls(root, checker)["control-plain"]["rig"] == "qemu"
    ids = dict(server_id_before="1" * 64, server_id_after="1" * 64, listener_id_before="2" * 64,
               listener_id_after="2" * 64, listener_boot_before=OTHER, listener_boot_after=OTHER)

    def turn(m):
        for k in ("qemu_pid", "start_ticks", "end_ticks"):
            del m[k]
        m.update(ids, rig="metal")
    meta(turn)(checks / "2-live")
    change(checks, "rounds.jsonl", lambda rows: [r.update(rig="metal") for r in rows
                                                 if (r["round"], r["case"]) == (2, "live")])
    with pytest.raises(ValueError, match="one kind"):
        record.controls(root, checker)


def test_no_round_holds_a_key(metal, played):
    """After each round its files are searched for the keys of its server. The search has to find first what
    it planted itself."""
    for root in (metal, played):
        assert {row["key_scan"] for row in record.rows(root / "rounds.jsonl")} == {"checked"}


@pytest.mark.parametrize("leak,kind", [("login", "qemu"), ("host", "qemu"), ("api", "qemu"), ("login", "metal"),
                                       (None, "qemu")])
def test_a_round_that_holds_a_key(stand, tmp_path, monkeypatch, leak, kind):
    """The console says it, in a place that the excerpt keeps. That round does not count, and none follows."""
    rig = stand(takeover=True, away=1, boots=1, kind=kind)
    bound = run.target(rig) if kind == "metal" else (rig.folder, dict(qemu_pid=1, start_ticks=1))
    monkeypatch.setattr(run, "target", lambda rig: bound)
    monkeypatch.setenv("AYW_COMMIT", "0" * 40)
    if leak:
        rig.extra = f"[    9.000000] Linux version {rig.played[leak]}\n"
    else:
        (rig.folder / "key").unlink()
    (tmp_path / "rounds").mkdir()
    trials = [t for t in run.schedule(run.catalog(), [5, 6], True) if t["case"] == "panic"]
    run.rounds(rig, bound, trials, tmp_path / "rounds")
    row, = record.rows(tmp_path / "rounds/rounds.jsonl")
    assert (row["key_scan"], row["hits"]) == ("FOUND" if leak else "unchecked", 0)
    assert not [p for p in rig.folder.iterdir() if p.name.startswith("tmp")]


def test_kinds():
    assert judge.RIGS.keys() == {"qemu", "metal"}
