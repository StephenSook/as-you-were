#!/usr/bin/env bash
# Makes this server ready for a crash of its Linux, and keeps it ready.
# Usage: arm.sh state | now | same | image <release> | watch | remember
#   state   virtax's module learns where KVM keeps the machines' state in this kernel. Before each start of the worker: an
#           upgrade of virtax puts another module in while the worker is away.
#   now     loads the image of an earlier time when nothing is loaded, makes a new one from what is at work here, and loads
#           that when anything changed. Only then raise loaded calls this server protected
#   same    makes one too and changes nothing. It fails when that is another one than the one that is there, and says why
#   image   makes one for another Linux of this server, for raise patch, which holds the lock
#   watch   looks at all of it, which raise watch asks for when something has changed: tries again when the reasons are new
#           or 10 minutes old, and says them when they are new or an hour old. It fails as long as there is one, but not in a
#           second Linux without a place for the next one: waiting does not help there, and raise grow has said why
#   remember   copies what is known of crashes from /keep to the server's own drive. watch does it too, and the second Linux
#           at its start, before anybody restarts it
# What fails here is written down in /run/raise/unready, and raise loaded has it among its reasons until it is right.
set -euo pipefail
lib=/usr/lib/raise unready=/run/raise/unready tried=/run/raise/tried told=/run/raise/told
# Since when the image is as it would be made, for raise watch: from what it is made was there at that time.
made=/run/raise/made
# What `now` is doing and since when, for raise loaded, and that what is loaded has not been held against a new image.
making=/run/raise/making early=/run/raise/early
release=$(uname -r)
image=$lib/second-$release.img
# The installer was called without the programs: then nothing can be loaded, and it said so.
[ -x "$lib/raise" ] || exit 0
install -d -m 0700 /run/raise "$unready"
# The same input has to give the same image, whoever calls this.
umask 022

# After a crash there is no place for one more Linux until raise grow has made one, and it loads the first one itself.
no_place() {
  grep -q 'raise\.boot=' /proc/cmdline || return 1
  # In this order: the kernel cannot write its list of memory while somebody asks it for that size.
  [ -e /run/raise/growing ] || [ "$(cat /sys/kernel/kexec_crash_size)" = 0 ]
}
fail() { # fail <where it is written down> <reason>: a line for each
  # In one step, so that nobody finds a file without the reason in it.
  # Under a name of its own: the start of the worker does not wait for the one that makes an image.
  echo "${2//NOT PROTECTED: /}" | tee "$unready.new.$$"
  mv "$unready.new.$$" "$unready/$1"
  exit 1
}

state() {
  local said
  # When it does not answer raise loaded says so.
  [ "$(timeout -k 2 20 bash "$lib/role.sh")" = machines ] || return 0
  # With machines on it the module has the places already, and it does not take others under these.
  if ! grep -q . /sys/module/virtax_host/parameters/crash_kept; then
    said=$("$lib/raise-state" arm 2>&1) || fail state "after a crash no machine could go on: ${said#raise-state: }"
  fi
  rm -f "$unready/state"
}

# Puts it into a folder of this call, whose name is $work from then on. The caller holds the lock.
make_image() {
  local said drivers driver words=()
  # Left by one that was ended in the middle.
  find "$lib" -maxdepth 1 -name 'new.*' -exec rm -r -- {} +
  work=$(mktemp -d "$lib/new.XXXXXX")
  # shellcheck disable=SC2064 # the folder of this call
  trap "rm -r -- '$work'" EXIT
  said=$(timeout -k 2 60 bash "$lib/net-image.sh" --program "$lib/raise-net" --out "$work/net" --kernel "$release" 2>&1) ||
    fail image "the network's part of the second Linux cannot be made: ${said##*$'\n'}"
  drivers=$(timeout -k 2 60 "$lib/raise-next" image "$work/next") ||
    fail image "${drivers:-raise-next image does not say what is wrong}"
  for driver in $drivers; do words+=(--driver "$driver"); done
  said=$(timeout -k 2 120 bash "$lib/build.sh" --first "$lib/raise-first" --out "$work/image" --kernel "$release" "${words[@]}" \
    --add "$work/net" --add "$work/next" 2>&1) || fail image "the second Linux' image cannot be made: ${said##*$'\n'}"
}

same() {
  local work
  # A look that is behind all others here can run out of time. Then the next one finds what is wrong, and writes it down.
  fail() { echo "$2"; exit 1; }
  exec 9> /run/raise/arm.lock
  # Somebody makes one right now. Whether it is the same can be asked after that.
  flock -n 9 || exit 75
  make_image
  cmp -s "$work/image" "$image" || fail image 'another image would be made now'
}

image() {
  local work
  # The one that is loaded is not this one, so there is nothing to write down about it.
  fail() { echo "$2"; exit 1; }
  release=$1 image=$lib/second-$1.img
  [ -d "/lib/modules/$release" ] || fail image "there are no modules for Linux $release"
  make_image
  sync "$work/image"
  mv "$work/image" "$image"
  sync "$lib"
}

now() {
  local work said live end=$((SECONDS + 120)) since begun
  ! no_place || { echo 'this is a second Linux, and there is no place for the next one'; return 0; }
  # Not two at a time: this one waits, and then finds that nothing has changed.
  exec 9> /run/raise/arm.lock
  flock 9
  since=$(cut -d. -f1 /proc/uptime)
  doing() { echo "$since $1" > "$making"; echo "$1"; }
  # The kernel to load lies in /boot.
  # ignored: it says so itself when that has no drive, and what is missing is named below.
  bash "$lib/boot.sh" || true
  doing 'virtax is asked where this KVM keeps a machine'
  # ignored: it says why itself, and connections go on without it.
  bash "$lib/arm.sh" state || true
  # Most often nothing has changed since the last start, and what comes now takes some seconds.
  if [ "$(cat /sys/kernel/kexec_crash_loaded)" = 0 ] && [ -e "$image" ]; then
    doing 'the one of an earlier time is loaded'
    : > "$early"
    # Why it could not be is asked again with the new image.
    if said=$("$lib/raise" arm); then echo "$said"; else rm -f "$early"; fi
  fi
  # The list is right only when virtax has made its network, some time after its services have started.
  doing 'virtax has not made all of its network yet'
  until said=$(timeout -k 2 20 "$lib/raise-net" status /keep/raise/net.json); do
    if [ "$SECONDS" -ge "$end" ]; then
      # It says besides what it left out and what a person should know, and those are no reasons.
      said=$(sed -n '/^NOT PROTECTED: /p' <<< "$said")
      fail image "${said:-NOT PROTECTED: raise-net status does not say what is wrong}"
    fi
    sleep 1
  done
  doing 'its image is made'
  begun=$(clock)
  make_image
  # Of a Linux that this server had before.
  find "$lib" -maxdepth 1 -name 'second-*.img' ! -path "$image" -delete
  if cmp -s "$work/image" "$image"; then
    echo "$begun" > "$made"
    rm -f "$unready/image" "$early"
    ! "$lib/raise" loaded > /dev/null || { echo 'the second Linux that is loaded is as it would be made now'; return 0; }
  else
    # A crash can come right after this, and the second Linux loads the next one from here. Without this the drive can have
    # the name and an empty file.
    sync "$work/image"
    mv "$work/image" "$image"
    sync "$lib"
    echo "$begun" > "$made"
  fi
  doing 'it is loaded'
  # The second Linux goes on with what is on the drive, and so does the start after it. What was installed a moment ago,
  # our programs, virtax's or a module of the kernel, can still be in memory alone.
  timeout -k 2 60 sync -f "$lib" /usr/local /lib/modules ||
    echo 'note: the drive did not take everything in 60 s. After a crash now, files that are new can be empty.'
  if ! said=$("$lib/raise" arm); then
    said=$(sed -n '/^NOT PROTECTED: /p' <<< "$said")
    [ -n "$said" ] || fail image 'raise arm failed and does not say why'
    # What raise loaded finds by itself is not written down as well: it would go on saying it after a person has put it
    # right.
    rm -f "$unready/image"
    # ignored: it ends with 1 as long as there is a reason.
    live=$("$lib/raise" loaded) || true
    said=$(grep -vxF -- "$live" <<< "$said") || { echo "$live"; return 1; }
    fail image "$said"
  fi
  rm -f "$unready/image" "$early"
  echo "$said"
}

# Its drivers for the drives and the network are from the time when it was made, and only making it anew compares them.
due() { # due <how raise loaded ended> <what it said>
  local minutes=10
  [ "$1" != 0 ] || minutes=60
  [ -z "$(find "$tried" -mmin "-$minutes" 2> /dev/null)" ] || { [ "$1" != 0 ] && [ "$2" != "$(cat "$tried")" ]; }
}

# systemd takes a unit of this name in /etc for ours. Whoever put it there loads the second Linux with it, maybe another
# one, and so nothing else does.
theirs() { [ -e /etc/systemd/system/raise-arm.service ]; }

# Milliseconds since this Linux started.
clock() { awk '{ printf "%d\n", $1 * 1000 }' /proc/uptime; }
# raise asks how old that is.
watched() { clock > /run/raise/watched; }

# `now` is over. One that was killed, or whose command failed without a word, has written no reason down, and raise loaded
# sees only the image from before.
over() {
  local ended=$?
  watched
  if [ "$ended" != 0 ] && "$lib/raise" loaded > /dev/null; then
    echo "the second Linux' image was not made anew: what makes it ended with $ended and gave no reason" > "$unready.new.$$"
    mv "$unready.new.$$" "$unready/image"
  fi
  # ignored: these are the reasons that watch compares its own with, and this was a look as well.
  "$lib/raise" loaded > "$tried" || true
}

# What a comeback leaves in /keep is gone when that is made anew, as at each start behind which the memory was lost. So it
# is on the server's own drive as well, and raise status reads both. Nothing there is replaced before all that goes into the
# new file was read and written. SEEN is the root of another server's files, for the test.
remember() (
  from=${SEEN:-}/keep/raise to=${SEEN:-}/var/lib/raise
  # Only root gets into /keep, so only root reads the copies.
  umask 077
  put() { sync "$to/$1.new" && mv "$to/$1.new" "$to/$1" && sync "$to"; }
  copy() {
    local names files file
    # The timer and the start of the second Linux may both do this. One that hangs keeps the other from it, not from its end.
    exec 8> "${SEEN:-}/run/raise/remember.lock" && flock -w 20 8 || return 1
    # First, because all that follows can fail or be ended. Those of an earlier version could be read by everybody, and so
    # could what one that was ended had begun: a file that is there keeps its mode when it is written again.
    for file in wakes.jsonl went.json words.json; do
      rm -f "$to/$file.new" || return 1
      # Not where the mode is right already: to set the same one is a change to the file too, and raise-watch looks at
      # everything after each change.
      [ ! -f "$to/$file" ] || [ "$(stat -c %a "$to/$file")" = 600 ] || chmod 0600 "$to/$file" || return 1
    done
    if [ -f "$from/wakes.jsonl" ]; then
      # By its name in the folder: a file that cannot be read is there, and one that is not there is no history. The shell
      # looks itself, because a program that fails says no as well.
      names=$(ls -A "$to") || return 1
      files=("$from/wakes.jsonl")
      [[ $'\n'$names$'\n' != *$'\nwakes.jsonl\n'* ]] || files=("$to/wakes.jsonl" "${files[@]}")
      # Each file ends with a line of its own, also one that was cut off there.
      for file in "${files[@]}"; do cat "$file" || exit 1; echo; done |
        awk '$0 != "" && !there[$0]++' > "$to/wakes.jsonl.new" || return 1
      if cmp -s "$to/wakes.jsonl.new" "$to/wakes.jsonl"; then rm "$to/wakes.jsonl.new"; else put wakes.jsonl || return 1; fi
    fi
    # Each of these is about the newest crash alone. One without a word in it says nothing about it.
    for file in went.json words.json; do
      [ -s "$from/$file" ] || continue
      cmp -s "$from/$file" "$to/$file" || { cp "$from/$file" "$to/$file.new" && put "$file"; } || return 1
    done
  }
  copy || { echo "note: what is known of crashes could not be copied to $to"; return 1; }
)

watch() {
  local said rc=0
  # First: with this look somebody looks again, and what comes later can take minutes.
  watched
  # ignored: it says so itself, and the look goes on.
  remember || true
  said=$("$lib/raise" loaded) || rc=$?
  if ! no_place && ! theirs && due "$rc" "$said"; then
    # ignored: the next line asks again, and has its reasons too.
    bash "$lib/arm.sh" now || true
    rc=0
    said=$("$lib/raise" loaded) || rc=$?
    watched
  fi
  if [ "$rc" = 0 ]; then
    rm -f "$told"
  elif [ -z "$(find "$told" -mmin -60 2> /dev/null)" ] || [ "$said" != "$(cat "$told")" ]; then
    echo "$said" | tee "$told"
  fi
  no_place || return "$rc"
}

case ${1:-} in
  state | same | watch | remember) "$1" ;;
  image) [ -n "${2:-}" ] || exit 2; image "$2" ;;
  now)
    trap over EXIT
    (now)
    ;;
  *) sed -n '3s/^# //p' "$0" >&2; exit 2 ;;
esac
