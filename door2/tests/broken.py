# SPDX-License-Identifier: Apache-2.0
"""Each change must compile and reach its particular failed assertion."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
changes = [
    ("receiver", "let save = inner.active(self.owner)?;",
     "let save = inner.floors[&self.owner.machine].open.unwrap();",
     "frozen_sender_wakes_on_an_old_stream", "old session wrote"),
    ("receiver", "self.segments.get(&s.index) != Some(&s)", "false",
     "frozen_owner_and_reused_segment", "nc.write(row(A, 1)).is_err()"),
    ("fence", "self.check(&inner, o)?;", "",
     "a_late_open_cannot_lower_the_floor", "late disk open"),
    ("receiver", "inner.seen.contains(&name)", "false",
     "receipt_and_frame_survive_reopen", "left: 3"),
]
with tempfile.TemporaryDirectory(dir=root.parent) as folder:
    copy = Path(folder)
    for name in ["Cargo.toml", "Cargo.lock", "build.rs"]:
        shutil.copyfile(root / name, copy / name)
    shutil.copytree(root / "src", copy / "src")
    (copy / "tests").mkdir()
    shutil.copyfile(root / "tests/receiver.rs", copy / "tests/receiver.rs")
    for file, target, replacement, test, why in changes:
        dest = copy / "src" / (file + ".rs")
        original = dest.read_text()
        if original.count(target) != 1:
            raise SystemExit("missing target " + target)
        dest.write_text(original.replace(target, replacement))
        cmd = ["cargo", "test", "--locked", "--release", "--test", "receiver", "--", "--exact", test]
        result = subprocess.run(cmd, cwd=copy, env=dict(os.environ, TMPDIR=folder,
                                CARGO_TARGET_DIR=str(copy / "target")), text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        dest.write_text(original)
        if not result.returncode or "test " + test + " ... FAILED" not in result.stdout or why not in result.stdout:
            raise SystemExit(result.stdout)
        print("caught", test, why)
