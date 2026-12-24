#!/bin/bash
# What the round of tests/strict/price.sh does on the server itself. price.sh puts this file there as
# /root/price.sh; each call is one step of tests/strict/price.py. It is not run by hand.
set -eu
cd /root
strict() { monitor=$(cat price.monitor); region=$(cat price.region); size=$(cat price.size); }
ended() { # ends the stand-ins that run, each by its own number; a machine left standing goes on
  local pid
  if [ -s price.running ]; then
    while read -r pid; do kill "$pid" 2> /dev/null || true; done < price.running # ignored: it may have ended by itself
    : > price.running
    sleep 0.2
    strict
    ./save-cost go-on "$monitor" 1 >> price.left-standing.txt
  fi
}
case $1 in
  evidence) # for a round whose machines do not answer: what a person would look at first
    vx machine list 2>&1 | head -n 20
    systemctl is-active virtax-worker virtax-storage virtax-control 2>&1 | tr '\n' ' '; echo
    ip -br addr 2>&1 | head -n 30
    ip route 2>&1 | head -n 30
    journalctl -u virtax-worker --no-pager -n 80 2>&1 | cut -c1-400 ;;
  running) # what runs here: the programs' hashes, the module, the release
    for program in virtax-vmm virtax-worker virtax-control; do
      path=$(command -v "$program" || true) # ignored: a program that is not found is said in the next line
      [ -n "$path" ] || path=$(find /usr/lib/virtax /usr/local/bin /opt -maxdepth 3 -name "$program" -type f 2> /dev/null | head -n 1)
      if [ -n "$path" ]; then sha256sum "$path"; else echo "$program: not found"; fi
    done
    for module in /sys/module/virtax*; do echo "$module $(cat "$module/srcversion" 2> /dev/null) $(cat "$module/version" 2> /dev/null)"; done
    dkms status 2> /dev/null | grep -i virtax || true # ignored: a server without dkms says nothing here
    vx version | head -n 3
    uname -r ;;
  make)
    disk=$(cat /root/python.disk 2> /dev/null || vx disk list --json | jq -r '[.disks[] | select(.name == "python")][0].id // empty')
    [ -n "$disk" ] || { echo 'no disk named python on this server' >&2; exit 2; }
    program=$(cat price_guest.py)
    net=$(vx network create --name price --json | jq -r .id)
    echo "$net" > price.net
    : > price.machines
    made() { # made <name> <memory>: a machine of its own copy of the disk; prints its id
      local own id
      own=$(vx disk copy "$disk" --name "price-$1" --json | jq -r .id)
      vx disk wait "$own" > /dev/null 2>&1 || true # ignored: a virtax without this word has the copy ready at once
      id=$(vx machine create "$own" --name "price-$1" --cpus 1 --memory "$2" --net "eth0=$net" --wait --json -- python -I -c "$program" | jq -r .id)
      echo "$id" >> price.machines
      echo "$id"
    }
    address() { vx machine get "$1" --json | jq -r '[.. | objects | select(has("address")) | .address][0] // empty'; }
    # The machine that is not strict first: its monitor has no gate.
    plain=$(made plain 256M)
    # Every monitor that has no machine yet gets its gate closed: the machine made next is strict, whichever it gets.
    busy=$(./save-cost busy /run/virtax/vmm/*.sock | cut -d" " -f1)
    closed=0
    : > price.running
    for socket in /run/virtax/vmm/*.sock; do
      if ! grep -qxF "$socket" <<< "$busy"; then
        # The number 1 is new on a server made for this round. The asker is who gives it out here: it writes
        # the number down for this monitor before it says so.
        ./save-cost close "$socket" 1 new /root/price.owners > /dev/null
        closed=$((closed + 1))
        # While its machine starts, such a monitor has a stand-in that opens its gate: virtax waits for the
        # machine's first words.
        nohup ./save-cost pump "$socket" 1 1000 < /dev/null > /dev/null 2>&1 &
        echo $! >> price.running
      fi
    done
    strict=$(made strict 512M)
    while read -r pid; do kill "$pid" 2> /dev/null || true; done < price.running # ignored: as in ended
    : > price.running
    monitor=$(./save-cost busy /run/virtax/vmm/*.sock | awk -v id="$strict" '$2 == id { print $1 }')
    [ -n "$monitor" ] || { echo 'the strict machine has no monitor that can be found' >&2; exit 2; }
    ./save-cost gate "$monitor" | grep -q '"owner":1' || { echo "the machine that was to be strict has no gate: $(./save-cost gate "$monitor" 2>&1)" >&2; exit 2; }
    # Its memory is the largest region that a machine has mapped: the other one is half its size.
    read -r size region <<< "$(./save-cost regions | awk '$3 == "mapped=true" { print $2, $1 }' | sort -n | tail -n 1)"
    echo "$monitor" > price.monitor
    echo "$region" > price.region
    echo "$size" > price.size
    ./save-cost go-on "$monitor" 1 > /dev/null || true # ignored: a stand-in that was ended may have left it standing
    # The machines' processors and the caller's are kept apart, if the round names processors for each.
    pinned='nothing is pinned'
    if [ -s price.cpus ]; then
      read -r for_machines for_caller < price.cpus
      for pid in $(pgrep -x virtax-vmm); do taskset -acp "$for_machines" "$pid" > /dev/null; done
      pinned="every vmm on processors $for_machines, the caller on $for_caller"
    fi
    jq -cn --arg p "$plain" --arg s "$strict" --arg pa "$(address "$plain")" --arg sa "$(address "$strict")" \
      --arg n "$closed monitors had no machine and got a closed gate; $pinned" \
      '{plain: {id: $p, address: $pa}, strict: {id: $s, address: $sa}, note: $n}' ;;
  caller) # the caller is a program of this server: virtax puts a route to its machines' inner addresses by itself
    shift
    if [ -s price.cpus ]; then
      read -r _ for_caller < price.cpus
      taskset -c "$for_caller" python3 -I price_caller.py caller "$@"
    else
      python3 -I price_caller.py caller "$@"
    fi ;;
  mode)
    ended
    strict
    case $2 in
      pump)
        if [ "${3:-}" = listed ]; then
          # The fourth word is the time of the stand-in's save in microseconds: the pace of the instants.
          nohup ./save-cost pump "$monitor" 1 "${4:-1000}" "price.mode-pump-listed${4:-}.jsonl" "$region" "$size" < /dev/null > /dev/null 2>&1 &
        else
          nohup ./save-cost pump "$monitor" 1 1000 price.mode-pump-.jsonl < /dev/null > /dev/null 2>&1 &
        fi
        echo $! >> price.running ;;
      still)
        # shellcheck disable=SC2086 # no fourth word is no word
        nohup ./save-cost still "$monitor" 1 "$region" "$size" 100000000 "$3" ${4:-} < /dev/null > "price.mode-still-$3${4:-}.jsonl" 2>&1 &
        echo $! >> price.running ;;
    esac ;;
  went)
    shift
    file=price.mode-$1-${2:-}${3:-}.jsonl
    last=$(tail -n 1 "$file")
    case $last in '{'*) ;; *) last="\"$last\"" ;; esac # a line that is not JSON is given as words
    broken=$(grep -c '"broken":"' "$file" || true) # ignored: grep ends with 1 when it counts 0
    # The stand-in that opens the gate writes one line for each opening: microseconds, frames, pages.
    frames=$(awk 'NF == 3 && $2 ~ /^[0-9]+$/ { sum += $2 } END { print sum + 0 }' "$file")
    pages=$(awk 'NF == 3 && $3 ~ /^[0-9]+$/ { sum += $3 } END { print sum + 0 }' "$file")
    printf '{"lines": %s, "frames": %s, "pages": %s, "lines_with_broken": %s, "last": %s}\n' "$(wc -l < "$file")" "$frames" "$pages" "$broken" "${last:-null}" ;;
  counted)
    trace=/sys/kernel/tracing
    # Both of KVM's counters, for all machines of the server together: faults taken, and faults it fixed.
    faults() { cat /sys/kernel/debug/kvm/*/"$1" 2> /dev/null | awk '{ sum += $1 } END { print sum + 0 }'; }
    if [ "$2" = begin ]; then
      echo 65536 > "$trace/buffer_size_kb" || true # ignored: without the trace the counters still say
      echo 1 > "$trace/events/kvm/kvm_unmap_hva_range/enable" || true # ignored: as the line before
      : > "$trace/trace" || true # ignored: as above
      echo "$(faults pf_fixed) $(faults pf_taken)" > price.faults-before
    else
      after=$(faults pf_fixed)
      taken=$(faults pf_taken)
      read -r fixed_before taken_before < price.faults-before
      echo 0 > "$trace/events/kvm/kvm_unmap_hva_range/enable" || true # ignored: as above
      ranges=0 pages=0
      while read -r from to; do
        ranges=$((ranges + 1))
        pages=$((pages + (to - from) / 4096))
      done < <(sed -n 's/.*unmap range: \(0x[0-9a-f]*\) -- \(0x[0-9a-f]*\).*/\1 \2/p' "$trace/trace")
      : > "$trace/trace" || true # ignored: as above
      printf '{"ranges_dropped": %d, "pages_in_them": %d, "faults_fixed": %d, "faults_taken": %d}\n' "$ranges" "$pages" "$((after - fixed_before))" "$((taken - taken_before))"
    fi ;;
  stand)
    strict
    ./save-cost leave "$monitor" 1 ;;
  go)
    strict
    ./save-cost go-on "$monitor" 1 ;;
  undo) # everything this round made, taken away again, each said
    ended
    echo 0 > /sys/kernel/tracing/events/kvm/kvm_unmap_hva_range/enable 2> /dev/null || true # ignored: it may be off already
    echo "KVM's trace event kvm_unmap_hva_range: off"
    while read -r id; do
      vx machine stop "$id" --force > /dev/null 2>&1 || true # ignored: it may be stopped already
      for _ in $(seq 1 30); do vx machine remove "$id" --disks all > /dev/null 2>&1 && break; sleep 2; done
      phase=$(vx machine get "$id" --json 2> /dev/null | jq -r '.phase // empty' 2> /dev/null || true) # ignored: a machine that is gone has no phase
      echo "machine $id: ${phase:-gone}"
    done < price.machines
    if vx network remove "$(cat price.net)" > /dev/null 2>&1; then echo "network $(cat price.net): gone"; else echo "network $(cat price.net): NOT removed"; fi
    # The monitors whose gates were closed and that got no machine: the worker makes its monitors anew.
    systemctl restart virtax-worker
    for _ in $(seq 1 60); do
      if ls /run/virtax/vmm/*.sock > /dev/null 2>&1; then break; fi
      sleep 1
    done
    sleep 3
    # A monitor that outlived the worker and still has a gate would make the next machine strict: it is ended, by
    # its own number, and the worker makes another.
    ended_monitors=0
    for socket in /run/virtax/vmm/*.sock; do
      if ./save-cost gate "$socket" 2> /dev/null | grep -q '"owner"'; then
        pid=$(ss -Hxlp 2> /dev/null | grep -F "$socket " | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -n 1)
        if [ -n "$pid" ] && [ "$(cat "/proc/$pid/comm" 2> /dev/null)" = virtax-vmm ]; then
          kill "$pid"
          ended_monitors=$((ended_monitors + 1))
        fi
      fi
    done
    sleep 3
    left=0
    for socket in /run/virtax/vmm/*.sock; do
      if ./save-cost gate "$socket" 2> /dev/null | grep -q '"owner"'; then left=$((left + 1)); fi
    done
    echo "virtax-worker: started again; monitors with a gate that were ended: $ended_monitors; monitors with a gate now: $left"
    find /root -maxdepth 1 -type f \( -name 'price.*' -o -name price_caller.py -o -name price_guest.py -o -name save-cost \) -delete
    find /root/price.owners -delete 2> /dev/null || true # ignored: a round that closed no gate made no such folder
    echo "this round's files in /root: gone" ;;
esac
