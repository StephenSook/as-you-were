# The corrected install pages, followed from end to end: as written, and 5 of 5 rounds held after it

This is what came of [the plan](before.md) that was public before the system of the server was installed anew. The build is the one that is handed in: the public release `build-969a6ec05115`.

| Part | What came of it |
|---|---|
| 1. The pages from end to end | **AS WRITTEN.** 12 minutes and 3 seconds from the first command to the yes of `raise status`, and nothing was missing on the pages |
| 2. Who may read what | **Only root gets into `/keep`,** where my build keeps the machines. What virtax keeps on the server's own disk every user can read, as virtax's makers say of this release |
| 3. Five rounds of two crashes | **5 of 5 held,** 10 crashes |

- **It is the same server as in [`rented-13`](../rented-13/README.md), with a new system on it.** So this shows the pages on a fresh system, and not on another kind of server. Nothing of the earlier installation was left ([`server.txt`](server.txt)).
- **I had done it once before,** that same morning, and I wrote the commands down from the page before the first one. So the 102 seconds of reading and typing are not what a stranger needs. The steps are.
- **Five rounds show little by themselves** ([below](#part-3-five-rounds-of-two-crashes)).

## Part 1: as written

| | This time | The first time, with two gaps ([`rented-13`](../rented-13/README.md#part-1-installed-with-gaps)) |
|---|---|---|
| From the first command to the yes | 723 s, from 22:33:50 to 22:45:53 UTC on 30 December | 1,111 s |
| Of it, waiting for two restarts | 550 s | 547 s |
| Of it, commands that loaded something | 56 s | 61 s |
| Of it, reading and typing | 102 s | 465 s |
| Commands that no page told me | **0** | 5, for 2 things that were missing |

[`install/steps.tsv`](install/steps.tsv) has every command with its time, its exit code and where it came from. [`install/terminal.txt`](install/terminal.txt) is what the terminal showed. No command ended with an error. The first machine that was made after it answered over its port. I asked it from my own computer, so that answer is not in the terminal's record.

**The two gaps of the first time are closed:**

1. **How virtax comes from this release:** the page names `tests/metal/virtax.sh` now, and it did all of it with one call.
2. **The watchdog:** that script went through to its end this time, in 43 seconds, and switched the server's watchdog off by itself.

**The kernel** was where I was least sure. The server came with 6.8.0-155, and the line that the page has since then brought 7.0.0-44, one of the three that my build takes.

**What a reader should know who does the same:**

- **Two steps stand not in the install page itself but in [the limits](../../docs/LIMITS.md#the-whole-list) that it links to:** the three lines for the server's firewall (`ufw`), and the line that keeps the driver `irdma` away. I took both from what the programs said. `preflight.sh` prints the second one where you see it. The warning on the firewall does not come onto the terminal: `virtax.sh` writes it into `/root/cluster/install.txt`, and I looked there because I knew of it. In the record both are marked SAID.
- **One line looks like an error and is none:** `curl: (7) Failed to connect`, while `virtax.sh` waits for its own small file server to come up. It asks again by itself.

**Ubuntu's own updates were switched off after this part,** at 22:47 UTC and before the first crash, as the first time, so that no other kernel comes in between.

## Part 2: who may read what

[`rights.txt`](rights.txt) is the whole list, read at 22:46:41 UTC as root, with one machine running and before any crash. Then the same places were asked as a user who is not root.

| Place | What it is | That user can list it | Files in it that open for that user |
|---|---|---|---|
| `/keep`, `/keep/machines`, `/keep/worker` | what my build keeps in memory, so that machines can go on | **no** | **0** |
| `/etc/virtax` | the settings of virtax's services | no | 0 |
| `/var/lib/virtax` | what virtax keeps on the server's disk | **yes** | **224** |
| `/run/virtax` | what virtax has while it runs | **yes** | **5** |
| `/var/lib/virtax/put-away` | the file for memory that is put away | it is not there | |

- **`/keep` is closed by its own folder,** which has the rights 0700. Below it 14 files have 0644, so they would open if that folder ever did. `raise arm` refuses a server where it is open.
- **Among the 224 is `pool.img`,** by its name the pool in which virtax keeps disks, and the data of the layer that came from the image. The data of the running machine's own layer was closed (0600). Most of the others are the records of virtax's three services. 3 of the 5 in `/run/virtax` are logs of the machines' monitors.
- **It is as virtax's makers say.** By the notes of [v0.1.28](https://github.com/boxd-sh/virtax/releases/tag/v0.1.28) every user of a server could read this in every release since v0.1.11, and v0.1.28 makes it root's alone. My build stands on v0.1.19 and does not have that repair. **So give no other user a login on such a server** ([the limits](../../docs/LIMITS.md#the-whole-list)).
- I looked at names and rights only. What stands in those files I did not read.

## Part 3: five rounds of two crashes

**5 of 5 rounds are held, by all three counters.** That is 10 crashes, from 23:10 to 23:49 UTC on 30 December. In each round both machines went on after both crashes, on the same three connections, and the checks of the asked machine's memory found no wrong page. The three counters look at the asked machine alone. That the loaded one went on is the word of one check, from the record of its connection and its disk (`load/word.txt`). No round broke off and none was started twice.

One round is a usual start of the server, a crash on a drawn processor under load, and then one on processor 0. The processors came from round 35289505 of the public beacon drand, which was named in public six minutes before it was due ([`order.txt`](order.txt), [`starts.txt`](starts.txt)). A trial without a crash went before them, on its first try.

`table.py` of [`rented-13`](../rented-13/table.py) makes this table out of the files. A silence has two values: of the connection that asks, and of the one that listens.

| Round | Processors | Word | Crash 1: the one that asks was silent, the one that listens | Crash 2 | First yes of `raise status` after each | Waited for a USB controller | An interrupt was left | The journal of the logins |
|---|---|---|---|---|---|---|---|---|
| 1 | 6, 0 | HELD | 14.4 and 8.0 s | 3.7 and 2.5 s | 24.0 s and 15.0 s | crash 1 | no | whole |
| 2 | 10, 0 | HELD | 14.4 and 7.9 s | 3.6 and 2.5 s | 24.1 s and 15.0 s | crash 1 | no | whole |
| 3 | 6, 0 | HELD | 14.4 and 7.9 s | 3.7 and 2.5 s | 24.0 s and 14.9 s | crash 1 | no | whole |
| 4 | 7, 0 | HELD | 14.3 and 7.8 s | 3.6 and 2.6 s | 23.9 s and 15.0 s | crash 1 | no | whole |
| 5 | 6, 0 | HELD | 8.0 and 8.0 s | 3.6 and 2.4 s | 21.0 s and 14.9 s | crash 1 | no | whole |

- **It is what the 50 rounds of `rented-13` had shown,** on a system that the pages alone had set up. After each first crash the second Linux waits 5 seconds for a USB controller. So the connection that listens was silent for about 8 seconds, and the one that asks for 14, in one round for 8. After the second crash it was 2.4 to 3.7. [Why](../rented-13/README.md#why-the-first-silence-is-longer-here).
- **Nothing new stands in the kernel's logs.** After all 10 crashes I searched them for words like "error", "fail" and "timeout". Every kind of line that has one is in the logs of `rented-13` too ([`counted-again.txt`](counted-again.txt)). One processor did not wake at the first call after one of the 10 crashes, and ran some seconds later. In round 4 the load's first try for its connection was refused, before the crash, because its machine did not listen yet.
- **All counters gave the same files, byte for byte,** when I counted the five rounds once more on another computer.
- **No login with another key** stands in the server's journal in any round, and that journal was whole in all five.
- **An interrupt of the kind that gets stuck was left in none of the 10,** so they show nothing on that repair.

**Five rounds show little by themselves.** With 5 of 5 held the true share could still be 48 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95%, 0.025^(1/5) = 0.478 --> They are here to see that what the pages install by themselves keeps its machines, as the server of the 50 rounds did, on which I had stopped a watchdog by hand. It does so here.

## What differs between the plan and what was done

- **The commit of the pages had to be asked for by hand.** The page says to clone, and a clone brings the newest commit. The plan names an older one, so one command more went back to it. It is marked PLAN in the record. The scripts of the installation were the same in both.
- **My own program that waits for a restart was cut off once,** after 170 seconds, by a limit that I had set. I began it again. The wait has its whole length in the record, from the restart's order on.
- **The trial before part 3 was not quite the one of `rented-9`.** The plan says that `real.py` and `round.py` make the same trial. But `real.py` also draws a processor from the beacon in it, though nothing is crashed, and `round.py` does not. So the program that checks the draws had no file to read and broke off ([`try-1/draws.txt`](try-1/draws.txt)). The word of the trial does not ask it, and the five rounds need no such draw.
- **In the five rounds nothing differs from the plan.** The two programs that are new, `series.py` and `rights.sh`, are as they were in public before the installation, and `server.json` was filled in and public before the first command ([`what.txt`](what.txt)).

## Files

| Where | What |
|---|---|
| [`before.md`](before.md), [`what.txt`](what.txt) | the plan, and the sums of the build and of the programs that are new |
| [`server.txt`](server.txt) | the server with its new system, before anything on it was changed |
| [`install/`](install/) | part 1: every command and what the terminal showed |
| [`rights.txt`](rights.txt) | part 2: every place, folder and file with its rights |
| [`starts.txt`](starts.txt), [`order.txt`](order.txt) | every start of a part, and the draw of the processors |
| `round-1/` to `round-5/`, [`series.txt`](series.txt) | part 3: each round, and the ledger with the time of each begin and each word |
| `try-1/` | the trial before the five rounds |
| [`counted.py`](counted.py), [`counted.txt`](counted.txt) | the numbers of this page that other pages name, made from the files again. Written after the series |
| [`counted-again.txt`](counted-again.txt) | what the recount and the look through the logs gave |

Addresses, keys, ids and the provider's name are left out, with a word in brackets in their place.
