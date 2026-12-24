#!/usr/bin/env bash
# The first start with kept memory is only tried (menu.sh, start.sh). This says that it came up, or why it is not there.
# Usage: came-up.sh look | done | check
#   look    done, when the network and the login are as good as before the installation. Nobody can log in to say it
#           where they are not, and then the next start has to be the old one.
#   done    from now on every start is with kept memory. That is also for a person who is logged in.
#   check   says NOT PROTECTED with the reason and ends with 1 when this start is without it
set -euo pipefail
lib=/usr/lib/raise
# The second Linux has only our kept areas on its line. Without any words here grep would find them on every line.
words=$(sed 's/ crashkernel=.*//' "$lib/line") && [ -n "$words" ] ||
  { echo "NOT PROTECTED: $lib/line has no words for the kernel: call install.sh once more"; exit 1; }
active() { grep -qF -- "$words" /proc/cmdline; }
state() { grub-editenv - list | sed -n 's/^raise_state=//p'; }

# What does not work now and did when the installer came. A server without ssh, or with a card that never has a cable,
# is as it was.
worse() {
  local unit wanted
  wanted=$(systemctl show -p Wants --value network-online.target)
  for unit in $wanted; do
    ! systemctl -q is-failed "$unit" || grep -qxF "$unit" /var/lib/raise/before/failed 2> /dev/null || echo "$unit failed"
  done
  if systemctl -q is-enabled ssh.socket ssh.service 2> /dev/null && ! systemctl -q is-active ssh.socket ssh.service; then
    echo 'ssh does not run'
  fi
}

case ${1:-} in
  look)
    why=$(worse)
    if [ -n "$why" ]; then
      echo "${why//$'\n'/, }: the next start is as before the installation. To keep this one all the same: $lib/came-up.sh done"
      exit 1
    fi
    ;&
  done)
    if ! active || ! mountpoint -q /keep; then
      echo 'this start is without kept memory, so nothing is changed'
      exit 1
    fi
    grub-editenv - set raise_state=ok
    touch "$lib/came-up"
    sync -f "$lib/came-up" /boot/grub/grubenv
    echo 'the start with kept memory came up: from now on every start is like this'
    ;;
  check)
    ! active || exit 0
    if [ -e "$lib/came-up" ]; then echo 'NOT PROTECTED: this start is without kept memory: restart the server'
    elif [ "$(state)" = try ]; then echo 'NOT PROTECTED: the server was not restarted since the installation'
    elif [ "$(state)" = start ]; then echo "NOT PROTECTED: the first start with kept memory was not made: $lib/start.sh"
    else echo 'NOT PROTECTED: the start with kept memory did not come up, and this one is without it: install.sh tries once more'; fi
    exit 1
    ;;
  *) echo 'usage: came-up.sh look | done | check'; exit 2 ;;
esac
