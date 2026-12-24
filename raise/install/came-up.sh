#!/usr/bin/env bash
# The first start with kept memory is only tried (menu.sh, start.sh). This says that it came up, or why it is not there.
# Usage: came-up.sh done | check
#   done    from now on every start is with kept memory
#   check   says NOT PROTECTED with the reason and ends with 1 when this start is without it
set -euo pipefail
lib=/usr/lib/raise
# The second Linux has only our kept areas on its line.
active() { grep -qF -- "$(sed 's/ crashkernel=.*//' "$lib/line")" /proc/cmdline; }
state() { grub-editenv - list | sed -n 's/^raise_state=//p'; }

case ${1:-} in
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
  *) echo 'usage: came-up.sh done | check'; exit 2 ;;
esac
