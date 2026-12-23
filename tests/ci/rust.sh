#!/usr/bin/env bash
# Format, lints and tests for our own Rust and for every crate of virtax that we changed. Both are
# found here: our workspaces are those of the Cargo.toml files outside virtax/, and a virtax crate
# counts as changed when a file in it differs from the import commit. virtax is always format-checked.
# Tests that are marked as ignored do not run here; ours must say why they are.
set -euo pipefail
cd "${1:-$(dirname "${BASH_SOURCE[0]}")/../..}"
repo=$PWD
stop() { echo "$1"; exit 1; }

python=$(command -v python3 || command -v python)
found=$("$python" - <<'PY'
import json, re, subprocess, sys
from pathlib import Path

root = Path.cwd().resolve()

def git(*words):
    out = subprocess.run(['git', '-c', 'core.quotePath=false', *words], check=True, capture_output=True)
    return out.stdout.decode('utf-8', 'replace').splitlines()

def metadata(manifest):
    manifest = Path(manifest).resolve()
    out = subprocess.run(['cargo', 'metadata', '--no-deps', '--format-version', '1', '--manifest-path', str(manifest)],
                         capture_output=True, cwd=manifest.parent)
    if out.returncode:
        sys.exit(f'cargo cannot read {manifest}: {out.stderr.decode()}')
    return json.loads(out.stdout)

def under(path):
    return Path(path).resolve().relative_to(root).as_posix()

start = re.search(r'^Import commit: `([0-9a-f]{40})`', Path('docs/VIRTAX-IMPORT.md').read_text(), re.M)
if not start:
    sys.exit('docs/VIRTAX-IMPORT.md names no import commit')
start = start.group(1)

known = git('ls-files', '--cached', '--others', '--exclude-standard')
manifests = [p for p in known if p.endswith('Cargo.toml') and not p.startswith('virtax/') and Path(p).is_file()]
workspaces = sorted({under(metadata(m)['workspace_root']) for m in manifests})
for w in workspaces:
    print(f'ours\t{w}\t-')
for p in known:
    if p.endswith('.rs') and not p.startswith('virtax/') and Path(p).is_file():
        if not any(Path(m).parent in Path(p).parents for m in manifests):
            sys.exit(f'{p} belongs to no Cargo.toml, so nothing would check it')

changed = git('diff', '--name-only', '--no-renames', start, '--', 'virtax')
changed += git('ls-files', '--others', '--exclude-standard', '--', 'virtax')
crates = {}
for p in changed:
    for folder in Path(p).parents:
        manifest = folder / 'Cargo.toml'
        if folder == Path('.'):
            break
        if manifest.is_file() and re.search(r'^\[package\]', manifest.read_text(), re.M):
            crates[manifest.as_posix()] = None
            break
    else:
        continue
for manifest in sorted(crates):
    data = metadata(manifest)
    name = next(p['name'] for p in data['packages'] if Path(p['manifest_path']).resolve() == Path(manifest).resolve())
    print(f'virtax\t{under(data["workspace_root"])}\t{name}')
if not crates and any(p.endswith('.rs') for p in changed):
    sys.exit('Rust files of virtax are changed, but no crate was found for them')
PY
) || stop "$found"

channel=$(sed -n 's/^channel *= *"\(.*\)"/\1/p' virtax/rust-toolchain.toml)
[ -n "$channel" ] || stop 'virtax/rust-toolchain.toml names no channel'
# A folder with no toolchain file of its own or above it is built with virtax's Rust.
toolchain() {
  local dir=$PWD
  while [ "$dir" != "$repo" ] && [ "$dir" != / ]; do
    if [ -f "$dir/rust-toolchain.toml" ] || [ -f "$dir/rust-toolchain" ]; then return; fi
    dir=$(dirname "$dir")
  done
  export RUSTUP_TOOLCHAIN=$channel
}

log=$(mktemp)
run_tests() { # run_tests <ours|virtax> <cargo test arguments...>
  local whose=$1 bare
  shift
  cargo test --locked "$@" 2>&1 | tee -a "$log" || stop "tests failed in $PWD"
  if [ "$whose" = ours ]; then
    bare=$(grep -E '^test .* \.\.\. ignored$' "$log" || true)
    [ -z "$bare" ] || stop "$bare"$'\n''^ tests of ours that are ignored without a reason'
  fi
}
check() { # check <ours|virtax> <workspace> <package arguments...>
  local whose=$1 where=$2
  shift 2
  (
    cd "$where"
    toolchain
    echo "== $where: $(rustc --version), $(cargo clippy --version)"
    if [[ $where == *ebpf* ]]; then
      cargo fmt --all --check || stop "not formatted: $where"
      cargo clippy --release --locked -- -D warnings || stop "clippy refuses $where"
    else
      [ "$whose" = virtax ] || cargo fmt --all --check || stop "not formatted: $where"
      cargo clippy --locked "$@" --all-targets -- -D warnings || stop "clippy refuses $where"
      run_tests "$whose" "$@"
    fi
  )
}

(cd virtax && RUSTUP_TOOLCHAIN=$channel cargo fmt --all --check) || stop 'not formatted: virtax'
formatted=$(cd virtax && RUSTUP_TOOLCHAIN=$channel cargo metadata --no-deps --format-version 1 | "$python" -c 'import json, sys; print(len(json.load(sys.stdin)["packages"]))')
[ "$formatted" -ge 1 ] || stop 'no crate of virtax was format-checked'

ours=0
declare -A theirs=()
while IFS=$'\t' read -r kind where name; do
  case $kind in
    ours)
      ours=$((ours + 1))
      check ours "$where" --workspace || exit 1
      ;;
    virtax) theirs[$where]="${theirs[$where]:-} --package $name" ;;
  esac
done <<< "$found"
changed=0
for where in "${!theirs[@]}"; do
  read -r -a packages <<< "${theirs[$where]}"
  changed=$((changed + ${#packages[@]} / 2))
  check virtax "$where" "${packages[@]}" || exit 1
done

passed=$(sed -n 's/^test result: ok\. \([0-9]*\) passed.*/\1/p' "$log" | awk '{ n += $1 } END { print n + 0 }')
ignored=$(grep -cE '^test .* \.\.\. ignored' "$log" || true)
if [ "$ignored" -gt 0 ]; then
  echo 'ignored, so not run here:'
  grep -E '^test .* \.\.\. ignored' "$log"
fi
if [ $((ours + changed)) -gt 0 ] && [ "$passed" = 0 ]; then
  stop 'no test passed in what was checked'
fi
echo "rust: virtax formatted ($formatted crates), $ours workspaces of ours, $changed changed crates of virtax, $passed tests passed, $ignored ignored"
