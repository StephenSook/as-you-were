#!/usr/bin/env bash
# Is every network object of a virtax server there again in a second Linux after a crash?
#
#   network.sh <n> [--leave-out all|net|memory|card|start|silence|away]
#
# Server n runs already (tests/qemu/server.sh up <n> --append "crashkernel=2G") and has at least one machine, or it is the
# ingress node of a cluster. Its Linux crashes, a second one starts, and in that only raise-net runs. The list of objects
# from before (objects.py) is compared with the one from after. --leave-out plants a fault, and the round then has to fail:
#   all    nothing is put back
#   net    one machine's entry is missing in the list, and that table cannot be found in the dead kernel's memory
#   memory none of virtax' tables can be found there (with LATE: what changed after the list is not put back)
#   card   a card is looked for by another hardware address than it has
#   start  the list is of another start of the server
#   silence  raise-net's order to be silent does not get to the kernel (with LATE_CARD)
#   away   the card is not taken away (with LATE_CARD): the round never gets to its question, so it has no verdict
# RAISE_NET   the program (default: raise/net/target/x86_64-unknown-linux-gnu/release/raise-net)
# SERVER      tests/qemu/server.sh
# SMALL       when set, the second Linux starts from raise's own image, which has only what raise/net/image.sh put into it.
#             If a card of the server has a module as its driver (up <n> --qemu "-netdev user,id=more,restrict=on
#             -device e1000e,netdev=more"), the round also asks that the image loads it as image.sh says
# LATE_CARD   with SMALL, on a server by itself: the server's card is found only after so many seconds. The round then also
#             asks that nobody is told meanwhile that a machine's port is closed, and that the packet programs do not wait
#             for the card
# LATE        a command that changes something of virtax, run here after the list was taken: the crash comes before the list
#             can have it
# EXPECTED    a file with the lines that differ after each such round, written before this one, in the form of different.txt.
#             PASS then says that nothing beside them differs, and that each of them is there
# OUT         folder for the results
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
n=${1:?the number of the server}
shift
left_out=''
[ "${1:-}" != --leave-out ] || left_out=${2:?all, net, memory, card, start, silence or away}
server=${SERVER:-$here/../qemu/server.sh}
program=${RAISE_NET:-$here/../../raise/net/target/x86_64-unknown-linux-gnu/release/raise-net}
for file in "$server" "$program"; do
  [ -f "$file" ] || { echo "$file is not there"; exit 2; }
done
[ -z "${SMALL:-}" ] || SMALL=$program
[ -z "${SMALL:-}" ] || [ "$left_out" != all ] || { echo 'the image always puts something back'; exit 2; }
[ -z "${LATE_CARD:-}" ] || [ -n "${SMALL:-}" ] || { echo 'LATE_CARD needs SMALL'; exit 2; }
[[ $left_out != silence && $left_out != away ]] || [ -n "${LATE_CARD:-}" ] || { echo "without LATE_CARD nobody asks for that: $left_out"; exit 2; }
out=${OUT:-$(mktemp -d)}
mkdir -p "$out"
# shellcheck source=/dev/null
. "$here/second.sh"

on 'cat > /root/objects.py' < "$here/objects.py"
on 'cat > /usr/local/bin/raise-net.new && chmod 755 /usr/local/bin/raise-net.new && mv /usr/local/bin/raise-net.new /usr/local/bin/raise-net' < "$program"
taps=$(on 'ls /sys/fs/bpf/virtax-net/taps | wc -l')
[ "$taps" -gt 0 ] || [ -n "${LATE:-}" ] || on 'ls /sys/fs/bpf/virtax-net/edges/*' > /dev/null || { say 'it has no machine with a net'; exit 2; }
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
if [ -n "${SMALL:-}" ]; then
  on 'sed "s/-/_/g" /root/small/net/modules/raise-net' > "$out/modules.txt"
  # shellcheck disable=SC2016 # for the server's own shell
  on 'for card in /sys/class/net/*/device; do
    [ ! -e "$card/driver/module" ] || [ -e "${card%/device}/phydev" ] || basename "$(readlink -f "$card/driver/module")"
  done | sort -u' > "$out/cards.txt"
  while read -r driver; do
    grep -qE "^$driver\.ko( .*)? async_probe$" "$out/modules.txt" || { echo "FAIL the kernel looks for the card of $driver inside its loading"; exit 1; }
  done < "$out/cards.txt"
  # Any other module after such a driver would wait until its card is found.
  if sed '0,/ async_probe$/d' "$out/modules.txt" | grep -v ' async_probe$'; then echo 'FAIL these modules wait for a card'; exit 1; fi
  say "drivers of cards that are modules: $(paste -sd' ' "$out/cards.txt")"
fi
on "rm -f /root/leave-out.* /root/late-card; ${left_out:+touch /root/leave-out.$left_out;} python3 -I /root/objects.py take > /root/objects.before && raise-net take /root/known.json" > "$out/take.json"
if [ -n "${LATE_CARD:-}" ]; then
  say "PLANTED: the card is found only after $LATE_CARD s"
  # The first port that virtax can give to a machine here.
  port=$(on "jq -r '.alone.up | join(\" \")' /root/known.json" | sed -nE 's/.*--public-ports[ =]([0-9]+)-.*/\1/p')
  [ -n "$port" ] || { say 'its list has no ports for machines'; exit 2; }
  address=$(bash "$server" show "$n" | sed -n 's/^address=//p')
  # Not with -4: that list has no hardware addresses, and then no card is taken away.
  hardware=$(on "ip -j address show | jq -r '.[] | select(any(.addr_info[]; .local == \"$address\")) | .address'")
  [ -n "$address" ] && [[ $hardware =~ ^([0-9a-f]{2}:){5}[0-9a-f]{2}$ ]] || { say "its card is not known: ${hardware:-nothing}"; exit 2; }
  [ "$left_out" != away ] || { say 'PLANTED: no card has the address that is looked for'; hardware=null; }
  on "echo '$LATE_CARD $hardware $address $port' > /root/late-card"
fi
if [ -n "${LATE:-}" ]; then
  bash -c "$LATE" > "$out/late.txt" 2>&1 < /dev/null
  on 'mv /root/objects.before /root/objects.list && python3 -I /root/objects.py take > /root/objects.before'
  changed=0
  on 'diff /root/objects.list /root/objects.before' >> "$out/late.txt" || changed=$?
  case $changed in
    0) say 'nothing changed after the list'; exit 2 ;;
    1) ;;
    *) say 'the objects after the list cannot be compared with those before it'; exit 2 ;;
  esac
  say "after the list: $(grep -c '^[<>]' "$out/late.txt") lines of the objects are new or gone"
fi
if [ "$left_out" = net ]; then
  say 'PLANTED: the entry of one machine is taken out of the list, and that table out of reach'
  on "python3 -I -c 'import json; k = json.load(open(\"/root/known.json\")); t = next(t for t in (k[\"worker\"] or k[\"ingress\"])[\"tables\"] if t[\"name\"] == \"VIRTAX_NETS\"); t[\"entries\"].pop(); t[\"id\"] = 4294967295; json.dump(k, open(\"/root/known.json\", \"w\"))'"
fi
if [ "$left_out" = memory ]; then
  say 'PLANTED: the list has numbers for the tables that no map has'
  on 'sed -E -i "s/(\"name\":\"VIRTAX_[A-Z_]*\",\"id\":)[0-9]+/\14294967295/g" /root/known.json; grep -c 4294967295 /root/known.json > /dev/null'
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
# Without the names of people that Linux prints.
bash "$server" console "$n" | sed '/Copyright/d' > "$out/console.txt"
different=0
python3 -I "$here/objects.py" compare --second-linux "$out/before.txt" "$out/after.txt" > "$out/different.txt" 2> "$out/counted.txt" || different=$?
beside=''
if [ -n "${EXPECTED:-}" ]; then
  different=0
  cmp "$EXPECTED" "$out/different.txt" || different=$?
  beside=" (beside the $(wc -l < "$EXPECTED") expected lines)"
fi
lost=0
python3 -I "$here/objects.py" answer "$out/second.txt" > "$out/lost.txt" || lost=$?
verdict=PASS
grep -qx 'exit 0' "$out/second.txt" && [ "$different" = 0 ] && [ "$lost" = 0 ] || verdict=FAIL
missing=''
if [ -n "${LATE_CARD:-}" ]; then
  meanwhile() { grep -q "^while the card was looked for: $1" "$out/second.txt"; }
  # Was it planted? And what the caller of nobody's port is told shows that an answer would have come to the one of the
  # machine's port too.
  for sign in 'the card is gone' 'raise-net still waits' 'port 9: .*refused'; do
    meanwhile "$sign" || { say "not seen while the card was looked for: $sign"; missing=yes; }
  done
  [ "$left_out" != silence ] || meanwhile 'the silence was left out' || { say 'the silence was not left out'; missing=yes; }
  meanwhile "port $port: nothing$" || { say "a caller of port $port was answered while the card was looked for"; verdict=FAIL; }
  took() { sed -nE "s/.*\[\"$1\",([0-9]+)\].*/\1/p" "$out/second.txt"; }
  # That wait goes on after the cards have their names, until these three are over too.
  waited=$(took 'worker: waited for the cards')
  waited=${waited:-0}
  for step in settings "waited for the machines' programs" 'host and namespace'; do
    long=$(took "$step")
    waited=$((waited - ${long:-0}))
  done
  say "the machines' network was there $waited us before the card"
  [ "$waited" -ge 1000000 ] || { say 'the packet programs waited for the card'; verdict=FAIL; }
fi
# The list itself has to be able to tell the two apart: in the second Linux before anything was put back it must differ.
# With raise's own image there is no such moment for the list, and the other rounds have shown it.
if [ -z "${SMALL:-}" ]; then
  nothing=0
  python3 -I "$here/objects.py" compare --second-linux "$out/before.txt" "$out/empty.txt" > /dev/null 2>&1 || nothing=$?
  [ "$nothing" = 3 ] || verdict=INCOMPLETE
fi
# Without its fault the round has not asked its question, whatever else it found.
[ -z "$missing" ] || verdict=INCOMPLETE
echo "$verdict machines=$taps left_out=${left_out:-nothing} $(cat "$out/counted.txt")$beside; connections: $(cat "$out/lost.txt"); results in $out"
[ "$verdict" = PASS ]
