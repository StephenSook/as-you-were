Only on the branches look/slow-3, look/slow-4 and look/slow-5. `../begin.sh` makes one machine on each of some servers, one
after the other on one computer: virtax alone, our build, and servers that have one part of ours or lack one. Which sides
there are stands at the head of the script. What is asked, and what counts, stands at the head of the workflow of each
branch (slow3.yml, slow4.yml, slow5.yml), written before its first run.

SOME SIDES ARE SERVERS THAT DO NOT KEEP WHAT WE PROMISE: "nofolder-..." would lose confirmed writes in a crash, "free-noregion"
keeps no machine through one, "free-unarmed" is not protected against one. They are there to measure, and are no way to run
our build.

- `inside.py` runs in the machine, answers, and says what its Linux has counted for its disks.
- `server_numbers.py` runs on the server: KVM's counts for one machine, the server's processor ticks, its drives, each unit's
  processor time.
- `between.py` reads what that said before the order for a machine and after its first answer.
