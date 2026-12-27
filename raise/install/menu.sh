#!/bin/sh
# /etc/grub.d/01_raise: the words for the kept memory on the line of every Linux in the boot menu, and the way back.
# A start with other words than the last good one is only tried. GRUB notes that before it goes on, and unless that start
# has come up and said so (came-up.sh), the next one has the words from before, or none of ours when there were none. So
# nobody has to be at the console.
# grub-mkconfig puts what this prints in front of the entries, and each of these has ${raise} on its line.
set -e
for_grub() { sed 's/[$]/\\&/g'; }
# Read once, so that the words and their sum belong together.
line=$(cat /usr/lib/raise/line)
words=$(printf '%s\n' "$line" | for_grub)
# With these words a start came up, and it said so.
sum=$(printf '%s\n' "$line" | sha256sum | cut -c1-12)
good=$RAISE_USUAL
[ ! -s /usr/lib/raise/came-up ] || good=$(for_grub < /usr/lib/raise/came-up)
cat << MENU
set raise="$RAISE_USUAL"
set raise_now=
# save_env does not say when it cannot write. A try that is not noted would be made again and again, so it is read back.
function raise_try {
  set raise_state="\$1"
  save_env raise_state
  set raise_state=
  load_env raise_state
  if [ "\${raise_state}" = "\$1" ]; then
    set raise_now=1
  fi
}
if [ "\${raise_without}" != 1 ]; then
  set raise="$good"
  if [ "\${raise_good}" = "$sum" ]; then
    set raise_now=1
  elif [ "\${raise_state}" = try ]; then
    raise_try again
  elif [ "\${raise_state}" = again ]; then
    # Ubuntu for clouds starts without its initrd first, and with it when that failed. Both are the same try.
    if [ -n "\${initrdfail}" ]; then
      raise_try failed
    fi
  fi
fi
if [ "\${raise_now}" = 1 ]; then
  set raise="$words"
fi
# The entries for the older kernels are in a menu of their own, and that sees only what is exported.
export raise
MENU
