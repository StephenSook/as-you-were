#!/usr/bin/env bash
# Runs in the test server: ten machines as an owner makes them with vx. Four begin from an image; points are made of three
# of these, and six begin from those points, so that they share layers with the one the point is of and with each other;
# then more points of some, so that their own layers lie over each other. At the end all are paused.
# Prints one line for each machine: machine=<id> from=<image, or the point>.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
image=$(cat /root/python.disk)
net=$(vx network create --name layers --json | jq -r .id)
made=()

disk() { # disk <the disk it is a copy of>
  local id
  id=$(vx disk copy "$1" --json | jq -r .id)
  timeout 100 vx disk wait "$id" > /dev/null
  echo "$id"
}
point() { # point <machine>
  local id
  id=$(vx machine capture "$1" --json | jq -r .id)
  timeout 100 vx point wait "$id" > /dev/null
  echo "$id"
}
new() { # new image, or: new <point>
  local boot id
  if [ "$1" = image ]; then
    boot=$(disk "$image")
    id=$(vx machine create "$boot" --cpus 1 --memory 256M --net "eth0=$net" --wait --json \
      -- python -I -c "$(cat "$here/guest.py")" | jq -r .id)
  else
    boot=$(disk "$(vx point get "$1" --json | jq -r '.disks[] | select(.name == "boot") | .disk')")
    id=$(vx machine create "$boot" --point "$1" --net "eth0=$net" --wait --json | jq -r .id)
  fi
  [[ $id =~ ^[a-zA-Z0-9_-]+$ && $id != null ]] || { echo "no machine was made of $1: $id" >&2; exit 1; }
  made+=("$id")
  echo "machine=$id from=$1"
}

for _ in 1 2 3 4; do new image; done
sleep 8 # until each has filled its memory
for of in 0 1 2; do
  from=$(point "${made[of]}")
  new "$from"
  new "$from"
done
for _ in 1 2 3; do
  for of in 0 4 7; do point "${made[of]}" > /dev/null; done
done
for id in "${made[@]}"; do vx machine pause "$id" --wait > /dev/null; done
