# on the server: the pid of a machine's monitor for each line that comes in; out come all numbers KVM has for that machine, and END. For the line "all": each pid there is with its exits.
while read -r pid; do
  if [ "$pid" = all ]; then for f in /sys/kernel/debug/kvm/*-*/exits; do [ -f "$f" ] && read -r n < "$f" && f=${f%/exits} && f=${f##*/} && echo "${f%-*} $n"; done; echo END; continue; fi
  for f in /sys/kernel/debug/kvm/"$pid"-*/*; do [ -f "$f" ] && read -r n < "$f" 2> /dev/null && case $n in '' | *[!0-9]*) ;; *) echo "${f##*/} $n" ;; esac; done
  echo END
done
