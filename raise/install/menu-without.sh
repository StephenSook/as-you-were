#!/bin/sh
# /etc/grub.d/42_raise: an entry for a person at the console, when a server that has started with kept memory for long
# no longer does, for example with less memory in it. It is the same menu again, without our words.
cat << 'MENU'
menuentry 'Linux without kept memory' --id raise-without {
  set raise_without=1
  export raise_without
  configfile ${prefix}/grub.cfg
}
MENU
