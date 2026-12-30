#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Makes virtax's own test programs from virtax's own source, as virtax's ./check does: `cargo build --workspace`, then `cargo test --workspace`,
# here without starting them. One package is left out, virtax-guest-module: its build wants clang 22, and its two tests start zig.
#
#   build.sh <folder>
#
# The folder has virtax/, the source as virtax published it. Rust (rustup/) and the crates (cargo/) are put beside it, so that a machine can
# have all three at the same place: the tests know files of the source by their whole path. It needs what virtax's ./setup installs, and
# VIRTAX_KERNEL_HEADERS (tests/ci/headers.sh prints it). At the end programs.tsv has a line for each test program, in the order of cargo.
set -euo pipefail
usage() { sed -n '3,/^set -/s/^# \{0,1\}//p' "${BASH_SOURCE[0]}" >&2; exit 2; }
[ $# = 1 ] && [ -f "$1/virtax/Cargo.lock" ] || usage
at=$(cd "$1" && pwd)
export RUSTUP_HOME=$at/rustup CARGO_HOME=$at/cargo CARGO_TARGET_DIR=$at/virtax/target CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cd "$at/virtax"
cargo fetch --locked
cargo build --locked --workspace --exclude virtax-guest-module
cargo test --locked --workspace --exclude virtax-guest-module --no-run --message-format=json > "$at/built.json"
python3 -I - "$at/built.json" > "$at/programs.tsv" << 'PY'
import json
import os
import re
import sys

KINDS = ("lib", "bin", "example", "test")
rows = []
for line in open(sys.argv[1]):
    said = json.loads(line)
    if said.get("reason") == "compiler-artifact" and said["profile"]["test"] and said.get("executable"):
        folder = os.path.dirname(said["manifest_path"])
        package = re.search(r'^name = "([^"]+)"', open(said["manifest_path"]).read(), re.M)[1]
        kind = next((kind for kind in said["target"]["kind"] if kind in KINDS[1:]), "lib")
        rows.append((package, KINDS.index(kind), said["target"]["name"], folder, said["executable"]))
for package, kind, name, folder, program in sorted(rows):
    print(package, KINDS[kind], name, folder, program, sep="\t")
PY
wc -l "$at/programs.tsv"
