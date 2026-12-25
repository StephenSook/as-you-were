Only on the branches look/slow-3 and look/slow-4. `../begin.sh` makes one machine on each of five servers, one after the other on one computer:
virtax alone; virtax alone on a server with our installer's words on its kernel line; virtax alone on a server with as little
memory as ours has left; our build with a machine that is not kept; our build as it is installed. What is asked, and what
counts, stands at the head of `.github/workflows/slow4.yml` (and of slow3.yml on its branch), written before the first run.

The script also knows two sides "nofolder-...", which no order of the workflow has. SUCH A SERVER WOULD LOSE CONFIRMED WRITES IN
A CRASH: its storage server runs without its folder in /keep. They are there to measure, and are no way to run our build.

- `inside.py` runs in the machine, answers, and says what its Linux has counted for its disks.
- `server_numbers.py` runs on the server: KVM's counts for one machine, the server's processor ticks, its drives, each unit's
  processor time.
- `between.py` reads what that said before the order for a machine and after its first answer.
