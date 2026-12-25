#!/usr/bin/env bash
# How often does Ubuntu itself lose /boot at a start after a crash? The server here has nothing of ours and no virtax: it is
# Ubuntu's own image, which mounts /boot by the name of its file system. Each time its Linux dies of a planted panic, and it
# starts anew in the usual way. A start can go wrong in two ways: the server is there without /boot, or systemd stops in
# emergency mode, and then nobody can log in over the network.
# Usage: boot.sh <number of the virtual server> <crashes> <new folder for what was seen> [<processors> [names]]
# The server's disk is thrown away. With 0 this ends when all starts could be counted, whatever they showed. With `names`
# raise/install/names.rules and names.sh are on that server, and nothing else that is not Ubuntu's own.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $# -ge 3 && $1 =~ ^[1-9]$ && $2 =~ ^[1-9][0-9]*$ && ! -e $3 && ${4:-4} =~ ^[1-9][0-9]*$ ]] || { sed -n '6s/^# *//p' "$0" >&2; exit 2; }
n=$1 times=$2 out=$3 cpus=${4:-4} names=${5:-}
server() { bash "${SERVER:-$here/server.sh}" "$@" < /dev/null; }
up() { server up "$n" "$@" --virtax none --cpus "$cpus" > "$out/up.txt" 2>&1 || { cat "$out/up.txt"; exit 2; }; }
mkdir -p "$out"
laid=()
if [ -n "$names" ]; then
  install -D -m 644 "$here/../../raise/install/names.rules" "$out/files/etc/udev/rules.d/61-raise-names.rules"
  install -D -m 755 "$here/../../raise/install/names.sh" "$out/files/usr/lib/raise/names.sh"
  laid=(--files "$out/files")
fi
server down "$n" --hard > /dev/null
up --fresh "${laid[@]}"
{
  echo "a server without virtax and without us, $cpus processors${names:+, but with names.rules and names.sh}"
  # shellcheck disable=SC2016 # for the server's own shell
  server ssh "$n" '. /etc/os-release; echo "$PRETTY_NAME, Linux $(uname -r), systemd $(dpkg-query -W -f "\${Version}" systemd), util-linux $(dpkg-query -W -f "\${Version}" util-linux)"
    grep -v "^#" /etc/fstab; echo "files of virtax or of ours: $(find / -xdev \( -name "*virtax*" -o -name "raise*" \) -not -path "/proc/*" 2> /dev/null | wc -l)"'
} | tee "$out/server.txt"
look='systemctl is-system-running --wait > /dev/null; findmnt -no SOURCE /boot || echo without
  udevadm info --query=property /dev/disk/by-label/BOOT | grep -o raise-second-look | uniq'
well=0 without=0 emergency=0 again=0
for i in $(seq "$times"); do
  from=$(server console "$n" --size)
  server crash "$n" --restart 1 > "$out/crash.txt"
  end=$((SECONDS + 120)) said=''
  while [ "$SECONDS" -lt "$end" ]; do
    sleep 3
    # ignored: no login yet, which is looked at again until the time is over.
    said=$(server ssh "$n" "$look" 2> /dev/null) || true
    [ -z "$said" ] || break
    ! grep -aq 'You are in emergency mode' < <(server console "$n" --from "$from") || { said=emergency; break; }
  done
  [[ $said != *raise-second-look ]] || { again=$((again + 1)) said=${said%?raise-second-look}; }
  case $said in
    '') echo "start $i: neither a login nor emergency mode after 120 s"; exit 2 ;;
    without) without=$((without + 1)) ;;
    emergency) emergency=$((emergency + 1)) ;;
    *) well=$((well + 1)); continue ;;
  esac
  echo "start $i: $said" | tee -a "$out/starts.txt"
  server console "$n" --from "$from" | sed 's/\x1b\[[0-9;]*m//g' | tr -d '\r' |
    grep -aE 'Linux version|boot\.mount|label.*BOOT|fsck|local-fs|mergency|blockdev' > "$out/console-$i.txt"
  # The next crash has to find a server that is whole.
  server down "$n" --hard > /dev/null
  up "${laid[@]}"
done
echo "of $times starts after a crash: $well with /boot, $without without it, $emergency ended in emergency mode${names:+; at $again of them the drive of /boot kept its name because it was read once more}" | tee -a "$out/starts.txt"
