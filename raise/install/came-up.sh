#!/usr/bin/env bash
# A start with other words for the kernel than the last good one is only tried (menu.sh, start.sh). This says that it came
# up, or why this start has no kept memory.
# Usage: came-up.sh look | done | check
#   look    done, when the network and the login are as good as before the installation. Nobody can log in to say it
#           where they are not, and then the next start has to be the one from before.
#   done    from now on every start is with these words. That is also for a person who is logged in.
#   check   says NOT PROTECTED with the reason and ends with 1 when this start is without kept memory
set -euo pipefail
lib=/usr/lib/raise
case ${1:-} in
  look | done)
    # The installer has the same lock while it changes the words. One start must not speak for the words of the next.
    install -d -m 0700 /run/raise
    # What GRUB reads lies in /boot.
    # ignored: it says so itself when that has no drive, and then the next start is with the old words.
    bash "$lib/boot.sh" || true
    exec 7> /run/raise/install.lock
    flock -w 300 7 || { echo 'the installer has been at work for five minutes, so nothing is said about this start'; exit 1; }
    ;;
esac
# What the next start is to have on its line, and the last words that came up. Each file is read once: what is held
# against the line of this Linux is then what is written down.
line=$(cat "$lib/line") good=''
[ ! -e "$lib/came-up" ] || good=$(cat "$lib/came-up")
# The second Linux has only our kept areas on its line. Without any words here grep would find them on every line.
words=${line%% crashkernel=*}
[ -n "$words" ] || { echo "NOT PROTECTED: $lib/line has no words for the kernel: call install.sh once more"; exit 1; }
has() { [[ " $(cat /proc/cmdline) " == *" $1 "* ]]; }
# How menu.sh calls these words.
sum=$(sha256sum <<< "$line" | cut -c1-12)
state() { grub-editenv - list | sed -n 's/^raise_state=//p'; }

# What does not work now and did when the installer came. A server without ssh, or with a card that never has a cable,
# is as it was.
before() { grep -qxF "$1" /var/lib/raise/before/failed 2> /dev/null; }
# A question that gets no answer is a line here too: it does not say that all is well.
ask() { timeout -k 2 20 systemctl show --property "$2" --value "$1" 2> /dev/null; }
worse() {
  local units unit enabled active
  units=$(ask network-online.target Wants) || echo 'systemd does not say what the network waits for'
  for unit in $units; do
    active=$(ask "$unit" ActiveState)
    case $active in
      '') echo "systemd does not say how $unit is" ;;
      failed) before "$unit" || echo "$unit failed" ;;
    esac
  done
  for unit in ssh.socket ssh.service; do
    # One that is not there is enabled in no way.
    if ! enabled=$(ask "$unit" UnitFileState) || ! active=$(ask "$unit" ActiveState) || [ -z "$active" ]; then
      echo "systemd does not say how $unit is"
      continue
    fi
    case $enabled in '' | disabled | masked*) ;; *) [ "$active" = active ] || echo "$unit does not run" ;; esac
    # The socket stands also when no service can come up behind it. That starts with the first login, so it is started
    # here.
    if [ "$unit $active" = 'ssh.socket active' ] && ! before ssh.service; then
      timeout -k 2 90 systemctl start ssh.service 2> /dev/null || echo 'ssh.service does not start'
    fi
  done
}

case ${1:-} in
  look | done)
    # There the network waits for less, and nothing went through the firmware and GRUB.
    if grep -q 'raise\.boot=' /proc/cmdline; then
      echo 'this Linux woke up after a crash, and that says nothing about a usual start'
      exit 1
    fi
    # Without the kept disk ordinary memory is there in its place.
    if ! has "$line" || ! findmnt -n -t ext4 --mountpoint /keep > /dev/null; then
      echo 'this start does not have the words of the last installation, or no kept disk, so nothing is changed'
      [ "$1" = look ]
      exit
    fi
    if [ "$1" = look ] && [ "$good" != "$line" ]; then
      why=$(worse)
      if [ -n "$why" ]; then
        next='as before the installation'
        [ -z "$good" ] || next='with the words from before'
        echo "${why//$'\n'/, }: the next start is $next. To keep this one all the same: $lib/came-up.sh done"
        exit 1
      fi
    fi
    if [ "$(grub-editenv - list | sed -n 's/^raise_good=//p')" != "$sum" ]; then
      grub-editenv - set raise_state=ok "raise_good=$sum"
      sync -f /boot/grub/grubenv
    fi
    [ "$good" != "$line" ] || exit 0
    echo "$line" > "$lib/came-up.new"
    sync "$lib/came-up.new"
    mv "$lib/came-up.new" "$lib/came-up"
    echo 'the start with kept memory came up: from now on every start is like this'
    ;;
  check)
    if ! has "$words"; then
      if [ -e "$lib/came-up" ]; then
        if [ "$(state)" = ok ]; then echo 'NOT PROTECTED: this start is without kept memory: restart the server'
        else echo 'NOT PROTECTED: this start is without kept memory, and the next one can be too: call install.sh once more, then restart the server'; fi
      elif [ "$(state)" = try ]; then echo 'NOT PROTECTED: the server was not restarted since the installation: restart it'
      elif [ "$(state)" = start ]; then echo "NOT PROTECTED: the first start with kept memory was not made: $lib/start.sh"
      else echo 'NOT PROTECTED: the start with kept memory did not come up, and this one is without it: install.sh tries once more'; fi
      exit 1
    fi
    ;;
  *) echo 'usage: came-up.sh look | done | check'; exit 2 ;;
esac
# raise reads this last line: a file that is cut off would end with 0 too, and then it is not there.
[ "$1" != check ] || [ -z "${RAISE_LOOKED:-}" ] || echo "$RAISE_LOOKED"
