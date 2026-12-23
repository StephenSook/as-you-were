"""Platform faults take precedence even when the guest has already disappeared."""
from pathlib import Path
import shutil
import pytest
import judge
import record


@pytest.mark.parametrize("line", [
    "app: segfault at a12 ip ab error 44 in libc",
    "app: segfault at a12 ip ab error 46 in libc",
    "app: segfault at a12 ip ab error 45 in libc",
    "app: segfault at 0 ip ab error 57 in libc",
    "traps: app[9] control protection ip:7f sp:7f error:1(near ret) in libc",
    "Kernel panic - not syncing: Attempted to kill init! exitcode=0x0000008b",
])
def test_invalid(played, tmp_path, line):
    for case in ("1-live", "1-panic"):
        out = shutil.copytree(played / case, tmp_path / case)
        with (out / "console-7.log").open("ab") as f:
            f.write(b"\xff" + line.encode() + b"\n")
        assert judge.judge(out) == "INVALID"


def test_totals():
    # Ordinary deaths of a program: bit 6 of the code, the shadow stack, is not set.
    assert not judge.platform_faults("app: segfault at a error 4\nerror 44\nsegfault at a error 440\n"
                                     "segfault at a error 14\nsegfault at a error 34\nsegfault at a error 7")
    totals = judge.totals(["INVALID", "PASS", "FAIL", "INCOMPLETE", "INVALID"])
    assert totals == {"PASS": 1, "FAIL": 1, "INCOMPLETE": 1, "INVALID": 2}


def test_recheck_invalid(tmp_path):
    source = Path(__file__).parents[2] / "results/run-plain"
    run = shutil.copytree(source, tmp_path / "run-plain")
    with (run / "console-7.log").open("a") as f:
        f.write("segfault at 0 error 46\n")
    record.seal(run)
    assert record.check(run, record.build(tmp_path / "checker")) == ("INVALID", "INVALID")
