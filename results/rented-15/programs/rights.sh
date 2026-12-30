#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# rights.sh, on the server that has virtax and my programs, as root: who may read what they keep. It reads names and rights and no content, and it
# changes nothing. For each folder: rights, owner, group and name of it and of everything below. Then the same questions asked as a user who is
# not root: can this user go into the folder, and does any file below open for this user?
set -u
for place in /keep /keep/machines /keep/worker /var/lib/virtax /run/virtax /etc/virtax /var/lib/virtax/put-away "$@"; do
  echo "== $place"; [ -e "$place" ] || { echo 'is not there'; continue; }
  find "$place" -xdev -exec stat -c '%a %U %G %F %n' {} +
  echo "-- as a user who is not root (65534):"
  if setpriv --reuid 65534 --regid 65534 --clear-groups -- ls "$place" > /dev/null 2>&1; then echo 'can list the folder'; else echo 'cannot list the folder'; fi
  opened=$(find "$place" -xdev -type f -print0 | setpriv --reuid 65534 --regid 65534 --clear-groups -- xargs -0 -r sh -c 'for f; do head -c 1 "$f" > /dev/null 2>&1 && echo "$f"; done; true' sh)
  echo "files that open: $(grep -c . <<< "$opened")"; while read -r one; do [ -z "$one" ] || echo "  $one"; done <<< "$opened"
done
