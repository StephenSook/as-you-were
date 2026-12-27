#!/bin/busybox sh
# Runs inside the virtual server of run.sh as its first program, and once more as the first one of its second Linux.
# What it does stands on the kernel's line: ayw=make|describe|crash|second|next, and layout=<how the root lies on the drives>.
export PATH=/bin:/sbin
/bin/busybox mkdir -p /proc /sys /dev /tmp /new /out
/bin/busybox --install -s /bin 2> /dev/null
# The second Linux' image has a program /mount, and without /proc busybox would take that one.
[ -e /proc/cmdline ] || for kind in proc sysfs devtmpfs; do
  case $kind in proc) at=/proc ;; sysfs) at=/sys ;; *) at=/dev ;; esac
  /bin/busybox mount -t $kind $kind $at
done
told() { tr ' ' '\n' < /proc/cmdline | sed -n "s/^$1=//p"; }
ayw=$(told ayw) layout=$(told layout) size=$(told size)
# Linux' own lines would stand in the middle of what this program says. A panic is still printed.
echo 1 > /proc/sys/kernel/printk
say() { echo "SAYS $*"; }
speed() { for limit in max min; do echo "$1" > /proc/sys/dev/raid/speed_limit_$limit; done; }
# So slow that there is always something left to do after a crash. Only a layout that ends in -equal was ever done.
speed 100
asks() { # asks <word> <command...>: how it ended and what it said, on one line
  word=$1 code=0
  shift
  said=$("$@" 2>&1) || code=$?
  say "$word $code: $(echo "${said:-nothing}" | tr '\n' ' ')"
}
end() { sync; poweroff -f; sleep 60; }
sum() { sha256sum < "$1" | cut -c1-16; }
md() { cat "/sys/block/md0/md/$1" 2> /dev/null; }
raid() { say "$1: state $(md array_state), action $(md sync_action), without $(md degraded), equal up to $(md resync_start)"; }

settled() { # waits until the two are equal
  for _ in $(seq 600); do [ "$(md sync_action) $(md resync_start)" != 'idle none' ] || return 0; sleep 0.1; done
  raid 'still not equal'
}
# What was read from or written to the drive with the most of it, in MiB.
moved() { cat /sys/block/nvme*n1/stat | while read -r _ _ read _ _ _ written _; do echo "$read"; echo "$written"; done | sort -n | tail -1 | { read -r most; echo $((most / 2048)); }; }

# Each layout has the root on the second part of each drive, as a rented server has it.
root=/dev/md0
drives() {
  while read -r module; do insmod "/modules/$module"; done < /modules/list
  for _ in $(seq 100); do [ ! -e /dev/nvme0n1 ] || [ ! -e /dev/nvme1n1 ] || break; sleep 0.05; done
  # Linux does not number them in the same order at each start.
  one=/dev/nvme0n1p2 two=/dev/nvme1n1p2
  if grep -q d2 /sys/class/nvme/nvme0/serial; then one=/dev/nvme1n1p2 two=/dev/nvme0n1p2; fi
}
parts() { for _ in $(seq 100); do [ ! -e $one ] || [ ! -e $two ] || return 0; sleep 0.05; done; }
make_raid() { yes | mdadm --create $root --run "$@"; }
together() { # together make|find: lets $root be what this layout's root lies on
  case $layout in
    plain) root=$one ;;
    lvm | crypt)
      root=/dev/mapper/root
      echo "0 $(blockdev --getsz $one) linear $one 0" |
        dmsetup create root --uuid "$(echo "$layout" | tr '[:lower:]' '[:upper:]')-0123" --noudevsync --noudevrules
      dmsetup mknodes
      ;;
    alone) if [ "$1" = make ]; then make_raid --level=1 --metadata=1.2 --bitmap=none --raid-devices=2 $one missing
      else mdadm --assemble --run $root $one; fi ;;
    *) case $1-$layout in
      find-*) mdadm --assemble --run $root $one $two ;;
      # A bit for each MiB. md's own choice is 64 MiB, which is a tenth of these drives.
      make-raid1-bitmap*) make_raid --level=1 --metadata=1.2 --bitmap=internal --bitmap-chunk=1M --raid-devices=2 $one $two ;;
      make-raid1-*) kind=${layout#raid1-}
        make_raid --level=1 --metadata="${kind%-equal}" --bitmap=none --raid-devices=2 $one $two ;;
      make-raid0) make_raid --level=0 --raid-devices=2 $one $two ;;
      make-raid*) make_raid --level="${layout#raid}" --bitmap=none --raid-devices=2 $one $two ;;
    esac ;;
  esac
}

case $ayw in
  make)
    drives
    for drive in /dev/nvme0n1 /dev/nvme1n1; do printf 'label: gpt\nsize=8MiB\nsize=+\n' | sfdisk -q $drive; done
    parts
    together make
    case $layout in *-equal) speed 1000000; settled ;; esac
    # By its path: busybox has one of this name too and takes its own first.
    /bin/mke2fs -q -F -t ext4 $root && mount -t ext4 $root /new
    for part in bin sbin lib lib64 usr modules init raise-next vmlinuz; do [ ! -e /$part ] || cp -a /$part /new/; done
    mkdir -p /new/proc /new/sys /new/dev /new/run /new/keep
    umount /new && say made
    end
    ;;
  describe | crash)
    if [ ! -e /marker ]; then
      drives
      parts
      together find
      mount -t ext4 $root /new && touch /new/marker
      for at in proc sys dev; do mount --move /$at /new/$at; done
      exec switch_root /new /init
    fi
    if [ "$ayw" = describe ]; then
      raid 'the server runs'
      asks check /raise-next check
      asks image /raise-next image /out
      tar c -C /out . > /dev/vda
      end
    fi
    head -c 1048576 /dev/urandom > /marker
    sync
    say "marker $(sum /marker)"
    if [ "${size:-0}" != 0 ]; then
      head -c "$size" /dev/vdb > /second.img
      kexec -p /vmlinuz --initrd=/second.img --append='console=ttyS0 panic=-1 nr_cpus=1 ayw=second' && say loaded
    fi
    # legs.py knows it again on the drive.
    yes | head -c 4194304 > /pattern
    while :; do dd if=/pattern of=/busy bs=64k conv=fsync 2> /dev/null; done &
    sleep 1
    raid 'before the crash'
    echo c > /proc/sysrq-trigger
    ;;
  second)
    asks mount /mount
    raid 'after the mount'
    say "found $(sum /real/marker)"
    [ ! -e /real/after ] || say "has $(sum /real/after)"
    head -c 8388608 /dev/urandom > /real/after
    written=$(sum /real/after)
    say "wrote $written"
    sync
    sleep 2
    raid 'after a write'
    echo 3 > /proc/sys/vm/drop_caches
    if [ "$(sum /real/after)" = "$written" ]; then say 'read back right'; else say 'read back WRONG'; fi
    umount /real
    end
    ;;
  next)
    # The whole of raise-next on a server without machines. It stays in the server's own system, this one does not.
    for at in /run /keep; do mkdir -p $at && mount -t tmpfs tmpfs $at; done
    mkdir /run/raise
    RAISE_KEEPS=connections /next > /said 2>&1
    say "next $?: $(tail -1 /said)"
    raid 'let go'
    cat /said
    if [ "$(told until)" = equal ]; then
      speed 1000000
      settled
      raid 'made equal'
      say "went over $(moved) MiB of $(($(cat /sys/block/md0/size) / 2048))"
    fi
    end
    ;;
esac
