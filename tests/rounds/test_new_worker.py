"""A crash round in which virtax's worker was started again before. The machine is older than its worker then."""
import pytest

from conftest import play, with_new_worker
import record
import run
from virtax import Rig


def test_the_machine_of_an_older_worker_is_judged(restarted, replay):
    for row in record.rows(restarted / "rounds.jsonl"):
        raw = restarted / f"{row['round']}-{row['case']}"
        steps = {e["step"]: e for e in record.rows(raw / "events.jsonl")}
        said = replay(raw, all=True)
        assert (row["verdict"], row["hits"], said["verdict"]) == ("PASS", 1, "PASS")
        if row["case"] == "live":
            assert "worker_restarted" not in steps and "worker_restarted_ms" not in {**row, **said}
            continue
        assert list(steps)[:4] == ["open", "worker_restarted", "boundary", "dispatch"]
        assert steps["worker_restarted"]["data"].keys() == {"before", "after"}
        assert steps["worker_restarted"]["t_ms"] - steps["open"]["t_ms"] >= 300, "the new worker had to find it"
        before = steps["panic"]["data"]["asked_ms"] - steps["worker_restarted"]["t_ms"]
        assert row["worker_restarted_ms"] == said["worker_restarted_ms"] == before > 0


def test_no_crash_while_the_new_worker_has_not_found_the_machine(tmp_path):
    with pytest.raises(RuntimeError, match="did not find the machine"):
        play(tmp_path, 1, "panic", away=1, takeover=True, prepare=with_new_worker(finds=60))
    assert not (tmp_path / "orders.jsonl").exists()
    row, = record.rows(tmp_path / "rounds/rounds.jsonl")
    assert (row["verdict"], row["hits"]) == ("INCOMPLETE", 0)
    assert [e["step"] for e in record.rows(tmp_path / "rounds/1-panic/events.jsonl")][-1] != "dispatch"


@pytest.mark.parametrize("words,wanted", [([], False), (["--new-worker"], True)])
def test_it_is_asked_for_by_name(tmp_path, monkeypatch, words, wanted):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "results").mkdir()
    rigs = []

    def ends(rig):
        rigs.append(rig)
        raise RuntimeError
    monkeypatch.setattr(run, "locked_server", ends)
    monkeypatch.setattr(run, "origin", lambda: ("0" * 40, True))
    monkeypatch.setattr("sys.argv", ["run.py", "--run", "a", "--rig", "qemu", "--suite", "A", "--rounds", "1", "--server", "7",
                                     "--takeover", *words])
    assert run.main() == 2
    assert [rig.new_worker for rig in rigs] == [wanted] and Rig(7).new_worker is False
