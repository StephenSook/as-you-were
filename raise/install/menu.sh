#!/bin/sh
# /etc/grub.d/01_raise: the words for the kept memory on the line of every Linux in the boot menu, and the way back.
# The first start with them is only tried. GRUB notes that before it goes on, and unless that start has come up and said
# so (came-up.sh), the next one is without them, as before the installation, and nobody has to be at the console.
# grub-mkconfig puts what this prints in front of the entries, and each of these has ${raise} on its line.
set -e
words=$(sed 's/[$]/\\&/g' /usr/lib/raise/line)
cat << MENU
set raise="$RAISE_USUAL"
set raise_now=
if [ "\${raise_without}" != 1 ]; then
  if [ "\${raise_state}" = ok ]; then
    set raise_now=1
  elif [ "\${raise_state}" = try ]; then
    set raise_state=again
    set raise_now=1
    save_env raise_state
  elif [ "\${raise_state}" = again ]; then
    # Ubuntu for clouds starts without its initrd first, and with it when that failed. Both are the same try.
    if [ -n "\${initrdfail}" ]; then
      set raise_state=failed
      set raise_now=1
      save_env raise_state
    fi
  fi
fi
if [ "\${raise_now}" = 1 ]; then
  set raise="$words"
fi
MENU
