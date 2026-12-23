"""Platform faults take precedence even when the guest has already disappeared."""
from pathlib import Path
import shutil
import pytest
import judge
import record


@pytest.mark.parametrize("line", [
    "app: segfault at a12 ip ab error 44 in libc",
    "app: segfault at a12 ip ab error 46 in libc",
    "Kernel panic - not syncing: Attempted to kill init! exitcode=0x0000008b",
])
def test_invalid(tmp_path, line):
    base = Path(__file__).resolve().parents[2] / "results/witness-checks"
    for case in ("1-live", "1-panic"):
        out = shutil.copytree(base / case, tmp_path / case)
        with (out / "console-7.log").open("ab") as f:
            f.write(b"\xff" + line.encode() + b"\n")
        assert judge.judge(out) == "INVALID"


def test_totals():
    assert not judge.platform_faults("app: segfault at a error 4\nerror 44\nsegfault at a error 440")
    totals = judge.totals(["INVALID", "PASS", "FAIL", "INCOMPLETE", "INVALID"])
    assert totals == {"PASS": 1, "FAIL": 1, "INCOMPLETE": 1, "INVALID": 2}


def test_recheck_invalid(tmp_path):
    source = Path(__file__).parent / "sample/run-plain"
    run = shutil.copytree(source, tmp_path / "run-plain")
    with (run / "console-7.log").open("a") as f:
        f.write("segfault at 0 error 46\n")
    record.seal(run)
    assert record.check(run, record.build(tmp_path / "checker")) == ("INVALID", "INVALID")
