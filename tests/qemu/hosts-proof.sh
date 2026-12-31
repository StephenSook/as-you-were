#!/usr/bin/env bash
# The proof that virtax's makers run for a release, virtax/installer/try/hosts-proof with its stage "single", on a virtual server that is
# made for it. results/hosts-proof/PLAN.md says what is played with it and what counts.
#   hosts-proof.sh plain|ours <folder>     plain is virtax as its makers publish it, ours the same with our build in its place
# <folder> must not be there. It gets what their script printed (printed.txt), what it left without its keys, and arm.json with the counts.
# Two readings of ours are beside it and decide nothing: programs.txt, the sums of the programs that ran, taken from the processes, and
# stop.txt, what the server's own log says of the end of virtax's storage server.
# Exit code: 0 their script said PASS, 1 it said FAIL, 2 there is no result: it said neither, or other programs ran than this release has.
#
# PING=here  the computer that this runs on answers a ping to 1.1.1.1 itself. For a network that lets no ping out.
# It lets the server out through the firewall of the computer that it runs on, and leaves that open. So it runs only on a computer that is
# thrown away after it: GITHUB_ACTIONS=true says so.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
say() { printf 'hosts-proof: %s\n' "$*" >&2 || true; } # ignored: whoever reads this may be gone, and the work goes on
# shellcheck source=/dev/null
. "$here/common.sh"
trap 'broke_off_at "$LINENO" "$BASH_COMMAND" $?; exit 2' ERR
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
none() { say "NO RESULT: $*"; exit 2; }

[ $# = 2 ] || usage
arm=$1 out=$(whole "$2")
case $arm in plain) n=1 which=release ;; ours) n=2 which=ours ;; *) usage ;; esac
[ "${GITHUB_ACTIONS:-}" = true ] || none 'this opens the firewall of the computer that it runs on, see the top of this file'
mkdir "$out"
state=${AYW_STATE:?} net=${AYW_NET:-88}
theirs=$here/../../virtax/installer/try/hosts-proof
most=2700 # seconds for their script. Two of its waits have no end of their own
work=$(mktemp -d)
server() { bash "$here/server.sh" "$1" "$n" "${@:2}"; }

from=$(bash "$here/image.sh" virtax "$which")
version=$(ls "$from/releases")
say "$arm: virtax $version"

# One card for all, as most servers have: it is called there, and it reaches the internet there, through the computer under it. The other
# card of server.sh stays, and nothing goes that way.
mkdir -p "$work/files/etc/netplan"
cat > "$work/files/etc/netplan/60-way-out.yaml" << YAML
network:
  version: 2
  ethernets:
    outside:
      routes: [{to: default, via: 192.168.$net.1, metric: 50}]
      nameservers: {addresses: [1.1.1.1, 8.8.8.8]}
YAML
chmod 600 "$work/files/etc/netplan/60-way-out.yaml"
sudo sysctl -qw net.ipv4.ip_forward=1
rule() { sudo iptables -C "$@" 2> /dev/null || sudo iptables -I "$@"; }
rule POSTROUTING -t nat -s "192.168.$net.0/24" ! -d "192.168.$net.0/24" -j MASQUERADE
rule FORWARD -i "ayw$net" -j ACCEPT
rule FORWARD -o "ayw$net" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
[ "${PING:-}" != here ] || rule PREROUTING -t nat -i "ayw$net" -p icmp --icmp-type echo-request -d 1.1.1.1 -j REDIRECT

how=(--virtax none --cpus 4 --mem 12288 --files "$work/files")
server up "${how[@]}"
folder=$(server show | sed -n 's/^folder=//p')
address=$(server show | sed -n 's/^address=//p')
# The disk is 40 GB, and their pool is a file of 64 GiB.
server down
qemu-img resize -q "$folder/disk.qcow2" 100G
server up "${how[@]}"
server ssh 'growpart /dev/vda 1 && resize2fs /dev/vda1 && df -h / && sudo -n true && command -v rsync'
server ssh 'python3 -I -' < "$here/kvm.py" || none 'no KVM inside of this server, so virtax cannot run a machine on it'

cat > "$work/proof.env" << FILE
PROOF_KEY=$state/key
PROOF_KNOWN_HOSTS=$folder/known_hosts
PROOF_USER=root
PROOF_RELEASE=$from/releases/$version
PROOF_HOST_SINGLE="$address $address -"
PROOF_DIR=$work/runs
FILE
# Which programs run there is asked of the processes, once a machine is there too. Their script takes all of it away at its end.
running() {
  local end=$((SECONDS + 900))
  # By the file that a process runs and not by its name: by that the one of the ingress node was not found.
  # shellcheck disable=SC2016 # the server puts these in
  until server ssh 'pgrep -x virtax-vmm > /dev/null || exit 1
      for process in /proc/[0-9]*; do
        file=$(readlink "$process/exe") || continue
        case $file in /usr/local/bin/virtax-*) echo "${file##*/} $(sha256sum < "$process/exe" | cut -d" " -f1)" ;; esac
      done | sort -u' > "$work/running" 2> /dev/null < /dev/null; do
    [ "$SECONDS" -lt "$end" ] || return 0
    sleep 3
  done
  mv "$work/running" "$work/ran"
}
running &
asks=$!
code=0 began=$SECONDS
# At the end of its time all that it started has to go with it: the web server that it left behind once held the port of the next arm.
timeout --kill-after=30 "$most" bash "$theirs" single "$work/proof.env" 2>&1 < /dev/null | tee "$out/printed.txt" || code=$?
took=$((SECONDS - began))
kill "$asks" 2> /dev/null || true # ignored: it has ended when it found them
wait "$asks" || true # ignored: whether it found them is looked at next

# The sums of the same programs in the file of the release, beside those that ran.
mkdir "$work/release"
tar -xzf "$from/releases/$version/virtax-server-linux-x86_64.tar.gz" -C "$work/release"
others=''
if [ -s "$work/ran" ]; then
  while read -r name sum; do
    has=$(sha256sum < "$work/release/bin/$name" | cut -d' ' -f1)
    if [ "$sum" = "$has" ]; then echo "$name $sum as in the release"; else echo "$name $sum NOT as in the release, which has $has"; others+=" $name"; fi
  done < "$work/ran" > "$out/programs.txt"
else
  echo 'not read' > "$out/programs.txt"
fi

# What it left, but for its programs and for what lets somebody in. Its own words for a run name the folder.
run=$(find "$work/runs" -mindepth 1 -maxdepth 1 -type d -name 'single-*')
for left in cluster.toml up.log figures failed made release.log looks; do
  [ ! -e "$run/$left" ] || cp -R "$run/$left" "$out/"
done
# Its cluster's two secrets, for the search for keys that comes after this. They are not in <folder>.
mkdir -m 700 "$state/keys-$arm"
for left in ca-key.pem api-key; do
  [ ! -e "$run/.virtax-state/$left" ] || cp "$run/.virtax-state/$left" "$state/keys-$arm/"
done
server ssh 'journalctl --no-pager -o short-iso-precise' | sed 's/\x1b\[[0-9;]*m//g' > "$out/journal.txt" || say 'its journal could not be read'
sed -nE '/(Stopping|Stopped) virtax-(control|storage)\.service|stopping with layers not yet in the pool|everything written is in the pool|what was written when the stop was told/p' "$out/journal.txt" > "$out/stop.txt"
server console > "$out/console.txt"
server forget

count() { grep -cE "^[0-9]{2}:[0-9]{2}:[0-9]{2} $1" "$out/printed.txt" || [ $? = 1 ]; }
# Its verdict is the last thing that it says. A line of its shell about a program that it ended itself can come after that.
last=$(sed -nE '/^(PASS|FAIL \([0-9]+\))$/p' "$out/printed.txt" | tail -n 1)
last=${last:-neither: $(tail -n 1 "$out/printed.txt" | cut -c1-200)}
jq -n --arg arm "$arm" --arg version "$version" --arg last "$last" --arg ping "${PING:-as it is}" \
  --arg manifest "$(sha256sum < "$from/releases/$version/manifest.json" | cut -d' ' -f1)" --arg script "$(sha256sum < "$theirs" | cut -d' ' -f1)" \
  --argjson code "$code" --argjson ok "$(count 'ok: ')" --argjson failed "$(count 'FAILED: ')" --argjson out "$(count 'known: .* is left out$')" \
  --argjson seconds "$took" \
  '{arm: $arm, version: $version, manifest_sha256: $manifest, script_sha256: $script, ping: $ping, last: $last, code: $code, ok: $ok, failed: $failed, left_out: $out, seconds: $seconds}' > "$out/arm.json"
cat "$out/arm.json" "$out/programs.txt" "$out/stop.txt"
[ -z "$others" ] || none "other programs ran than this release has:$others"
case $code:$last in
  0:PASS) exit 0 ;;
  1:'FAIL ('*')') exit 1 ;;
  *) none "their script ended with $code and said $last" ;;
esac
