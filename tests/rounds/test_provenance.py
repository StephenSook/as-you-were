"""Which programs ran. A round of an unknown program shows nothing about this one."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

import judge
import run
import virtax
from conftest import change, form_5, play
from judge import sha

OTHER, COMMIT = "9" * 64, re.compile("[0-9a-f]{40}")


def ran(mutate):
    return lambda path: change(path, "meta.json", lambda rows: mutate(rows[0]["provenance"]))


def program(name, value):
    """Another content, or with None no such file, wherever it lies."""
    def mutate(p):
        found = [path for path in p["programs"] if path.rsplit("/", 1)[1] == name]
        assert found
        for path in found:
            p["programs"].update({path: value})
            if value is None:
                del p["programs"][path]
    return ran(mutate)


# What was done to a round that passes, whether that matters without a second Linux too, and the reason.
HOLES = {
    "nothing is said": (lambda path: change(path, "meta.json", lambda rows: rows[0].pop("provenance")), True,
                        "missing_provenance"),
    "no commit": (ran(lambda p: p.update(commit="0" * 39)), True, "missing_provenance"),
    "the scripts are not those of the commit": (ran(lambda p: p.update(clean=False)), True, "changed_tree"),
    "a tree without git": (ran(lambda p: p.update(clean=None)), True, "missing_provenance"),
    "a judge is not named": (ran(lambda p: p["source_sha256"].pop("recheck.go")), True, "missing_provenance"),
    "the server's driver is not named": (ran(lambda p: p["source_sha256"].pop("../qemu/server.sh")), True,
                                         "missing_provenance"),
    "a script without a hash": (ran(lambda p: p["source_sha256"].update({"run.py": "none"})), True, "missing_provenance"),
    "another driver": (ran(lambda p: p.update(driver=OTHER)), True, "missing_provenance"),
    "no monitor on the drive": (program("virtax-vmm", None), True, "missing_provenance"),
    "a program without a hash": (program("virtax-worker", "none"), True, "missing_provenance"),
    "no worker runs": (ran(lambda p: p["running"].pop("virtax-worker")), True, "missing_provenance"),
    "a monitor that cannot be read": (ran(lambda p: p["running"].update({"virtax-vmm": []})), True, "missing_provenance"),
    "the machine ran on another server": (ran(lambda p: p.update(node="another")), True, "other_server"),
    "a server that does not say its name": (ran(lambda p: p.update(node=None)), True, "missing_provenance"),
    "a program of ours is not there": (program("raise-next", None), False, "missing_provenance"),
    "a program of ours of another build": (program("raise-net", OTHER), False, "other_programs"),
    "a monitor of another build on the drive": (program("virtax-vmm", OTHER), False, "other_programs"),
    "one monitor from before an update": (ran(lambda p: p["running"]["virtax-vmm"].append(OTHER)), False,
                                          "other_programs"),
    "another module": (ran(lambda p: p["running"].update(virtax_host=[OTHER])), False, "other_programs"),
    "a module that does not say what it is": (ran(lambda p: p["running"].pop("virtax_host")), False, "missing_provenance"),
    "no list of what was made together": (ran(lambda p: p.update(release=None)), False, "missing_provenance"),
    "a list without the module": (ran(lambda p: p["release"].pop("virtax_host")), False, "missing_provenance"),
    "no second Linux": (ran(lambda p: p.update(second=None)), False, "missing_provenance"),
    "a second Linux that was loaded before the last start": (
        ran(lambda p: p["second"].update(boot="0" * 8 + p["second"]["boot"][8:])), False, "missing_provenance"),
    "an image without a hash": (ran(lambda p: p["programs"].pop(p["second"]["image"])), False, "missing_provenance"),
    "a kernel without a hash": (ran(lambda p: p["second"].update(kernel="none")), False, "missing_provenance"),
}


@pytest.mark.parametrize("takeover,hole", [(True, hole) for hole in HOLES] + [
    (False, hole) for hole, (_, plain, _) in HOLES.items() if plain])
def test_a_round_of_unknown_programs(played, recovered, tmp_path, replay, hole, takeover):
    raw = shutil.copytree(recovered / "1-panic" if takeover else played / "1-live", tmp_path / "raw")
    assert replay(raw)[0] == "PASS"
    spoil, _, reason = HOLES[hole]
    spoil(raw)
    assert replay(raw) == ("INCOMPLETE", reason)
    form_5(raw)  # Such a round never said it, and is judged by what it says.
    assert replay(raw)[0] == "PASS"


def test_a_program_of_the_release_that_this_server_does_not_need(recovered, tmp_path, replay):
    raw = shutil.copytree(recovered / "1-panic", tmp_path / "raw")
    ran(lambda p: p["release"].update({"virtax-tool": OTHER}))(raw)
    assert replay(raw)[0] == "PASS"


def test_the_loaded_second_linux_is_that_of_this_start(recovered):
    meta = json.loads((recovered / "1-panic/meta.json").read_text())
    assert meta["provenance"]["second"]["boot"] == meta["server_boot_before"]


def test_a_control_after_a_comeback(tmp_path, replay):
    """No second Linux is loaded then, and a round without a crash needs none."""
    root = play(tmp_path, 1, "live", takeover=True, prepare=lambda rig: setattr(rig, "loaded", False))
    meta = json.loads((root / "1-live/meta.json").read_text())
    assert meta["provenance"]["second"] is None and replay(root / "1-live") == ("PASS", "no_crash_continuous")


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "tree"
    for name in ("tests/rounds/run.py", "raise/first.rs", ".gitignore"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("*.log\n" if name == ".gitignore" else "one\n")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "-c", "user.name=a", "-c", "user.email=a@example.org", "commit", "-q", "-m", "one")
    return root


def git(root, *words):
    return subprocess.run(["git", "-C", root, *words], check=True, capture_output=True, text=True).stdout.strip()


@pytest.mark.parametrize("name,text,clean", [
    (None, None, True), ("results/one/meta.json", "{}", True), ("tests/rounds/some.log", "", True),
    ("tests/rounds/run.py", "two\n", False), ("raise/first.rs", None, False), ("tests/rounds/json.py", "", False),
    ("virtax/new.rs", "", False)])
def test_whether_the_scripts_are_those_of_the_commit(tree, monkeypatch, name, text, clean):
    if text is not None:
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text)
    elif name:
        (tree / name).unlink()
    monkeypatch.chdir("/")  # It is asked about the scripts, not about the folder in which they were started.
    monkeypatch.setenv("AYW_COMMIT", "1" * 40)
    assert run.origin(tree) == (git(tree, "rev-parse", "HEAD"), clean)


def test_a_folder_inside_of_another_repository(tree, monkeypatch):
    """Its commit says nothing about scripts that were only copied into it."""
    inner = tree / "copy"
    inner.mkdir()
    monkeypatch.setenv("AYW_COMMIT", "1" * 40)
    assert run.origin(inner) == ("1" * 40, None)
    monkeypatch.delenv("AYW_COMMIT")
    with pytest.raises(ValueError, match="commit"):
        run.origin(inner)


def test_a_tree_of_somebody_else(tree, tmp_path, monkeypatch):
    """git refuses it, because its settings can name programs. It is let into this one folder, and starts none of them."""
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")  # git's own word for its tests.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")  # A public computer lets git into every folder.
    ran = tmp_path / "ran"
    with (tree / ".git/config").open("a") as f:
        f.write(f'[core]\n\tfsmonitor = "touch {ran}; false"\n')
    with pytest.raises(subprocess.CalledProcessError):
        git(tree, "status")
    commit, clean = run.origin(tree)
    assert COMMIT.fullmatch(commit) and clean is True and not ran.exists()
    script = tree / "tests/rounds/which-tree.sh"
    shutil.copy(Path(run.__file__).with_name("which-tree.sh"), script)
    said = subprocess.run(["bash", script, "--commit"], check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["bash", script], check=True, capture_output=True)
    assert said == commit and not ran.exists()


def test_every_script_of_a_round_is_named():
    named = run.sources()
    assert judge.SCRIPTS <= named.keys()
    for name in ("../qemu/server.sh", "../qemu/session.py", "../metal/server.sh", "guest.sh", "port.sh"):
        assert named[name] == sha((Path(run.__file__).parent / name).read_bytes())


class Local(virtax.Rig):
    """This computer, with a folder in the place of its root."""

    def __init__(self, root):
        super().__init__(7)
        self.root = root

    def call(self, action, *args, timeout=120):
        assert action == "ssh"
        return subprocess.run(["sh", "-c", args[0]], check=True, capture_output=True, text=True, timeout=timeout,
                              env=dict(os.environ, AYW_ROOT=str(self.root))).stdout


def test_what_the_server_says_of_its_programs(tmp_path):
    def put(name, text):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return sha(text.encode())
    vmm, old, tool = put("usr/local/bin/virtax-vmm", "new"), put("old/virtax-vmm", "old"), put("usr/lib/raise/raise", "r")
    put("usr/local/bin/other", "not ours")
    vx = put("usr/local/bin/vx", "vx")
    image = put("root/raise/second.img", "image")
    put("usr/lib/raise/release", f"{vmm}  virtax-vmm\n{tool}  raise\n")
    for pid, target in (("1", "sbin/init"), ("20", "usr/local/bin/virtax-vmm"), ("21", "old/virtax-vmm"),
                        ("22", "usr/local/bin/virtax-vmm")):
        (tmp_path / "proc" / pid).mkdir(parents=True)
        os.symlink(tmp_path / target, tmp_path / "proc" / pid / "exe")
    rig = Local(tmp_path)
    said = rig.programs()
    assert said["second"] is None and said["release"] == {"virtax-vmm": vmm, "raise": tool}
    assert said["running"].pop("virtax-vmm") == sorted([vmm, old])
    assert said["programs"]["/usr/local/bin/vx"] == vx
    assert said["programs"]["/usr/local/bin/virtax-vmm"] == vmm and said["programs"]["/usr/lib/raise/raise"] == tool
    assert not [name for name in said["programs"] if name.endswith("other") or name.startswith("/old")]
    put("run/raise/load.json", json.dumps(dict(
        boot="b", kernel=dict(path="/boot/k", sha256="k"), initramfs=dict(path="/root/raise/second.img", sha256="i"))))
    said = rig.programs()
    assert said["second"] == dict(boot="b", kernel="k", image="/root/raise/second.img", loaded="i")
    assert said["programs"]["/root/raise/second.img"] == image
    assert said["node"] is None
    put("etc/virtax/worker.toml", '[common]\nnode_key = "a secret"\n\n[own]\nname = "worker-7"\nat = "127.0.0.1"\n')
    said = rig.programs()
    assert said["node"] == "worker-7" and "a secret" not in json.dumps(said)
    (tmp_path / "usr/lib/raise/release").unlink()
    assert rig.programs()["release"] is None
