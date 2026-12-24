# nest.sh <MiB>, in a server: starts one machine of this size, and says after how many seconds its command runs, or that it does not within 10 minutes
size=$1
net=$(vx network list --json | jq -r '.networks[0].id // empty'); [ -n "$net" ] || net=$(vx network create --json 2> /dev/null | jq -r .id)
disk=$(vx disk copy "$(cat /root/python.disk)" --json 2> /dev/null | jq -r .id); vx disk wait "$disk" > /dev/null 2>&1
at=$SECONDS
timeout 600 vx machine create "$disk" --cpus 1 --memory "${size}M" --net eth0="$net" --wait --json -- sleep infinity > made.json 2> made.txt; rc=$?
echo "$size MiB: ended with $rc after $((SECONDS - at)) s; $(tail -n 1 made.txt | cut -c1-200)"
cat /proc/loadavg; cat /sys/module/virtax_host/parameters/keep_state 2> /dev/null | head -n 3
machine=$(vx machine list --json | jq -r '.machines[0].id')
timeout 60 vx machine logs "$machine" 2> /dev/null | tail -n 5
timeout 120 vx machine stop "$machine" --force --wait > /dev/null 2>&1; timeout 60 vx machine remove "$machine" --disks boot > /dev/null 2>&1
exit 0
