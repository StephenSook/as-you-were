#!/usr/bin/env bash
# Three servers of one virtax cluster crash within one second, with eight machines on two of them and a caller outside for
# each machine. One command from nothing to the verdict, on Linux with KVM, as root:
#
#   three.sh plain <new folder> [options]    virtax as its makers publish it. Every machine is lost: the control
#   three.sh ours <new folder> <our release> [options]   our build with a second Linux on each server. All goes on
#   three.sh ways <new folder> <way> [our release]   server 3 dies in one of the ways that died.py names, as by a reset
#   three.sh page <new folder> <case> [our release]   the hardware says that a page of a machine on server 3 is broken (page.py)
#   three.sh elsewhere <new folder> [our release] [--cut] [--alive] [--late]   a machine is given to another server while its own one
#                                            is down, and comes back there too: there must not be two of it (elsewhere.py)
#   three.sh away <new folder> [our release] --from <server> --to <server> --seed <n> --settle <s>   one server crashes, its
#                                            machine moves to another one, the first is restarted, and it moves home (away.py)
#   three.sh away-crash <new folder> [our release] --from <server> --to <server> --seed <n>   a machine opened a connection
#                                            on one server and was moved to another. Then the first one crashes (away_crash.py)
#   three.sh move-crash <new folder> <our release> --step <step> [--alone] --from <server> --to <server> --seed <n>
#                                            both servers, or only the first one, crash in a step of a live move (move_crash.py)
#   three.sh protected <new folder> <our release> [--cases]   does `vx node get` ever say that a server is protected when it is
#                                            not? Machines come and go on it, and then it crashes (protected.py). With --cases
#                                            what it says in ten cases (protected_cases.py). The servers are of no use afterwards
#   three.sh behind <new folder> [options]   one worker crashes again and again: when does it follow the cluster again?
#   three.sh mixed <new folder> <our release>   nothing crashes. Not every server has our build, as while a cluster changes to
#                                            it: where do machines go? (mixed.py). The servers are of no use afterwards
#
# The options are those of: cluster.py run (--only N: that server alone crashes, --normal N: server N comes back without a
# second Linux, --moved: one of the machines was moved between the workers before, --point: one was made from a point of
# another one, --spread 2@0,1@1.5,3@20: each server crashes at its own time, --new worker-2: one more machine is made after
# the crash, and has to answer, --stays 1: server 1 has no second Linux and does not crash, the two workers do), died.py
# and behind.py. What the files in the folder mean is in README.md.
#
# <our release> is the word "release", for our published build that tests/qemu/release.txt names (it is loaded once), or
# the unpacked archive with the programs that tests/qemu/release.sh made. The release.txt that it wrote lies beside this
# folder then, or AYW_BUILD names it: a round counts only with a build of the commit in that list.
#
# It takes 14 GiB of memory, 24 with our release, and 8 processors. The servers and the caller have a network of their
# own, without a way to this computer's network. Only when they are made, which happens once, they load packages and the
# machines' image.
# AYW_STATE and AYW_CACHE   as for tests/qemu/server.sh, for these servers alone. They stay, so that the next run is short.
#                           The ones with our release have a folder of their own
# AYW_NET                   the number of their network (160)
# AYW_RIG=metal             the same on four rented servers, see tests/metal/cluster.sh. They have a network already
# WORKER_MEM, REGION, OVERCOMMIT   only with our release: the memory of a server with a worker in MiB (8704), the part of it
#                           that is kept for machines in GiB (3), and virtax's setting of that name (its own). docs/INSTALL.md
#                           says how they belong together. Servers of other sizes need another AYW_STATE
# AYW_WORDS                 more words for the command line of server 3's Linux, in this round only (page.py). It is started once
#                           more with them, and they are taken away at the end
# THEN                      a program to run at the end, while the servers are still there. It is told how the run ended:
#                           0 is as planned
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
rig=${AYW_RIG:-qemu}
cluster=$here/../qemu/cluster.sh server=$here/../$rig/server.sh
export AYW_NET=${AYW_NET:-160}
usage() { sed -n '2,/^set -/s/^# \{0,1\}//p' "$here/three.sh" >&2; exit 2; }

our_release() { # our_release <"release", or a folder>
  if [ "$1" = release ]; then
    OURS=$("$here/../qemu/image.sh" ours)
    AYW_BUILD=${AYW_BUILD:-$here/../qemu/release.txt}
  else
    [ -s "$1/manifest.json" ] || usage
    OURS=$(cd "$1" && pwd)
  fi
}

# Each round writes down of which commit its programs are. The judges call it incomplete when that is not known, or when files
# were changed since. Whoever starts it hears that now, and not when the servers have crashed.
of_a_commit() {
  python3 -I - "$here" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import run
try:
    clean = run.origin()[1]
except ValueError:
    clean = None
if clean is None:
    print("these files are no git checkout, and no round would count: take them with git clone", file=sys.stderr)
    sys.exit(2)
if not clean:
    print("files here are not as the commit has them: the judges will call each round incomplete (changed_tree)", file=sys.stderr)
PY
}

# With our release each worker has REGION for the memory of its machines, 1 GiB for the kept disk and 2 GiB for the second
# Linux, and server 1, which has no machines, the last two. What is left is for the Linux that runs.
up() {
  if [ -n "${OURS:-}" ]; then
    "$cluster" up 3 --virtax "$OURS" --worker-mem "${WORKER_MEM:-8704}" --control-mem 5632 \
      ${OVERCOMMIT:+--overcommit "$OVERCOMMIT"}
  else
    "$cluster" up 3
  fi
}

# A build that says that it is finished may have built nothing, and a server may still have the programs of the last one.
right_programs() { # right_programs <file to write them to>
  local n sum name want
  for n in 60 61 62; do
    "$server" ssh "$n" 'cd /usr/local/bin && sha256sum -- virtax-control virtax-worker virtax-vmm virtax-ingress 2> /dev/null; true' |
      while read -r sum name; do
        want=$(jq -r --arg name "$name" '.files[$name].sha256' "$OURS/manifest.json")
        [ "$sum" = "$want" ] || { echo "server $((n - 59)) has another $name than $OURS" >&2; exit 1; }
        echo "server $((n - 59)) $name $sum"
      done
  done > "$1"
  [ "$(cut -d' ' -f3 "$1" | sort | uniq -c | xargs)" = '3 virtax-control 1 virtax-ingress 2 virtax-vmm 2 virtax-worker' ] ||
    { echo "not every server has its programs: $1" >&2; exit 1; }
}

second_linux() { # on each of the three servers, or on the two that crash when server 1 stays up
  local n job code bad=0 begun=()
  for n in 60 61 62; do
    [ "$n" != "$((59 + ${AYW_STAYS:-0}))" ] || continue
    if [ "$rig" = qemu ]; then
      # Linux puts itself at a random address at each start. On servers this small it can lie in the middle of the only
      # stretch that is long enough for the second one, and then there is no place for that.
      # shellcheck disable=SC2016 # read by the server
      "$server" ssh "$n" "echo 'GRUB_CMDLINE_LINUX=\"\$GRUB_CMDLINE_LINUX nokaslr\"' > /etc/default/grub.d/90-one-address.cfg"
    fi
    SERVER=$server REGION=${REGION:-3} bash "$here/next.sh" more "$n" "$OURS" &
    begun+=("$n:$!")
    [ "$rig" != qemu ] || wait "$!" # Rented ones restart all at once: the firmware of each takes minutes.
  done
  # One that failed does not end this before the others have ended: nobody acts on a server in the middle of its restart.
  [ "$rig" = qemu ] || for job in "${begun[@]}"; do
    wait "${job#*:}" && code=0 || code=$?
    [ "$code" = 0 ] || { echo "server $((${job%%:*} - 59)) has no second Linux: next.sh ended with $code" >&2; bad=1; }
  done
  return "$bad"
}

words_of_linux() { # words_of_linux <words, or nothing>: server 3's Linux has them from its next start on
  local line=''
  [ -z "$1" ] || line="GRUB_CMDLINE_LINUX=\"\$GRUB_CMDLINE_LINUX $1\""
  "$server" ssh 62 'set -e; cat > /etc/default/grub.d/91-words.cfg; update-grub 2>&1; sync' <<< "$line"
}

with_words() {
  local before now=''
  # As long as this file is there no other round begins on these servers.
  echo "$AYW_WORDS" > "$has_words"
  words_of_linux "$AYW_WORDS"
  before=$("$server" ssh 62 cat /proc/sys/kernel/random/boot_id)
  "$server" ssh 62 systemctl reboot || true # ignored: the connection ends with the server, and the next lines look whether it came back
  for _ in $(seq 360); do
    now=$("$server" ssh 62 cat /proc/sys/kernel/random/boot_id 2> /dev/null || true) # ignored: no answer is asked again
    [ -z "$now" ] || [ "$now" = "$before" ] || break
    sleep 0.5
  done
  "$server" wait 62
  "$server" ssh 62 cat /proc/cmdline | grep -F -- " $AYW_WORDS" || { echo "server 3 has not the words $AYW_WORDS" >&2; exit 1; }
}

without_words() {
  [ -e "$has_words" ] || return 0
  if words_of_linux ''; then
    rm -- "$has_words"
  else
    echo "server 3 keeps the words $AYW_WORDS, and no other round begins here" >&2
  fi
}

# The servers are made ready once: the cluster, the images of the machines and, with our release, the second Linux. Then
# down, which on rented servers restarts them. After a step that failed they stay as they are, as after a round (see there).
ready() {
  made_ready=''
  trap 'if [ "$rig" = qemu ] || [ -n "$made_ready" ]; then "$cluster" down
    else echo "the servers were not made ready: they stay as they are, so that they can be read before anything restarts them" >&2
    fi' EXIT
  up
  python3 -I "$here/cluster.py" prepare
  if [ -n "${OURS:-}" ]; then second_linux; fi
  made_ready=yes
}

round() { # round <folder> <program> <its words...>: in a network without anything, or on rented servers
  local folder=$1 said=0 n
  shift
  if [ "$rig" = qemu ]; then
    mount -t sysfs -o ro,nosuid,nodev,noexec sysfs /sys
    [ "$(ls /sys/class/net)" = lo ] || { echo 'this is not a network of its own' >&2; exit 2; }
    ip link set lo up
  fi
  # On rented servers down restarts them. After a round that did not come as written they stay as they are, so that their logs
  # and state can be read before anything restarts them; the usual restart is then done by hand.
  came=''
  trap 'without_words
    if [ "$rig" = qemu ] || [ -n "$came" ]; then "$cluster" down
    else echo "the round did not come as written: the servers stay as they are, so that they can be read before anything restarts them" >&2
    fi' EXIT
  up
  [ -z "${AYW_WORDS:-}" ] || with_words
  if [ -n "${OURS:-}" ]; then
    right_programs "$AYW_STATE/programs.txt"
    for n in 60 61 62; do
      [ "$n" != "$((59 + ${AYW_STAYS:-0}))" ] || continue # It stays up and has none.
      # shellcheck disable=SC2016 # read by the server
      "$server" ssh "$n" 'for i in $(seq 60); do ! /root/raise/programs/raise loaded > /dev/null || exit 0; sleep 2; done; /root/raise/programs/raise loaded; systemctl status --no-pager raise-arm.service; exit 1' ||
        { echo "server $((n - 59)) has no second Linux" >&2; exit 1; }
    done
  fi
  python3 -I "$here/$1" "${@:2}" || said=$?
  [ -z "${OURS:-}" ] || cp "$AYW_STATE/programs.txt" "$folder/" || said=1
  if [ -n "${THEN:-}" ]; then "$THEN" "$said"; fi
  [ "$said" != 0 ] || came=yes
  return "$said"
}

case ${1:-} in
  plain | ours | behind | ways | page | elsewhere | away | away-crash | move-crash | mixed | protected)
    kind=$1 folder=${2:-}
    [ -n "$folder" ] && [ ! -e "$folder" ] || usage
    shift 2
    of_a_commit
    OURS=''
    case $kind in
      plain) program=(cluster.py run) ;;
      behind) program=(behind.py) ;;
      mixed)
        [ $# = 1 ] || usage
        program=(mixed.py)
        our_release "$1"
        set -- "$OURS" "$("$here/../qemu/image.sh" virtax release)" ;;
      ours)
        program=(cluster.py run)
        our_release "${1:-}"
        set -- --takeover "${@:2}" ;;
      elsewhere)
        program=(elsewhere.py run)
        if [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then
          our_release "$1"
          set -- --from 61 --to 62 --either "${@:2}"
        else
          set -- --from 61 --to 62 --either --plain "$@"
        fi ;;
      protected)
        program=(protected.py run)
        [ "${2:-}" != --cases ] || program=(protected_cases.py run)
        [ $# = 1 ] || [ "$#,$2" = 2,--cases ] || usage
        our_release "$1"
        set -- --from 61 --to 62 ;;
      away | away-crash)
        program=("${kind/-/_}.py" run)
        if [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; then
          our_release "$1"
          shift
        else
          set -- --plain "$@"
        fi ;;
      move-crash)
        program=(move_crash.py run)
        our_release "${1:-}"
        shift ;;
      ways | page)
        [ $# -ge 1 ] || usage
        [[ $kind != ways || $1 != @(swap|twice) || $# -ge 2 ]] || { echo "$1 needs our release" >&2; exit 2; }
        program=(died.py "$1")
        [ "$kind" = ways ] || program=(page.py "$1")
        shift
        if [ $# -gt 0 ]; then
          our_release "$1"
          set -- --takeover "${@:2}"
        fi ;;
    esac
    if [ -n "$OURS" ]; then
      export AYW_BUILD=${AYW_BUILD:-${OURS%/*}/release.txt}
      [ -s "$AYW_BUILD" ] || { echo "no list of this release: $AYW_BUILD" >&2; exit 2; }
    fi
    [ "$(id -u)" = 0 ] || { echo 'this needs root: it makes a network of its own' >&2; exit 2; }
    # Server 1 stays up: it gets no second Linux, is not started again between two rounds, and may be the desk (cluster.py)
    if [[ " $* " =~ \ --stays\ ([0-9]+)\  ]]; then export AYW_STAYS=${BASH_REMATCH[1]}; fi
    export OURS AYW_STATE=${AYW_STATE:-$HOME/.local/state/as-you-were-three${OURS:+-ours}}
    made=$AYW_STATE/cluster-$AYW_NET/prepared
    export has_words=$AYW_STATE/cluster-$AYW_NET/words
    release=$([ -z "${OURS:-}" ] || sha256sum < "$OURS/manifest.json")
    [ -z "${OURS:-}" ] || [ -z "${WORKER_MEM:-}${REGION:-}${OVERCOMMIT:-}" ] ||
      release+=" sizes ${WORKER_MEM:-8704} ${REGION:-3} ${OVERCOMMIT:-}"
    [ -z "${OURS:-}" ] || [ -z "${AYW_STAYS:-}" ] || release+=" stays ${AYW_STAYS}"
    if [ ! -e "$made" ]; then
      (ready)
      echo "$release" > "$made"
    elif [ "$(cat "$made")" != "$release" ]; then
      echo "the servers in $AYW_STATE were made with another virtax, or with other sizes: name another AYW_STATE" >&2
      exit 2
    fi
    [ ! -e "$has_words" ] || { echo "server 3 still has words of an earlier round: $(cat "$has_words")" >&2; exit 2; }
    apart=(unshare --net --mount --propagation private)
    [ "$rig" = qemu ] || apart=()
    exec "${apart[@]}" bash "$here/three.sh" round "$folder" "${program[@]}" "$folder" "$@" ;;
  # ready and round are steps of the orders above, also for tests/metal/test_server.sh
  ready) ready ;;
  round) shift; round "$@" ;;
  *) usage ;;
esac
