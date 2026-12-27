# shellcheck shell=bash
# Read in by install.sh and remove.sh while they make the boot menu. A new kernel takes an old one away, and a menu that
# was begun before that would still name the old one. So no package comes or goes meanwhile: apt and dpkg lock this file,
# and wait or give up while somebody else has it. Their lock is one of fcntl, for which there is no command. The kind that
# is used here belongs to the open file, so it stays with this script when python3 has ended.
exec 8<> /var/lib/dpkg/lock-frontend
python3 -I - << 'PY' || { echo "Another program changes this server's packages, and it did not end in two minutes. Call this once more after it."; exit 1; }
import fcntl, os, struct, sys, time

whole = struct.pack("hhqqi", fcntl.F_WRLCK, os.SEEK_SET, 0, 0, 0)
for left in range(120, -1, -1):
    try:
        fcntl.fcntl(8, fcntl.F_OFD_SETLK, whole)
        break
    except (BlockingIOError, PermissionError):
        if not left:
            sys.exit(1)
        time.sleep(1)
PY
