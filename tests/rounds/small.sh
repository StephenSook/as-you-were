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
raise-net put /real/root/known.json > /run/put.txt 2>&1
echo "$?" > /run/put.exit
echo "raise-net put ended with $(< /run/put.exit): $(< /run/put.txt)"
cat /proc/meminfo > /run/put.memory
exec switch_root /real /sbin/init
