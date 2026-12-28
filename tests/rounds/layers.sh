#!/usr/bin/env bash
# What a crash leaves of the memory of ten machines that virtax made: every name and every byte.
# An installed virtax with our module keeps the machines' memory in a region that the next Linux leaves alone. Ten machines
# are made with vx, some from points of others, and paused. A line for each region of memory is written down (its names,
# its size and a SHA-256 of all its bytes), again and again until nothing changes any more. Then the server panics for real,
# and the Linux that starts over the same region loads the same module and writes the same lines. The machines do not run
# on in it: this round is about their memory alone.
#
#   layers.sh run <n> <folder> [options]   one round on server n of tests/qemu/server.sh, raw output into the new folder.
#                                          The server's disk is thrown away and starts from the installed state.
#       --region <MiB>                     size of the kept region (4096)
#       --changed                          the control: after the crash one byte of one machine is changed before the lines
#                                          are written. Then the check has to say "DIFFERS"
#   layers.sh check <folder>...            what the raw output of these rounds shows, read again from the files
#
# AYW_VIRTAX  a folder with our build of virtax (see tests/qemu/image.sh): the module's package, and virtax-worker and
#             virtax-vmm, which have to be of the same version of the module's calls. Without it they are built here, which
#             needs all that virtax's own build needs. The program that reads the memory is always built here.
#
# Exit code: 0 every name and every byte is there, 1 not, 2 a round is not complete, 3 a round is invalid: the server died of
# the computer under it (server.sh faults). The highest one of all rounds is given, and the last line counts them all.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
server() { bash "$here/../qemu/server.sh" "$@"; }
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/layers.sh" >&2; exit 2; }

early() { # early <n> <folder> <from byte>: a round that broke off is kept and counted too
  local code=0
  # First of all the server, or a full disk would leave it running.
  server down "$1" --hard || true # ignored: the round has failed already, and what is there is still written down
  server console "$1" --from "$3" | tr -d '\r' > "$2/console.txt" || true # ignored: as above
  server faults "$1" --from "$3" > "$2/faults.txt" || true # ignored: 3 says that there are some, and check reads them
  echo '{"broke_off": true}' > "$2/meta.json"
  (cd "$2" && sha256sum -- *.txt meta.json > SHA256SUMS)
  check "$2" || code=$?
  exit "$code"
}

files() { # files <folder> <region in MiB>: what lies in the test server beside virtax
  local program tools=$1/usr/local/lib/ayw-layers
  mkdir -p "$1/etc/modprobe.d" "$tools"
  echo "options virtax_host keep_at=0x100000000 keep_size=$(($2 << 20))" > "$1/etc/modprobe.d/ayw-keep.conf"
  program=$(cd "$here/../../virtax" && cargo test --quiet --release --package virtax-host-module --test crash --no-run \
    --message-format=json < /dev/null | grep -o '"executable":"[^"]*/crash-[^"]*"' | cut -d'"' -f4)
  install -m 755 "$program" "$tools/sums"
  install -m 755 "$here"/layers/{machines,second}.sh "$tools/"
  install -m 644 "$here/layers/guest.py" "$tools/"
}

run() {
  local n=$1 out=$2 region=4096 beside=taken work start virtax tree said from end same
  local sums='cd / && /usr/local/lib/ayw-layers/sums --ignored --nocapture --exact sums'
  shift 2
  while [ $# -gt 0 ]; do
    case $1 in
      --region) [ $# -ge 2 ] || usage; region=$2; shift 2 ;;
      --changed) beside=changed; shift ;;
      *) usage ;;
    esac
  done
  [[ $region =~ ^[1-9][0-9]*$ ]] || usage
  mkdir "$out"
  out=$(cd "$out" && pwd)
  work=$(mktemp -d)
  files "$work/files" "$region"
  virtax=${AYW_VIRTAX:-}
  if [ -z "$virtax" ]; then
    virtax=$work/virtax
    bash "$here/../qemu/image.sh" module "$virtax" > /dev/null
    (cd "$here/../../virtax" && cargo build --quiet --release --locked --package virtax-worker --package virtax-vmm)
    install -m 755 "$here"/../../virtax/target/release/virtax-{worker,vmm} "$virtax/"
  fi
  server down "$n"
  start=$(server console "$n" --size 2> /dev/null || echo 0)
  # shellcheck disable=SC2064 # these very values
  trap "$(printf '%q ' early "$n" "$out" "$start")" EXIT
  # Half of the memory below 4 GiB and the region above it, then 6 GiB for everything else.
  server up "$n" --fresh --virtax "$virtax" --mem $((2048 + region + 6144)) --files "$work/files" \
    --append "memmap=${region}M\$0x100000000 crashkernel=1G"
  rm -r -- "$work"
  server ssh "$n" 'cat /sys/module/virtax_host/parameters/keep_state' > "$out/state.txt"
  server ssh "$n" /usr/local/lib/ayw-layers/machines.sh > "$out/machines.txt"
  server ssh "$n" "/usr/local/lib/ayw-layers/second.sh $beside"
  # The monitor still pings a paused machine over their open connection, and 5 s later gives that up: both are written into
  # its memory. So read until nothing has changed for three times; where that never comes, the check sees it.
  same=0
  server ssh "$n" "$sums" > "$out/before-2.txt"
  for _ in {1..20}; do
    mv "$out/before-2.txt" "$out/before-1.txt"
    sleep 5
    server ssh "$n" "$sums" > "$out/before-2.txt"
    if cmp -s <(grep ^virtax-sum "$out/before-1.txt") <(grep ^virtax-sum "$out/before-2.txt"); then same=$((same + 1)); else same=0; fi
    [ "$same" -lt 2 ] || break
  done
  # The state of this repository that the round ran with: git rev-parse <commit>^{tree} gives the same.
  tree=$(git -C "$here" rev-parse 'HEAD^{tree}')
  [ -z "$(git -C "$here" status --porcelain)" ] || tree="$tree with changes"
  server ssh "$n" "jq -n --arg kernel \"\$(uname -r)\" --arg virtax \"\$(vx version | head -1)\" \
    --arg module \"\$(sha256sum < \"\$(modinfo -n virtax_host)\" | cut -d' ' -f1)\" \
    '{kernel: \$kernel, virtax: \$virtax, module_sha256: \$module}'" |
    jq --arg utc "$(date -u +%FT%TZ)" --arg tree "$tree" --arg beside "$beside" --argjson region "$region" \
      '. + {utc: $utc, tree: $tree, beside: $beside, region_mib: $region}' > "$out/meta.json"
  said=$(server crash "$n")
  from=$(sed -n 's/^console_from=//p' <<< "$said")
  end=$((SECONDS + 240))
  until [[ $(server console "$n" --from "$from" | tr -d '\r\0') == *$'\n''layers: done'* ]]; do
    [ "$SECONDS" -lt "$end" ] || { echo 'the Linux after the crash was not done in 240 s' >&2; exit 2; }
    sleep 1
  done
  server console "$n" --from "$from" | tr -d '\r' > "$out/console.txt"
  server faults "$n" --from "$start" > "$out/faults.txt" || [ $? = 3 ]
  (cd "$out" && sha256sum -- *.txt meta.json > SHA256SUMS)
  trap - EXIT
  server down "$n" --hard
  check "$out"
}

check() {
  local folder worst=0 code count=(0 0 0 0)
  for folder in "$@"; do
    code=0
    if (cd "$folder" && sha256sum --check --quiet SHA256SUMS); then
      python3 -I "$here/layers/check.py" "$folder" || code=$?
    else
      echo "INCOMPLETE ${folder##*/}: a file was changed"
      code=2
    fi
    count[code]=$((count[code] + 1))
    [ "$code" -le "$worst" ] || worst=$code
  done
  echo "$# rounds: ${count[0]} with every name and byte, ${count[1]} without, ${count[2]} incomplete, ${count[3]} invalid"
  return "$worst"
}

case ${1:-}:$# in
  run:[3-6]) shift; run "$@" ;;
  check:1) usage ;;
  check:*) shift; check "$@" ;;
  *) usage ;;
esac
