#!/usr/bin/env bash
# Proves that each check goes green on a clean tree and red on a planted fault.
# selftest.sh <group> runs one group; without a word the three that need no tool but git and shellcheck
# run side by side. The groups rust, zig, module and headers need tools that not every machine has, and
# are run by their jobs.
set -euo pipefail
if [ $# = 0 ]; then
  pids=()
  for g in text history secrets papers; do
    bash "$0" "$g" & pids+=("$!")
  done
  rc=0
  for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
  exit "$rc"
fi
group=$1
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d)
ran=0
bad=0

fresh() { # a small clean repository with this project's checks in it
  repo="$work/$1"
  mkdir -p "$repo/tests/ci" "$repo/docs"
  cp "$here"/*.sh "$here"/*.txt "$repo/tests/ci/"
  cp "$here/../../README.md" "$repo/README.md"
  cp "$here/../../.gitattributes" "$repo/.gitattributes"
  printf 'A limit.\n' > "$repo/docs/LIMITS.md"
  git -C "$repo" init -q -b main
  git -C "$repo" config user.name T
  git -C "$repo" config user.email 1+t@users.noreply.github.com
  git -C "$repo" config core.autocrlf false
  git -C "$repo" add README.md .gitattributes docs tests
  git -C "$repo" commit -qm 'Start'
}

want() { # want <0|1> <text that must be in the output, or -> <name> <command...>
  local code=$1 text=$2 name=$3 rc=0 out
  shift 3
  out=$("$@" 2>&1) || rc=$?
  ran=$((ran + 1))
  if [ "$code" = 0 ] && [ "$rc" = 0 ] && { [ "$text" = - ] || grep -qF -- "$text" <<< "$out"; }; then
    echo "ok   $name"
  elif [ "$code" = 1 ] && [ "$rc" = 1 ] && grep -qF -- "$text" <<< "$out"; then
    echo "ok   $name"
  else
    bad=$((bad + 1))
    printf 'FAIL %s: exit %s\n%s\n' "$name" "$rc" "$out"
  fi
}

text_group() {
  fresh clean
  want 0 - 'text: clean tree' bash "$repo/tests/ci/text.sh" "$repo"

  fresh dash
  printf 'one \xe2\x80\x94 two\n' >> "$repo/README.md"
  want 1 'README.md' 'text: long dash in a tracked file' bash "$repo/tests/ci/text.sh" "$repo"

  fresh untracked
  printf 'a \xe2\x80\x9cquote\xe2\x80\x9d\n' > "$repo/docs/NEW.md"
  want 1 'docs/NEW.md' 'text: curly quote in a file git does not know yet' bash "$repo/tests/ci/text.sh" "$repo"

  fresh ending
  printf 'a\r\nb\r\n' > "$repo/docs/WIN.md"
  want 1 'docs/WIN.md' 'text: Windows line ending' bash "$repo/tests/ci/text.sh" "$repo"

  fresh boast
  printf 'Nobody has done this before.\n' >> "$repo/README.md"
  want 1 'README.md' 'text: a boast' bash "$repo/tests/ci/text.sh" "$repo"

  fresh core
  printf 'The core of virtax is open source.\n' >> "$repo/README.md"
  want 1 'README.md' 'text: wrong word for the licence of the core' bash "$repo/tests/ci/text.sh" "$repo"

  fresh script
  # shellcheck disable=SC2016 # the dollar sign belongs to the planted script
  printf '#!/usr/bin/env bash\nrm $1/x\n' > "$repo/tests/ci/planted.sh"
  want 1 'planted.sh' 'text: a script that shellcheck refuses' bash "$repo/tests/ci/text.sh" "$repo"
}

history_group() {
  fresh clean
  want 0 - 'history: clean tree' bash "$repo/tests/ci/history.sh" "$repo"

  fresh trailer
  git -C "$repo" commit -q --allow-empty -m 'More' -m 'Co-Authored-By: A Tool <a@b.c>'
  want 1 'trailer' 'history: a co-author line' bash "$repo/tests/ci/history.sh" "$repo"

  fresh empty
  git -C "$repo" commit -q --allow-empty -m 'Nothing'
  want 1 'empty commit' 'history: a commit without a change' bash "$repo/tests/ci/history.sh" "$repo"

  fresh address
  printf 'x\n' >> "$repo/docs/LIMITS.md"
  git -C "$repo" -c user.email=someone@example.org commit -qam 'Other address'
  want 1 'address' 'history: another author address' bash "$repo/tests/ci/history.sh" "$repo"

  fresh subject
  printf 'x\n' >> "$repo/docs/LIMITS.md"
  git -C "$repo" commit -qam "$(printf 'x%.0s' $(seq 1 101))"
  want 1 'subject' 'history: a subject over 100 characters' bash "$repo/tests/ci/history.sh" "$repo"
}

secrets_group() {
  fresh clean
  want 0 - 'secrets: clean tree' bash "$repo/tests/ci/secrets.sh" "$repo"

  fresh secret
  # Built from two parts so that this file itself holds no key.
  printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > "$repo/docs/key.md"
  git -C "$repo" add docs/key.md
  git -C "$repo" commit -qm 'Key'
  git -C "$repo" rm -q docs/key.md
  git -C "$repo" commit -qm 'Key gone'
  want 1 'secret' 'secrets: a key that was deleted again' bash "$repo/tests/ci/secrets.sh" "$repo"

  fresh merge
  git -C "$repo" checkout -qb side
  printf 'side\n' > "$repo/docs/side.md"
  git -C "$repo" add docs/side.md
  git -C "$repo" commit -qm 'Side'
  git -C "$repo" checkout -q main
  printf 'main\n' > "$repo/docs/main.md"
  git -C "$repo" add docs/main.md
  git -C "$repo" commit -qm 'Main'
  git -C "$repo" merge -q --no-commit --no-ff side
  printf 'key = "%s%s"\n' 'ghp_' 'R7kQ2mX9vB4nT6wY1zL8cJ5hF3sD0gA2pE7u' > "$repo/docs/key.md"
  git -C "$repo" add docs/key.md
  git -C "$repo" commit -qm 'Merge side'
  want 1 'secret' 'secrets: a key that came in with a merge commit' bash "$repo/tests/ci/secrets.sh" "$repo"

  fresh no-text
  git -C "$repo" update-index --chmod=+x docs/LIMITS.md
  git -C "$repo" commit -qm 'New mode'
  git -C "$repo" mv docs/LIMITS.md docs/limits-2.md
  git -C "$repo" commit -qm 'New name'
  git -C "$repo" rm -qf docs/limits-2.md
  git -C "$repo" commit -qm 'File gone'
  want 0 ', 3 have no text' 'secrets: commits without a line of text' bash "$repo/tests/ci/secrets.sh" "$repo"

  # A gitleaks that is content, but looked at nothing.
  mkdir "$repo/../blind"
  printf '#!/bin/sh\necho "0 commits scanned."\n' > "$repo/../blind/gitleaks"
  chmod +x "$repo/../blind/gitleaks"
  want 1 'gitleaks saw 0 of' 'secrets: commits that gitleaks did not look at' env PATH="$repo/../blind:$PATH" bash "$repo/tests/ci/secrets.sh" "$repo"
}

base() { # a repository that stands for ours right after virtax came in
  fresh "$1"
  local v="$repo/virtax"
  mkdir -p "$v/worker/storage/src" "$v/worker/kernel/c" "$v/sdk"
  cp "$here/../../virtax/REUSE.toml" "$here/../../virtax/LICENSE" "$here/../../virtax/NOTICE" "$v/"
  cp "$here/../../LICENSE" "$here/../../NOTICE" "$here/../../REUSE.toml" "$repo/"
  printf '[workspace]\n' > "$v/Cargo.toml"
  printf 'version = 4\n' > "$v/Cargo.lock"
  printf 'pub fn a() {}\n' > "$v/worker/storage/src/a.rs"
  printf '// SPDX-License-%s: GPL-2.0-only\nint a;\n' Identifier > "$v/worker/kernel/c/main.c"
  printf 'pub fn b() {}\n' > "$v/sdk/b.rs"
  git -C "$repo" add virtax LICENSE NOTICE REUSE.toml
  git -C "$repo" commit -qm 'Import'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  git -C "$repo" add docs/VIRTAX-IMPORT.md
  git -C "$repo" commit -qm 'Note'
}

papers_group() {
  local lic="$here/../licences.sh"

  base clean
  want 0 - 'licences: clean tree' bash "$lic" "$repo"
  want 0 - 'papers: clean tree' bash "$repo/tests/ci/papers.sh" "$repo"

  base changed
  printf 'pub fn c() {}\n' >> "$repo/virtax/worker/storage/src/a.rs"
  want 0 - 'licences: a plain change to the core' bash "$lic" "$repo"

  base relicensed
  # The words are built from two parts so that this script claims no licence of its own.
  printf '// SPDX-License-%s: Apache-2.0\n' Identifier >> "$repo/virtax/worker/storage/src/a.rs"
  want 1 'worker/storage/src/a.rs' 'licences: a core file that says another licence' bash "$lic" "$repo"

  base newfile
  printf '// SPDX-License-%s: Apache-2.0\npub fn d() {}\n' Identifier > "$repo/virtax/worker/storage/src/d.rs"
  want 1 'worker/storage/src/d.rs' 'licences: a new core file under our licence' bash "$lic" "$repo"

  base table
  printf '\n[[annotations]]\npath = "**"\n' >> "$repo/virtax/REUSE.toml"
  want 1 'virtax/REUSE.toml' 'licences: a changed table of virtax' bash "$lic" "$repo"

  base notice
  grep -v 'Required Notice' "$repo/LICENSE" > "$repo/LICENSE.new"
  mv "$repo/LICENSE.new" "$repo/LICENSE"
  want 1 'Required Notice' 'licences: the notice line is gone' bash "$lic" "$repo"

  base words
  printf 'The core of virtax is open source.\n' >> "$repo/docs/LIMITS.md"
  want 1 'docs/LIMITS.md' 'licences: the wrong word for the core' bash "$lic" "$repo"

  base module
  mkdir -p "$repo/raise/kernel"
  printf '#include <linux/module.h>\nMODULE_LICENSE("GPL");\n' > "$repo/raise/kernel/m.c"
  want 1 'raise/kernel/m.c' 'licences: our kernel code without its licence line' bash "$lic" "$repo"

  base lock
  git -C "$repo" rm -q virtax/Cargo.lock
  want 1 'Cargo.toml has no lock file' 'papers: a lock file is missing' bash "$repo/tests/ci/papers.sh" "$repo"

  base limits
  sed -i 's/^## Limits/## Other/' "$repo/README.md"
  want 1 'Limits' 'papers: the front page names no limits' bash "$repo/tests/ci/papers.sh" "$repo"

  # A workspace of its own keeps its own lock file: the one of the workspace above does not stand for it.
  base inner
  mkdir -p "$repo/virtax/worker/ebpf"
  printf '[workspace]\n\n[package]\nname = "planted"\n' > "$repo/virtax/worker/ebpf/Cargo.toml"
  want 1 'virtax/worker/ebpf/Cargo.toml has no lock file' 'papers: the lock file of an inner workspace is missing' \
    bash "$repo/tests/ci/papers.sh" "$repo"

  base gomod
  mkdir -p "$repo/tool/inner"
  printf 'module a\n' > "$repo/tool/go.mod"
  : > "$repo/tool/go.sum"
  printf 'module b\n\nrequire x v1.0.0\n' > "$repo/tool/inner/go.mod"
  want 1 'tool/inner/go.mod has no lock file' 'papers: a Go module without its own checksum file' \
    bash "$repo/tests/ci/papers.sh" "$repo"

  # The import test must see one changed byte of virtax.
  repo="$work/import"
  git -c advice.detachedHead=false clone -q --no-local "$here/../.." "$repo"
  git -C "$repo" config user.name T
  git -C "$repo" config user.email 1+t@users.noreply.github.com
  git -C "$repo" config core.autocrlf false
  # Our own changes to virtax do not count here: the planted one stands on the folder as it was imported.
  local start
  # shellcheck disable=SC2016 # the backticks are part of the page
  start=$(grep -oE '^Import commit: `[0-9a-f]{40}`' "$repo/docs/VIRTAX-IMPORT.md" | grep -oE '[0-9a-f]{40}')
  git -C "$repo" rm -rq virtax
  git -C "$repo" checkout -q "$start" -- virtax
  printf 'x\n' >> "$repo/virtax/NOTICE"
  git -C "$repo" add -A virtax
  git -C "$repo" commit -qm 'Planted change'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
  want 1 '2395 files, 2 different' 'import: one changed file of virtax' bash "$repo/tests/import.sh"
}

plant_ebpf() { # an eBPF program as virtax has them: a workspace of its own whose program has no tests
  local e="$repo/virtax/worker/ebpf"
  mkdir -p "$e/src"
  printf '[workspace]\n\n[package]\nname = "planted-ebpf"\nedition = "2024"\n\n[[bin]]\nname = "planted-ebpf"\npath = "src/main.rs"\ntest = false\n' > "$e/Cargo.toml"
  printf 'fn main() {}\n' > "$e/src/main.rs"
  (cd "$e" && cargo generate-lockfile --offline -q)
}

dep_commit() { # dep_commit <text>: one more commit in the planted library that comes through git
  printf '// %s\npub fn v() {}\n' "$1" > "$dep/src/lib.rs"
  git -C "$dep" add -A
  git -C "$dep" -c user.name=T -c user.email=t@users.noreply.github.com commit -qm "$1"
}

plant_dep() { # plant_dep <member>: that member gets a library from a git repository on this disk
  dep="$work/dep-$1-$ran"
  mkdir -p "$dep/src"
  printf '[package]\nname = "planted-dep"\nedition = "2024"\n' > "$dep/Cargo.toml"
  git -C "$dep" init -q
  dep_commit one
  printf 'planted-dep = { git = "file://%s" }\n' "$dep" >> "$repo/virtax/$1/Cargo.toml"
}

rust_base() { # rust_base <name> [plant...]: virtax with two crates, one of which has a test that fails, and ours
  fresh "$1"
  export CARGO_TARGET_DIR="$work/target-$1"
  local v="$repo/virtax" c
  mkdir -p "$v/a/src" "$v/b/src" "$repo/raise/src"
  cp "$here/../../virtax/rust-toolchain.toml" "$v/"
  printf '[workspace]\nresolver = "3"\nmembers = ["a", "b"]\nexclude = ["worker/ebpf"]\n' > "$v/Cargo.toml"
  for c in a b; do
    printf '[package]\nname = "planted-%s"\nedition = "2024"\n\n[dependencies]\n' "$c" > "$v/$c/Cargo.toml"
  done
  printf '#[test]\nfn works() {}\n' > "$v/a/src/lib.rs"
  printf '#[test]\nfn broken() {\n    panic!("planted");\n}\n' > "$v/b/src/lib.rs"
  printf '[package]\nname = "planted-ours"\nedition = "2024"\n\n[dependencies]\n\n[workspace]\n' > "$repo/raise/Cargo.toml"
  printf '#[test]\nfn works() {}\n' > "$repo/raise/src/lib.rs"
  shift
  if [ $# -gt 0 ]; then "$@"; fi
  (cd "$v" && cargo generate-lockfile -q)
  (cd "$repo/raise" && RUSTUP_TOOLCHAIN=$(sed -n 's/^channel *= *"\(.*\)"/\1/p' "$v/rust-toolchain.toml") cargo generate-lockfile --offline -q)
  git -C "$repo" add virtax raise
  git -C "$repo" commit -qm 'Import'
  # shellcheck disable=SC2016 # the backticks are part of the page
  printf 'Import commit: `%s`\n' "$(git -C "$repo" rev-parse HEAD)" > "$repo/docs/VIRTAX-IMPORT.md"
}

rust_group() {
  local rust="$here/rust.sh"

  rust_base clean
  want 0 - 'rust: clean tree, the unchanged crate with the failing test is left alone' bash "$rust" "$repo"

  rust_base format
  printf 'pub fn  a() {}\n' >> "$repo/raise/src/lib.rs"
  want 1 'Diff in' 'rust: our code is not formatted' bash "$rust" "$repo"

  rust_base lint
  printf '\npub fn a() {\n    let unused = 1;\n}\n' >> "$repo/raise/src/lib.rs"
  want 1 'unused variable' 'rust: a warning in our code' bash "$rust" "$repo"

  rust_base failing
  printf '\n#[test]\nfn broken() {\n    panic!("planted");\n}\n' >> "$repo/raise/src/lib.rs"
  want 1 'planted' 'rust: a failing test of ours' bash "$rust" "$repo"

  rust_base ignored
  printf '\n#[test]\n#[ignore]\nfn silent() {}\n' >> "$repo/raise/src/lib.rs"
  want 1 'without a reason' 'rust: a test of ours ignored in silence' bash "$rust" "$repo"

  rust_base changed
  printf '// changed\n' >> "$repo/virtax/b/src/lib.rs"
  want 1 'planted' 'rust: a changed crate of virtax is found and tested' bash "$rust" "$repo"

  rust_base ebpf plant_ebpf
  rm -r "$repo/raise" # no test of ours, so that none can stand in for the program
  printf '// changed\n' >> "$repo/virtax/worker/ebpf/src/main.rs"
  want 0 - 'rust: a change to an eBPF program only, which can have no tests' bash "$rust" "$repo"

  rust_base shared
  printf '\n[profile.dev]\ndebug = 0\n' >> "$repo/virtax/Cargo.toml"
  want 1 'planted' 'rust: a changed build file of the whole workspace selects every crate' bash "$rust" "$repo"

  local which
  for which in b a; do
    rust_base "library-$which" plant_dep "$which"
    dep_commit two
    (cd "$repo/virtax" && cargo update -q -p planted-dep)
    if [ "$which" = b ]; then
      want 1 'planted' 'rust: a new version of a library selects the crate that uses it' bash "$rust" "$repo"
    else
      want 0 - 'rust: a new version of a library leaves a crate alone that does not use it' bash "$rust" "$repo"
    fi
  done

  rust_base stray
  mkdir -p "$repo/door2"
  printf 'fn main() {}\n' > "$repo/door2/main.rs"
  want 1 'door2/main.rs' 'rust: a Rust file that no build knows' bash "$rust" "$repo"
}

zig_base() {
  fresh "$1"
  mkdir -p "$repo/virtax/worker/kernel/zig"
  cp "$here/../../virtax/setup" "$repo/virtax/"
  cp "$here/../../virtax/worker/kernel/build.rs" "$repo/virtax/worker/kernel/"
  printf 'test "works" {}\n' > "$repo/virtax/worker/kernel/zig/a.zig"
}

zig_group() {
  local zig="$here/zig.sh"

  zig_base clean
  want 0 - 'zig: clean tree' bash "$zig" "$repo"

  zig_base format
  printf 'const  a = 1;\n' >> "$repo/virtax/worker/kernel/zig/a.zig"
  want 1 'zig fmt' 'zig: a file that is not formatted' bash "$zig" "$repo"

  zig_base failing
  printf '\ntest "broken" {\n    return error.Planted;\n}\n' >> "$repo/virtax/worker/kernel/zig/a.zig"
  want 1 'Planted' 'zig: a failing test' bash "$zig" "$repo"

  zig_base empty
  printf 'const a = 1;\n' > "$repo/virtax/worker/kernel/zig/a.zig"
  want 1 'no Zig test ran' 'zig: nothing to test' bash "$zig" "$repo"

  zig_base version
  sed -i 's/^zig_version=.*/zig_version=0.0.1/' "$repo/virtax/setup"
  want 1 'pins Zig 0.0.1' 'zig: another version than the pinned one' bash "$zig" "$repo"
}

module_group() {
  local module="$here/module.sh"

  local other="$work/other-headers"
  mkdir -p "$other/include/config"
  echo '6.17.0-1-planted' > "$other/include/config/kernel.release"
  want 1 'not the pinned kernel' 'module: headers of another kernel' env "AYW_HEADERS=$other" bash "$module" "$here/../.."

  # One headers tree for the two builds that follow.
  local headers
  headers=${AYW_HEADERS:-$(bash "$here/headers.sh")}
  repo="$work/broken"
  mkdir -p "$repo"
  cp -R "$here/../../virtax" "$repo/virtax"
  git -C "$repo" init -q
  printf '#error planted\n' >> "$repo/virtax/worker/kernel/c/heap.c"
  want 1 'planted' 'module: a fault in the C of the module' env "AYW_HEADERS=$headers" bash "$module" "$repo"

  repo="$work/own"
  mkdir -p "$repo/kept"
  cp -R "$here/../../virtax" "$repo/virtax"
  git -C "$repo" init -q
  printf 'obj-m := planted.o\n' > "$repo/kept/Kbuild"
  printf '#include <linux/module.h>\nstatic int __init planted_init(void) { return 0; }\nmodule_init(planted_init);\nMODULE_LICENSE("GPL");\n' > "$repo/kept/planted.c"
  want 0 - 'module: a module of our own is found and built' env "AYW_HEADERS=$headers" bash "$module" "$repo"
}

headers_base() { # a copy of headers.sh with a planted package in a folder of this disk in place of Ubuntu's
  local h="$work/headers-$1"
  mkdir -p "$h/from" "$h/package/DEBIAN" "$h/package/usr/src/linux-headers-planted-1"
  printf 'Package: planted\nVersion: 1\nArchitecture: all\nMaintainer: T\nDescription: planted\n' > "$h/package/DEBIAN/control"
  : > "$h/package/usr/src/linux-headers-planted-1/Makefile"
  dpkg-deb --root-owner-group --build "$h/package" "$h/from/planted.deb" > /dev/null
  printf 'release planted-1\npackage planted.deb %s\n' "$(sha256sum "$h/from/planted.deb" | cut -d' ' -f1)" > "$h/kernel.txt"
  cp "$here/fetch.sh" "$h/"
  sed "s|https://launchpad.net/ubuntu/+archive/primary/+files|file://$h/from|" "$here/headers.sh" > "$h/headers.sh"
  get=(env "AYW_KERNEL_CACHE=$h/cache" bash "$h/headers.sh")
  at=$h
}

headers_group() {
  local at get

  headers_base clean
  want 0 - 'headers: a new private folder' "${get[@]}"
  want 0 - 'headers: the cached package again' "${get[@]}"

  headers_base open
  mkdir -m 0777 "$at/cache"
  chmod 0777 "$at/cache"
  want 1 'not private' 'headers: a folder that others may write' "${get[@]}"

  headers_base link
  mkdir -m 0700 "$at/real"
  ln -s real "$at/cache"
  want 1 'not private' 'headers: a folder that is a link' "${get[@]}"

  headers_base planted
  mkdir -m 0700 "$at/cache"
  echo keep > "$at/victim"
  ln -s ../victim "$at/cache/planted.deb"
  # shellcheck disable=SC2016 # the inner shell expands these
  want 0 - 'headers: a link at the name of a package is replaced, not written through' \
    bash -c '"${@:2}" > /dev/null && [ "$(cat "$1")" = keep ]' - "$at/victim" "${get[@]}"

  headers_base wrong
  echo 'not the package' > "$at/from/planted.deb"
  want 1 'FAILED' 'headers: a package with another checksum' "${get[@]}"
  want 0 - 'headers: and it is not left in the folder' test ! -e "$at/cache/planted.deb"
}

tools_group() { # a download from one of several places, without the network
  local d="$work/from" sum port server
  mkdir -p "$d"
  echo 'the file' > "$d/right"
  echo 'another file' > "$d/wrong"
  sum=$(sha256sum "$d/right" | cut -d' ' -f1)
  # shellcheck disable=SC2016 # the inner shell expands these
  local any=(bash -c '. "$1"; shift; fetch_any "$@"' - "$here/fetch.sh" "$sum" "$d/got")
  want 0 "not from file://$d/wrong" 'tools: a missing place and a wrong file are passed over' \
    "${any[@]}" "file://$d/none" "file://$d/wrong" "file://$d/right"
  want 0 - 'tools: and the file taken is the right one' cmp "$d/got" "$d/right"
  rm "$d/got"
  want 1 'FAILED' 'tools: a wrong file is refused' "${any[@]}" "file://$d/wrong"
  want 0 - 'tools: and it is not left behind' test ! -e "$d/got"

  # A server that sends its first bytes and then nothing: the download ends and the next place is asked.
  python3 - "$work/port" <<'PY' &
import socket, sys, time
s = socket.socket()
s.bind(('127.0.0.1', 0))
s.listen()
open(sys.argv[1], 'w').write(str(s.getsockname()[1]))
held = []
while True:
    c, _ = s.accept()
    c.recv(4096)
    open(sys.argv[1] + '.asked', 'w').write('asked')
    c.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 1000000\r\n\r\nstart')
    held.append(c)
PY
  server=$!
  for _ in $(seq 1 100); do
    [ -s "$work/port" ] && break
    sleep 0.1
  done
  port=$(cat "$work/port")
  want 0 "not from http://127.0.0.1:$port/file" 'tools: a stalled transfer is given up and the next place asked' \
    env AYW_STALL_SECONDS=2 timeout 60 "${any[@]}" "http://127.0.0.1:$port/file" "file://$d/right"
  want 0 - 'tools: and that place was really asked' test -s "$work/port.asked"
  kill "$server"
}

case $group in
  tools)
    planned=6
    tools_group
    ;;
  headers)
    planned=7
    headers_group
    ;;
  rust)
    planned=11
    rust_group
    ;;
  zig)
    planned=5
    zig_group
    ;;
  module)
    planned=3
    module_group
    ;;
  papers)
    planned=14
    papers_group
    ;;
  text)
    planned=7
    text_group
    ;;
  history)
    planned=5
    history_group
    ;;
  secrets)
    planned=5
    secrets_group
    ;;
  *)
    echo "no group called $group"
    exit 1
    ;;
esac

echo "$group: $ran of $planned checks of the check ran, $bad wrong"
[ "$ran" = "$planned" ] && [ "$bad" = 0 ]
