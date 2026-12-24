#!/usr/bin/env bash
# Is every network object of a virtax server there again in a second Linux after a crash?
#
#   network.sh <n> [--leave-out all|net|card|start]
#
# Server n runs already (tests/qemu/server.sh up <n> --append "crashkernel=2G") and has at least one machine, or it is the
# ingress node of a cluster. Its Linux crashes, a second one starts, and in that only raise-net runs. The list of objects
# from before (objects.py) is compared with the one from after. --leave-out plants a fault, and the round then has to fail:
#   all    nothing is put back
#   net    one machine's entry is missing in what is put back
#   card   a card is looked for by another hardware address than it has
#   start  the list is of another start of the server
# RAISE_NET   the program (default: raise/net/target/x86_64-unknown-linux-gnu/release/raise-net)
# SERVER      tests/qemu/server.sh
# SMALL       when set, the second Linux starts from raise's own image, which has only what raise/net/image.sh put into it
# OUT         folder for the results
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
n=${1:?the number of the server}
shift
left_out=''
[ "${1:-}" != --leave-out ] || left_out=${2:?all, net, card or start}
server=${SERVER:-$here/../qemu/server.sh}
program=${RAISE_NET:-$here/../../raise/net/target/x86_64-unknown-linux-gnu/release/raise-net}
for file in "$server" "$program"; do
  [ -f "$file" ] || { echo "$file is not there"; exit 2; }
done
[ -z "${SMALL:-}" ] || SMALL=$program
[ -z "${SMALL:-}" ] || [ "$left_out" != all ] || { echo 'the image always puts something back'; exit 2; }
out=${OUT:-$(mktemp -d)}
mkdir -p "$out"
# shellcheck source=/dev/null
. "$here/second.sh"

on 'cat > /root/objects.py' < "$here/objects.py"
on 'cat > /usr/local/bin/raise-net.new && chmod 755 /usr/local/bin/raise-net.new && mv /usr/local/bin/raise-net.new /usr/local/bin/raise-net' < "$program"
taps=$(on 'ls /sys/fs/bpf/virtax-net/taps | wc -l')
[ "$taps" -gt 0 ] || on 'ls /sys/fs/bpf/virtax-net/edges/*' > /dev/null || { say 'it has no machine with a net'; exit 2; }
second_ready << 'ROUND'
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin
had=$(sed -nE 's/^module (nf_conntrack|nft_masq|nft_chain_nat|nft_ct)$/\1/p' /root/objects.before)
# shellcheck disable=SC2086 # one word for each module
modprobe -a geneve dummy veth tun nf_tables $had ${had:+nf_conntrack_netlink}
[ -e /run/put.exit ] || python3 -I /root/objects.py take > /root/objects.empty
if [ -e /root/leave-out.all ]; then echo 'PLANTED: nothing is put back'; else bash /root/second.put || put=$?; fi
python3 -I /root/objects.py take > /root/objects.after
exit "${put:-0}"
ROUND
on "rm -f /root/leave-out.*; ${left_out:+touch /root/leave-out.$left_out;} python3 -I /root/objects.py take > /root/objects.before && raise-net take /root/known.json" > "$out/take.json"
if [ "$left_out" = net ]; then
  say 'PLANTED: the entry of one machine is taken out of what will be put back'
  on "python3 -I -c 'import json; k = json.load(open(\"/root/known.json\")); t = next(t for t in (k[\"worker\"] or k[\"ingress\"])[\"tables\"] if t[\"name\"] == \"VIRTAX_NETS\"); t[\"entries\"].pop(); json.dump(k, open(\"/root/known.json\", \"w\"))'"
fi
if [ "$left_out" = card ]; then
  say 'PLANTED: a card is looked for that this server does not have'
  on "python3 -I -c 'import json; k = json.load(open(\"/root/known.json\")); k[\"cards\"][0][\"hardware\"] = \"02:00:00:00:00:00\"; json.dump(k, open(\"/root/known.json\", \"w\"))'"
fi
if [ "$left_out" = start ]; then
  say 'PLANTED: the list is of another start of this server'
  on "python3 -I -c 'import json, uuid; k = json.load(open(\"/root/known.json\")); k[\"boot\"] = str(uuid.uuid4()); json.dump(k, open(\"/root/known.json\", \"w\"))'"
fi
second_crash
on 'cat /root/second.txt' > "$out/second.txt"
lists=(before after)
[ -n "${SMALL:-}" ] || lists+=(empty)
for one in "${lists[@]}"; do on "cat /root/objects.$one" > "$out/$one.txt"; done
bash "$server" console "$n" > "$out/console.txt"
different=0
python3 -I "$here/objects.py" compare --second-linux "$out/before.txt" "$out/after.txt" > "$out/different.txt" 2> "$out/counted.txt" || different=$?
verdict=PASS
grep -qx 'exit 0' "$out/second.txt" && [ "$different" = 0 ] || verdict=FAIL
# The list itself has to be able to tell the two apart: in the second Linux before anything was put back it must differ.
# With raise's own image there is no such moment for the list, and the other rounds have shown it.
[ -n "${SMALL:-}" ] || ! python3 -I "$here/objects.py" compare --second-linux "$out/before.txt" "$out/empty.txt" > /dev/null 2>&1 || verdict=INCOMPLETE
echo "$verdict machines=$taps left_out=${left_out:-nothing} $(cat "$out/counted.txt"); results in $out"
[ "$verdict" = PASS ]
