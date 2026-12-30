#!/usr/bin/env bash
# Makes the files of a release of ours: our build of virtax, so that whoever tries it has nothing to compile.
#
#   release.sh <commit> <folder>     builds that commit, not what lies here now. <folder> is made, and gets:
#     as-you-were-<id>-x86_64.tar.xz     the programs, the memory module's package, the licences and manifest.json. Whose
#                                        software is linked in, with its texts: THIRD-PARTY.txt (notices.py)
#     as-you-were-<id>-source.tar.gz     all source of that commit, with the licences
#     as-you-were-<id>-glibc-<version>-source.tar  Ubuntu's source of the C library that is linked into programs of the second
#                                        Linux. It is that of this computer, and glibc.txt has to know its version
#     release.txt                        all three, with length and hash. As tests/qemu/release.txt it says what `image.sh virtax ours` loads
#
# package.sh installs from such a folder on a test server that has nothing else of ours: whether something is missing in it.
#
# Only what we build is in it. The guest's Linux and files stay the makers' and come from them, Ubuntu's packages come
# from Ubuntu. virtax's own release/build makes all of virtax, needs a guest kernel and the SDKs for that, and refuses a
# module that has no pass of its gate. So its steps for the parts that are ours are taken here one by one, with its scripts.
#
# AYW_CACHE as for image.sh; needs git, cargo, rpm, dpkg-deb, xz, and zig and bpf-linker as virtax/setup names
# them. CARGO_BUILD_JOBS as always.
# AYW_WORK    a folder to build in that is kept: the next commit then takes the programs of others from there. For trying
#             things out; what is handed out is built without it.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
say() { printf 'release: %s\n' "$*" >&2; }
# shellcheck source=/dev/null
. "$here/common.sh"
if [ $# != 2 ]; then
  sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/release.sh" >&2
  exit 2
fi
# The names of folders get into the programs, also where no word below takes them out: virtax gives its own words for the
# programs in the kernel, and cargo makes names of parts from where these lie. So every build has its folders under the same
# names, in a view of the files that nobody else sees.
if [ "${AYW_VIEW:-}" != own ]; then
  if unshare --mount true 2> /dev/null; then
    AYW_VIEW=own exec unshare --mount bash "$here/release.sh" "$@"
  fi
  say 'only root can give this build a view of its own, so the names of its folders will be in eight programs'
fi
repo=$(cd "$here/../.." && pwd)
for tool in git cargo zig bpf-linker rpmbuild dpkg-deb xz readelf jq; do
  command -v "$tool" > /dev/null || die "$tool is missing: virtax/setup gets zig, bpf-linker and Rust, the others are Ubuntu's"
done
commit=$(git -C "$repo" rev-parse --verify --quiet "$1^{commit}") || die "$1 is no commit here"
id=${commit:0:12}
[ ! -e "$2" ] || die "$2 is there already"
mkdir -p "$2"
out=$(cd "$2" && pwd)

if [ -n "${AYW_WORK:-}" ]; then
  own_folder "$AYW_WORK"
  work=$(cd "$AYW_WORK" && pwd)
  rm -rf -- "$work/tree" "$work/parts"
else
  work=$(mktemp -d) made=$work
  trap 'rm -rf -- "$made"' EXIT
fi
if [ "${AYW_VIEW:-}" = own ]; then
  export CARGO_HOME=${CARGO_HOME:-$HOME/.cargo} RUSTUP_HOME=${RUSTUP_HOME:-$HOME/.rustup}
  for what in work CARGO_HOME RUSTUP_HOME; do
    mkdir -p "/run/as-you-were/$what" "${!what}"
    mount --bind "${!what}" "/run/as-you-were/$what"
    printf -v "$what" %s "/run/as-you-were/$what"
  done
fi
tree=$work/tree
mkdir "$tree"
# With the time of now (m), not of the commit: cargo takes a file that is older than its last build for unchanged.
git -C "$repo" archive "$commit" | tar -xm -C "$tree"
# shellcheck disable=SC2016 # the backticks are part of the page
import=$(sed -n 's/^Import commit: `\([0-9a-f]\{40\}\)`$/\1/p' "$tree/docs/VIRTAX-IMPORT.md")
changed=$(git -C "$repo" diff --name-only --no-renames "$import" "$commit" -- virtax)

virtax=$(here=$tree/tests/qemu && of_virtax version)

# Before anything is built, because that takes long: which C library gets linked in, unchanged as Ubuntu has it, and its source.
linked_libc() { # its version and its hash
  local file package
  file=$(realpath "$(gcc -print-file-name=libc.a)")
  package=$(dpkg -S "$file") || die "no package of Ubuntu has the C library here ($file)"
  package=${package%%: *}
  [ -z "$(dpkg --verify "$package")" ] || die "the files of $package are not as Ubuntu made them"
  echo "$(dpkg-query -W -f '${source:Version}' "$package") $(sha256sum < "$file" | cut -d' ' -f1)"
}
name=as-you-were-$id
libc=$(linked_libc)
libc_source=$name-glibc-${libc% *}-source.tar
bash "$tree/tests/qemu/image.sh" glibc "${libc% *}" "$out/$libc_source"

parts=$work/parts
mkdir "$parts"
say 'packing the source of the memory module' # before the next step: it does the same for itself
bash "$tree/tests/qemu/image.sh" module "$parts" > /dev/null

# virtax's scripts ask git for files by their place in virtax's repository, so it gets one that begins there.
cd "$tree/virtax"
git init -q
git add -A
GIT_AUTHOR_DATE=2026-12-01T00:00:00Z GIT_COMMITTER_DATE=2026-12-01T00:00:00Z \
  git -c user.name=ayw -c user.email=ayw@localhost -c core.hooksPath=/dev/null commit -q -m virtax

# What we change and do not carry would be missing on the test servers, and nothing would say so. The console's tests are no
# part of its program.
paths=$(guest/init/try/source --paths) || die 'virtax cannot say what its guest is made of'
missing=$(grep -E '^virtax/(console|installer/node)/' <<< "$changed" | grep -vE '\.service$|^virtax/console/bin/tests/' || [ $? = 1 ])
for path in $paths; do
  case $path in Cargo.toml | Cargo.lock | rust-toolchain.toml) continue ;; esac
  missing+=$(grep -E "^virtax/$path(/|$)" <<< "$changed" || [ $? = 1 ])
done
[ -z "$missing" ] || die "changed, but no part of a release of ours: $missing"

say "building virtax's programs from $id"
# Else the folders of this computer stand in the programs, and two builds of one commit differ.
export RUSTFLAGS="--remap-path-prefix=$tree=/as-you-were --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo"
export CFLAGS="-ffile-prefix-map=$tree=/as-you-were -ffile-prefix-map=${CARGO_HOME:-$HOME/.cargo}=/cargo"
export CARGO_TARGET_DIR=$work/target CARGO_INCREMENTAL=0
# Not the console: it needs a JavaScript toolchain, and as long as it is not changed the makers' own is the same.
programs=(virtax-control virtax-worker virtax-vmm virtax-ingress virtax-install vx)
packages=()
for program in "${programs[@]}"; do packages+=(--package "${program/#vx/virtax-cli}"); done
VIRTAX_RELEASE=$virtax+ayw.$id VIRTAX_COMMIT=$commit cargo build --release --locked "${packages[@]}" >&2
built=$CARGO_TARGET_DIR/release
release/takes-no-development-license "${programs[@]/#/$built/}" >&2

linked=() # for notices.py: where each program was made from
for program in "${programs[@]}"; do
  install -m 755 "$built/$program" "$parts/$program"
  linked+=("$tree/virtax:${program/#vx/virtax-cli}:$program")
done
while read -r path; do
  [[ $path != virtax/installer/node/systemd/*.service ]] || install -m 644 "$tree/$path" "$parts/"
done <<< "$changed"
release/license-files "$parts/virtax-licences"
cp "$tree/LICENSE" "$tree/NOTICE" "$parts/"
cp -R "$tree/LICENSES" "$parts/"

# What a node says of itself has to fit what the makers' manifest says of it, which stays as it is.
theirs=$(bash "$tree/tests/qemu/image.sh" virtax release)/releases/$virtax/manifest.json
cluster=$(cargo build --release --locked --package virtax-cluster --message-format=json 2> /dev/null | python3 -I -c '
import json, sys
for line in sys.stdin:
    print(*(value for key, value in json.loads(line).get("env") or [] if key == "VIRTAX_CLUSTER_BUILD"), sep="", end="")')
rules=$("$built/virtax-control" applies 2>&1)

# The programs of the second Linux and its scripts. Its image is put together of them on the server that it is for: that one
# has the rest, which is Ubuntu's. There are no libraries in the image, so they are all linked in. Each folder says so
# itself, but what RUSTFLAGS says counts instead of that.
for at in raise raise/net raise/next; do
  [ -f "$tree/$at/Cargo.toml" ] || continue
  say "building the programs of $at"
  mkdir -p "$parts/raise/bin"
  (cd "$tree/$at" && RUSTFLAGS="$RUSTFLAGS -C target-feature=+crt-static" cargo build --release --locked --bins --message-format=json) > "$work/made.json"
  jq -r 'select(.reason == "compiler-artifact" and .executable != null).executable' "$work/made.json" > "$work/made.txt"
  [ -s "$work/made.txt" ] || die "$at made no program"
  linked+=("$tree/$at:*:$(sed 's|.*/|raise/bin/|' "$work/made.txt" | paste -sd,)")
  while read -r path; do
    if grep -q INTERP <<< "$(readelf -lW "$path")"; then die "${path##*/} wants libraries, and the second Linux has none"; fi
    install -m 755 "$path" "$parts/raise/bin/"
  done < "$work/made.txt"
done
if [ -d "$parts/raise" ]; then
  # Where they are in the repository: the scripts look for each other from their own place.
  (cd "$tree" && cp -R --parents raise/image raise/install raise/net/image.sh raise/net/raise-net.service "$parts/")
  install -D -m 644 "$tree/virtax/worker/storage/systemd/keep.conf" "$parts/raise/storage/keep.conf"
  # What runs on a server is held against this list.
  bash "$tree/raise/install/list.sh" "$parts/raise/bin" "$parts" >&2
fi

say 'writing down whose software is linked in'
python3 -I "$tree/tests/qemu/notices.py" write "$parts" "$parts/THIRD-PARTY.txt" "${linked[@]}" >&2
# Ubuntu can update itself while this builds. Then nothing says which of the two C libraries a program has.
[ "$(linked_libc)" = "$libc" ] || die "the C library here is not the one any more that it was at the beginning, glibc ${libc% *}: start again"

glibc=$(release/glibc-needed "${programs[@]/#/$parts/}")
kernel=$(sed -n 's/^kernel=//p' "$tree/tests/qemu/image.sh")
python3 -I - "$parts" "$theirs" "$cluster" "$rules" "$commit" "$(git -C "$repo" rev-parse "$commit:virtax")" \
  "$glibc" "$kernel" "$(rustc --version)" "$(zig version)" "$virtax" << 'PY'
import hashlib, json, pathlib, sys
parts, theirs, cluster, rules, commit, tree, glibc, kernel, rust, zig, release = sys.argv[1:]
parts, theirs = pathlib.Path(parts), json.load(open(theirs))
if (cluster, json.loads(rules)) != (theirs["cluster"], theirs["applies"]):
    sys.exit(f"release: the cluster part says {cluster} and {rules}, virtax's own manifest {theirs['cluster']} and {theirs['applies']}")
core = "PolyForm-Noncommercial-1.0.0 AND LicenseRef-Virtax-Small-Company-Exception"

def licence(name):
    if name.endswith(".deb"):
        return "GPL-2.0-only"
    if name in ("raise/bin/raise-net", "raise/bin/raise-next"):
        return "Apache-2.0 AND " + core  # virtax's network and its monitor are linked in
    return "Apache-2.0" if name == "vx" or name.startswith("raise/") else core

files = {}
for path in sorted(p for p in parts.rglob("*") if p.is_file()):
    name, data = path.relative_to(parts).as_posix(), path.read_bytes()
    if "LICENSE" in name or name.endswith("NOTICE") or name.startswith("THIRD-PARTY"):
        continue
    files[name] = {"length": len(data), "sha256": hashlib.sha256(data).hexdigest(), "licence": licence(name)}
json.dump({
    "what": f"virtax v{release} with the changes of As You Were. Not a release of virtax's makers.",
    "commit": commit, "virtax_tree": tree, "cluster": cluster, "applies": json.loads(rules), "glibc": glibc,
    "module": f"source; each server builds it for its own Linux, here {kernel}", "made_with": [rust, "zig " + zig],
    "files": files,
}, open(parts / "manifest.json", "w"), indent=2)
PY

say 'packing it'
time=$(git -C "$repo" show -s --format=%ct "$commit")
same=(--sort=name "--mtime=@$time" --owner=0 --group=0 --numeric-owner)
tar "${same[@]}" -C "$parts" -c . | xz -T0 -6 > "$out/$name-x86_64.tar.xz"
git -C "$repo" archive --format=tar --prefix="$name/" "$commit" | gzip -n -9 > "$out/$name-source.tar.gz"
{
  echo "# Made by tests/qemu/release.sh. <SHA-256> <length> <file>"
  echo "commit $commit"
  echo "virtax $(git -C "$repo" rev-parse "$commit:virtax")"
  echo "glibc ${libc% *}"
  echo "from https://github.com/StephenSook/as-you-were/releases/download/build-$id"
  for file in "$name-x86_64.tar.xz" "$name-source.tar.gz" "$libc_source"; do
    echo "file $(sha256sum < "$out/$file" | cut -d' ' -f1) $(stat -c %s "$out/$file") $file"
  done
} > "$out/release.txt"
cat "$out/release.txt"
say "not tried yet: tests/qemu/package.sh <n> $out"
