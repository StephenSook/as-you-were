#!/usr/bin/env bash
# Runs in the test server of `tests/rounds/next.sh left`.
#   left.sh machines <address> <port>   three machines, each with connections to there: a line with the name and the id
#   left.sh damage <machine>            says what virtax says of each one, and spoils what is kept of this one
set -euo pipefail

machines() {
  local net disk id name at nets
  net=$(vx network create --name left --json | jq -r .id)
  # The second one has nine cards. What each net has sent is kept for 8 at most, but only where the monitor sends the frames
  # itself, and that is so for a strict machine alone. So this one comes back too, with a connection over each of its cards.
  for name in stays wide broken; do
    nets=(--net "eth0=$net")
    [ "$name" != wide ] || for at in $(seq 8); do nets+=(--net "eth$at=$net"); done
    disk=$(vx disk copy "$(cat /root/python.disk)" --json | jq -r .id)
    vx disk wait "$disk" > /dev/null
    id=$(vx machine create "$disk" --name "$name" --cpus 1 --memory 256M "${nets[@]}" --wait --json \
      -- python -I -c "$(cat /root/reach.py)" "$1" "$2" "$name" | jq -r .id)
    echo "$name $id"
  done
}

damage() {
  vx machine list
  # A record of virtax begins with a word by which it is known. Its monitor writes that once, when it makes the file.
  printf '\0' | dd of="/keep/machines/$1/devices" conv=notrunc bs=1 count=1 status=none
  echo "damaged: /keep/machines/$1/devices"
}

"$@"
