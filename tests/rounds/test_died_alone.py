"""When a crash of the server that keeps connections alone counts as expected."""
from contextlib import nullcontext
import json

import pytest

import died
import died_alone


def found(way, **more):
    looks, loader = died.of_the_end("interrupt" if way == "unread" else way), []
    if way == "unread":
        why = died_alone.UNREAD + "/raise/hardware: No such file or directory (os error 2)"
        looks = dict(refused=[], unclear=[why], told=[why])
        loader = ["loaded: Linux", died_alone.NOTE + "this kernel has no mce_panicked", "it ended with 0"]
    return dict(dict(way=way, server=1, protected=True, loader=loader, planted=True, named=True, second_linux=way != "hardware",
                     reset_by_hand=False, login_s=9.0, works=True, looks=looks), **more)


@pytest.mark.parametrize("way", died_alone.WAYS)
def test_what_is_expected(way):
    assert died_alone.as_expected(found(way))
    for wrong in (dict(protected=False), dict(planted=False), dict(named=False), dict(works=False), dict(reset_by_hand=True),
                  dict(second_linux=way == "hardware"), dict(second_linux=None)):
        assert not died_alone.as_expected(found(way, **wrong)), wrong


def test_a_loader_that_does_not_find_the_count_says_so_and_loads():
    good = found("unread")
    no_file = good["looks"]["unclear"]
    for wrong in (dict(loader=[]), dict(loader=good["loader"][:2]), dict(loader=good["loader"][::2]),
                  dict(looks=died.of_the_end("interrupt")), dict(looks=dict(refused=[], unclear=no_file, told=[])),
                  dict(looks=dict(refused=["any"], unclear=no_file, told=no_file)), dict(looks=died.of_the_end("nmi"))):
        assert not died_alone.as_expected(dict(good, **wrong)), wrong


def test_the_words_have_to_be_those_of_the_way():
    other = died.of_the_end("interrupt")
    assert not died_alone.as_expected(found("hardware", looks=other))
    assert not died_alone.as_expected(found("interrupt", looks=died.of_the_end("hardware")))
    # Without a word in `raise status` a person hears nothing of it.
    assert not died_alone.as_expected(found("hardware", looks=dict(died.of_the_end("hardware"), told=[])))


class Alone:
    """Server 1 as it is: after a crash that it went on from it has no second Linux until somebody restarts it."""

    def __init__(self, number):
        self.start, self.back, self.asked = 1, False, []

    def second(self):
        return self.back

    def call(self, action, command, timeout=120):
        if "systemctl reboot" in command:
            self.asked.append("restart")
            self.start, self.back = self.start + 1, False
            raise RuntimeError("ssh failed (255)")
        if "raise status" in command:
            return "" if self.back else "yes"
        if command == died_alone.HIDDEN:
            code = int(self.back)
            return "\n".join([] if code else ["loaded: Linux", died_alone.NOTE + "this kernel has no mce_panicked"]) + f"\nit ended with {code}\n"
        return "active"

    def die(self, way, call):
        self.asked.append(way)
        self.start, self.back = self.start + 1, way != "hardware"


def test_it_is_restarted_after_each_crash_that_it_went_on_from(tmp_path, monkeypatch):
    server = Alone(60)
    monkeypatch.setenv("ALONE", str(tmp_path / "alone-1"))
    monkeypatch.setattr(died, "HIT", server)  # main sets it for good, and the tests after this one need the old one.
    monkeypatch.setattr(died_alone, "Rig", lambda number: server)
    monkeypatch.setattr(died_alone, "boot", lambda rig: rig.start)
    monkeypatch.setattr(died, "boot", lambda rig: rig.start)
    monkeypatch.setattr(died, "ready_to_die", lambda call, way: None)
    monkeypatch.setattr(died, "die", server.die)
    monkeypatch.setattr(died, "wait_for", lambda ask, end: (ask(), None))
    monkeypatch.setattr(died, "came_back", lambda before: (died_alone.clock() if server.start != before else None, None))
    monkeypatch.setattr(died, "both_words", lambda begun: ("", ""))
    monkeypatch.setattr(died, "of_the_fault", lambda way, text: (True, True))
    monkeypatch.setattr(died, "folder_of_the_server", lambda: tmp_path)
    monkeypatch.setattr(died, "status_of_the_server", lambda root: root.name)
    monkeypatch.setattr(died, "looked", lambda after, way: found(way)["looks"])
    monkeypatch.setattr(died, "searched_after", nullcontext)  # test_searched_runs.py is about that.
    (tmp_path / "console.txt").touch()
    assert died_alone.main() == 0
    assert server.asked == ["interrupt", "restart", "interrupt", "restart", "hardware"]
    assert [json.loads((tmp_path / "alone-1" / way / "alone.json").read_text())["protected"] for way in died_alone.WAYS] == [True] * 3
