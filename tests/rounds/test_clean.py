"""A run that was killed leaves its journal behind. A later call finishes what is written there."""
from contextlib import nullcontext
import os
import signal
import subprocess
import sys

import pytest

import clean
from owned import Owned


class Server:
    """virtax' list of machines, played: only the label and the ID count here."""

    def __init__(self):
        self.rows, self.gone = [], []

    def labeled(self, kind, label):
        return [r for r in self.rows if r["labels"]["witness"] == label]

    def remove(self, kind, row, end):
        self.rows.remove(row)
        self.gone.append((kind, row["id"]))


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    rig = Server()
    monkeypatch.setattr(clean, "Rig", lambda *a: rig)
    monkeypatch.setattr(clean, "locked_server", lambda rig: nullcontext())
    return rig


def left(server, run):
    owner = Owned.create(run)
    for kind in ("disk", "machine"):
        owner.provision(kind, lambda label: server.rows.append(
            {"id": "id-" + kind, "labels": {"witness": label}}) or {"id": "id-" + kind})
    owner.release()  # As the end of the process would.
    server.rows.append({"id": "foreign", "labels": {"witness": "0" * 32}})
    return owner


def test_a_later_call_finishes_the_journal(server):
    owner = left(server, "killed")
    assert clean.main(["--run", "killed", "--server", "7"]) == 0
    # The newest first, and nothing that the journal does not name.
    assert server.gone == [("machine", "id-machine"), ("disk", "id-disk")]
    assert [r["id"] for r in server.rows] == ["foreign"]
    assert not owner.root.exists()


def test_what_cannot_be_removed_stays_in_the_journal(server, monkeypatch, capsys):
    owner = left(server, "stuck")

    def refuse(kind, row, end):
        raise RuntimeError("vx machine stop")
    monkeypatch.setattr(server, "remove", refuse)
    assert clean.main(["--run", "stuck", "--server", "7"]) == 1
    assert "machine, disk" in capsys.readouterr().out
    assert owner.journal.exists()


def test_what_is_gone_already_is_done(server):
    """The cleanup before this one was killed after it had removed the machine, and before it wrote that down."""
    owner = left(server, "halfway")
    del server.rows[1]
    assert clean.main(["--run", "halfway", "--server", "7"]) == 0
    assert server.gone == [("disk", "id-disk")] and not owner.root.exists()


def test_what_may_still_be_made_is_not_called_gone(server):
    """virtax never answered to the making of this one. It is not there now, and it can come later."""
    owner = Owned.create("waiting")
    owner._intent("virtax", "machine")
    owner.release()
    assert clean.main(["--run", "waiting", "--server", "7"]) == 1
    assert owner.journal.exists()


def test_another_one_with_our_label_is_not_removed(server):
    owner = left(server, "changed")
    server.rows[1]["id"] = "id-other"
    assert clean.main(["--run", "changed", "--server", "7"]) == 1
    assert server.gone == [("disk", "id-disk")] and owner.journal.exists()


def test_a_run_without_a_journal(server):
    with pytest.raises(SystemExit):
        clean.main(["--run", "never", "--server", "7"])
    assert not os.path.exists(".lab/sessions/never")


@pytest.mark.parametrize("before,ends", [([], True), (["nohup"], False)])
def test_a_lost_login(tmp_path, before, ends):
    """A closed SSH session sends SIGHUP. The run cleans up, unless nohup told it to go on."""
    code = ("import os, signal, sys; sys.path.insert(0, sys.argv[1])\n"
            "from session import session\n"
            "with session('hung') as owner:\n"
            "    owner.file('key', b'private')\n"
            "    os.kill(os.getpid(), signal.SIGHUP)\n"
            "    print('went on')\n")
    folder = os.path.join(os.path.dirname(__file__), "../qemu")
    # These tests may be running under nohup themselves.
    run = subprocess.run([*before, sys.executable, "-c", code, folder], cwd=tmp_path,
                         preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_DFL),
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    assert (b"KeyboardInterrupt: SIGHUP" in run.stderr, b"went on" in run.stdout) == (ends, not ends)
    assert not (tmp_path / ".lab/sessions/hung").exists()
