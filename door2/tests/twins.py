# SPDX-License-Identifier: Apache-2.0
"""Exercise one broken rule per build, with the same seeds and oracle."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
cases = [
    ("resend-all", "self.made == previous", "previous > 0", "third raw send"),
    ("no-recheck", "gate.start(&self.grant, self.high)?;", "", "late Start|start bypassed"),
    ("own-first", "if h.owner >= self.high.owner", "if { self.high = h; true }", "reused old copy"),
    ("hears-one", "if self.heard == 2", "if self.heard == 1", "heard only one"),
    ("one-vote", "if votes.count_ones() < 2", "if votes.count_ones() < 1", "prepare quorum"),
    ("no-hush", "gate.hush(&self.grant)?;", "", "reset window"),
]
source = (root / "src/vote.rs").read_text()
with tempfile.TemporaryDirectory(dir=root.parent) as folder:
    copy = Path(folder)
    for name in ["Cargo.toml", "Cargo.lock", "build.rs"]:
        shutil.copyfile(root / name, copy / name)
    shutil.copytree(root / "src", copy / "src")
    (copy / "tests").mkdir()
    shutil.copyfile(root / "tests/races.rs", copy / "tests/races.rs")
    for name, target, replacement, why in cases:
        if source.count(target) != 1:
            raise SystemExit(f"expected one change for {name}")
        (copy / "src/vote.rs").write_text(source.replace(target, replacement))
        cmd = ["cargo", "test", "--locked", "--release", "--test", "races", "--", "--nocapture"]
        result = subprocess.run(cmd, cwd=copy, env=dict(os.environ, VOTE_RUNS="128", CARGO_TARGET_DIR=str(copy / "target"),
                                VOTE_SEED="71732096"), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, check=False)
        found = re.search(r"caught run=(\d+) seed=(\d+)", result.stdout)
        if (not result.returncode or "test races ... FAILED" not in result.stdout
                or not found or not re.search(why, result.stdout)):
            raise SystemExit(f"{name} did not fail as expected\n{result.stdout}")
        print(f"caught {name} run={found[1]} seed={found[2]} rule={why}", flush=True)
