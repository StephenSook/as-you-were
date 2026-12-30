#!/bin/bash
# The first program of a second Linux that has raise's own image and nothing else, for rounds of the network without a
# machine. It does what raise-first does before it hands over (own root, the same mounts), then `raise-net put` has to
# manage with that, and then the server's own system starts so that the round can look at the result. It leaves out every
# check of raise-first, and it takes the file from the server's drive because there is no kept disk here.
if [ "${1:-}" != own-root ]; then
  mkdir /image
  mount --bind / /image
  cd /image || exit 1
  mount --move . /
  exec chroot . /init own-root
fi
cd / || exit 1
mkdir -p /dev /proc /sys /run /real
mount -t devtmpfs -o mode=0755 devtmpfs /dev
exec > /dev/console 2>&1 < /dev/null
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t tmpfs -o mode=0755 tmpfs /run
mount -t cgroup2 -o nsdelegate,memory_recursiveprot cgroup2 /sys/fs/cgroup
for _ in {1..100}; do
  mount -o ro /dev/vda1 /real 2> /dev/null && break
  sleep 0.05
done

# What a caller hears who sends to this port while the server still looks for its card.
ask() { # ask <port>
  local caller
  ip netns exec caller bash -c "exec 3<> /dev/tcp/$address/$1" > "/run/asked-$1" 2>&1 &
  caller=$!
  sleep 0.5
  if kill -0 "$caller" 2> /dev/null; then
    kill "$caller"
    echo "port $1: nothing"
  else
    echo "port $1: $(< "/run/asked-$1")"
  fi
}
# PLANTED: the card is taken from its driver and comes back only after some seconds, as one that takes long to be found.
# Halfway a caller asks at the server's address, on a way of its own: the card itself lets nothing through that early. One
# port is of those that virtax gives to machines, and the other one (9) is nobody's, which shows that an answer would get to
# the caller.
late_card() { # late_card <seconds> <hardware address of the card> <address> <port for a machine>
  local seconds=$1 hardware=$2 address=$3 port=$4 device='' one put cards=/sys/bus/virtio/drivers/virtio_net
  for one in "$cards"/virtio*/net/*/address; do
    [ "$(cat "$one")" != "$hardware" ] || device=${one#"$cards/"} device=${device%%/*}
  done
  [ -z "$device" ] || echo "$device" > "$cards/unbind"
  if [ -n "$device" ] && [ ! -e "$cards/$device" ]; then echo 'the card is gone'; fi > /run/late-card.txt
  raise-net put /real/root/known.json > /run/put.txt 2>&1 &
  put=$!
  sleep "$((seconds / 2))"
  ip netns add caller
  ip link add asked type veth peer name asks netns caller
  ip address add "$address/32" dev asked
  ip link set asked up
  ip route add 192.0.2.1 dev asked
  ip -n caller address add 192.0.2.1/32 dev asks
  ip -n caller link set asks up
  ip -n caller route add "$address" dev asks
  { ask "$port"; ask 9; } >> /run/late-card.txt
  ip link del asked
  ip netns del caller
  sleep "$((seconds - seconds / 2 - 1))"
  if kill -0 "$put"; then echo 'raise-net still waits, and the card comes now'; fi >> /run/late-card.txt
  echo "$device" > "$cards/bind"
  wait "$put"
}
if [ -e /real/root/leave-out.silence ]; then
  # The first thing that raise-net tells nft is to be silent.
  mv /bin/nft /bin/nft.real
  printf '%s\n' '#!/bin/bash' '[ -e /run/nft.once ] && exec nft.real "$@"' 'cat > /run/nft.once' \
    'exec nft.real add table ip raise-net' > /bin/nft
  chmod 755 /bin/nft
fi
if [ -e /real/root/late-card ]; then
  # shellcheck disable=SC2046 # four words
  late_card $(< /real/root/late-card)
else
  raise-net put /real/root/known.json > /run/put.txt 2>&1
fi
echo "$?" > /run/put.exit
[ ! -e /run/nft.once ] || [[ "$(< /run/nft.once)" != *'tcp flags rst'*drop* ]] || echo 'the silence was left out' >> /run/late-card.txt
echo "raise-net put ended with $(< /run/put.exit): $(< /run/put.txt)"
cat /proc/meminfo > /run/put.memory
exec switch_root /real /sbin/init
