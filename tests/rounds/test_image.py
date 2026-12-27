"""The guest's disk: prepared on the server, or fetched. A server without a network has to say so."""
import json

import pytest

import run
from virtax import NoImage, Rig


class Server(Rig):
    """Only the answers about disks. `held` is the image of the prepared disk, if there is one."""

    def __init__(self, held=None, ready=True, network=True):
        super().__init__(7)
        self.held, self.ready, self.network, self.asked = held, ready, network, []

    def call(self, action, *args, timeout=120):
        assert action == "ssh" and "python.disk" in args[0]
        return "dsk_prepared\n" if self.held else ""

    def vx(self, *args, timeout=60):
        self.asked.append((args[:2], timeout))
        if args[:2] == ("disk", "get"):
            image = self.held if args[2] == "dsk_prepared" else self.image
            return json.dumps(dict(id=args[2], ready=self.ready, says=dict(image=image)))
        assert args[:2] == ("disk", "wait")
        if not self.network:
            raise RuntimeError("vx disk wait")
        return ""

    def make(self, owner, kind, *args, command=()):
        self.asked.append(((kind, args[0]), args[1]))
        return dict(id="dsk_new")


def test_a_prepared_disk_needs_no_network():
    rig = Server(held=Rig.image, network=True)
    assert rig.disk(None) == "dsk_new"
    assert (("disk", "copy"), "dsk_prepared") in rig.asked
    assert not [a for a, _ in rig.asked if a == ("disk", "from-image")]


@pytest.mark.parametrize("place", ["public.ecr.aws/docker/library", "mirror.gcr.io/library"])
def test_a_prepared_disk_from_another_place(place):
    """The hash names the bytes, the place only where they were fetched."""
    rig = Server(held=Rig.image.replace("docker.io/library", place))
    assert rig.held != Rig.image and rig.disk(None) == "dsk_new"
    assert (("disk", "copy"), "dsk_prepared") in rig.asked


@pytest.mark.parametrize("held,ready", [
    (Rig.image[:-1] + "0", True), (Rig.image.split("@")[0], True), (Rig.image, False)])
def test_a_prepared_disk_of_something_else(held, ready):
    """The image is named by its hash. A disk of another one, or a half made one, is not used."""
    rig = Server(held=held, ready=ready)
    with pytest.raises(NoImage, match="python.disk"):
        rig.disk(None)
    assert not [a for a, _ in rig.asked if a == ("disk", "copy")]


def test_no_disk_and_no_network(tmp_path, monkeypatch, capsys):
    rig = Server(network=False)
    with pytest.raises(NoImage, match="no network"):
        rig.disk(None)
    # Not longer than a fetch needs.
    assert all(t <= 120 for (_, what), t in rig.asked if what == "wait")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run, "locked_server", lambda rig: (_ for _ in ()).throw(NoImage("say this")))
    monkeypatch.setattr("sys.argv", ["run.py", "--rig", "qemu", "--suite", "A", "--rounds", "1",
                                     "--server", "7", "--run", "none"])
    assert run.main() == 2
    assert "say this" in capsys.readouterr().out
