# Plan for the corrected install pages from end to end, on a server whose system is installed anew: who may read what is kept, and five rounds of two crashes

This page is a plan. It says nothing about what comes out. It is public before the system of that server is installed anew. `what.txt` beside it has the SHA-256 of the build and of each program that is new, and `programs/` has these programs.

**Why once more:** on 30 December the build came onto the third rented server from the public pages alone, and the pages had two gaps ([`rented-13`](../rented-13/README.md#part-1-installed-with-gaps)). None said how virtax comes from this release, and a script broke off and left a watchdog on, which I stopped by hand. Both are closed on the pages since. **But the pages as they are now were never followed from end to end.** This plan does that on a server that has nothing on it but its fresh system.

## What is asked

1. **Can the pages as they are now be followed from the first line to the yes of `raise status`,** in one go, without a gap and without a command that no page names?
2. **Who may read what virtax and my build keep on that server?** virtax's release 0.1.28 of 30 December says that what every release since 0.1.11 kept on disk could be read by all users. My build stands on 0.1.19.
3. **Does this server keep its machines too,** through five rounds of two crashes, when the pages alone have set it up?

## The server and the build

- **The server is the one of [`rented-13`](../rented-13/README.md) and [`rented-14`](../rented-14/before.md).** Its system is installed anew before this, by the provider, from the provider's own panel: Ubuntu 24.04, as on the first day. I cannot rent a fourth one beside it.
- **What that shows:** nothing of the earlier installation is left on its system drive. No file, no setting, no package and no kernel of mine. So whatever the pages leave out is missing here too. `server.txt` shows that before the first command.
- **What it does not show:** that the pages work on another server. It is the same hardware, with the same drives, network card and firmware, and the same image of the same provider. The second drive had no part in the earlier installation. What the firmware keeps by itself is not wiped.
- **Before anything on it is changed, [`server.txt`](server.txt) gets its dated block and is public,** as in `rented-13`. Addresses, serial numbers and the provider's own ids are left out.
- **The build** is the public release `build-969a6ec05115`: https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115. SHA-256 of its `release.txt` 6753a167ad973368ebf44bce71a041a737b3e9f2afb799915011596063cecbe8. Nothing in it is changed for this plan, whatever comes out.

## Part 1: the pages from end to end

**The pages** are the README and [`docs/INSTALL.md`](../../docs/INSTALL.md) as they are public in commit [`6817a092cfcf`](https://github.com/StephenSook/as-you-were/tree/6817a092cfcfe4d855aca37148c52131504ced5b), what these two link to, the release page, virtax's own public pages, and Ubuntu's own. They are not changed between that commit and the end of this part.

1. The first command is given on the server as the provider's installation left it. The last one asks `raise status`. Then one machine is made as virtax's page says, and it answers over its port. Nothing is crashed.
2. **Every command is recorded** with its begin, its end, its exit code, what the terminal showed, and the line of the page that told me to give it, also the wrong ones: `install/steps.tsv` and `install/terminal.txt`, by the same recorder as in `rented-13`. Looking at something is marked LOOK, waiting is marked WAIT.
3. **When the pages do not say how to go on,** that is written down where it happens: the step is marked NOT FROM THE PAGES, with what was missing. Then I may do what is needed, and the record goes on. The page is mended afterwards and not during the run.
4. **There is one run.** Whatever comes of it stands. It is not made again, and a better one does not take its place.

| Word | When |
|---|---|
| **AS WRITTEN** | The yes came, and no step was NOT FROM THE PAGES |
| **WITH GAPS** | The yes came, and at least one step was. The page of the results names each |
| **NOT INSTALLED** | No yes within 2 hours, or a file of mine that is not public was needed |

Beside the word stand three times: from the first command to the yes, how much of it was waiting for restarts, and how much was reading and typing.

## Part 2: who may read what

After part 1, while one machine runs, and before any crash, [`programs/rights.sh`](programs/rights.sh) is called as root. It changes nothing and shows no content. For each of these places it gives the rights, the owner and the name of everything below it, and then it asks as a user who is not root whether that user can list the folder and which files open:

- `/keep`, `/keep/machines` and `/keep/worker`: what my build keeps in memory, so that machines can go on
- `/var/lib/virtax`, `/run/virtax` and `/etc/virtax`: what virtax keeps
- `/var/lib/virtax/put-away`: the file into which virtax can put memory of machines. Its `cluster.toml` has that switched off unless somebody switches it on, so I expect that it is not there. Then this part says nothing about it.

The page of the results has the whole list. Ids of machines may stand in it.

## Part 3: five rounds of two crashes

**It is a counted series, with the rules of [`rented-13`](../rented-13/before.md#part-3-50-rounds-of-two-crashes).** The round, the programs, the words, the three counters, the repaired one that decides nothing, and what ends the series are the same. The programs are the ones that played there, with the changes that [`changes.txt`](../rented-13/changes.txt) tells. Only this is different:

- **Five rounds, fixed here,** so ten crashes. At the first round that is not held the series ends.
- **`programs/series.py`** is the one of `rented-13` with other numbers: five rounds, another last moment, and a ledger of its own.
- **`programs/server.json`** has empty places. `look.py` of `rented-13` reads them on the fresh system, and then the file is public together with `server.txt`.
- **The processors of the five first crashes** are the first five numbers that `order.py` of `rented-13` draws from one round of the public beacon drand. That round is named in `starts.txt` before it is due.
- **The last moments:** the series does not begin after 31 December, 20:00 UTC. No round begins after 21:00, and no crash is ordered after 21:15.
- Before round 1 the trial of `rented-9` is made on this server, without a crash. `real.sh` calls `round.py` for it and not `real.py`, because the last moment that `real.py` has in it is over. Both make the same trial.

The orders that the asking server may give are the same list as in `rented-13`, because the processors are as many: SHA-256 ff735915b697e498c1b3453cae56ee945a9325bf222305eb9d27956d26e9e377. My own computer signs the logins on this server's console, as there.

## What I expect

- **Part 1: AS WRITTEN.** The place where I am least sure is the kernel. The server comes with one that my build does not take, and Ubuntu's own list can bring another one than on 30 December. On that day it was 7.0.0-44. My build takes 7.0.0-56 as well.
- **Part 2:** only root gets into `/keep`, because it is made with the rights 0700, and so are the two folders in it. For what virtax keeps I expect what its release says: other users can read it.
- **Part 3: 5 of 5.** As on the server before, I expect that the second Linux waits 5 seconds for a USB controller after each first crash, so that the asking connection is silent for about 8 or 14 seconds then, and for 3 to 4 after each second crash.

**Five rounds show little by themselves.** With 5 of 5 held the true share could still be 48 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95%, 0.025^(1/5) = 0.478 --> They are here to see that what the pages install by themselves keeps its machines, as the server of the 50 rounds did, on which I had stopped a watchdog by hand.

## What is published, whatever happens

Every command of part 1 with what the terminal showed, the whole list of part 2, each round with its raw files, the ledger, every start with its time in `starts.txt`, and what differs between this plan and what was done. When a part is not played, the page says so in its title or at its top. If the new installation of the system fails, the page says that and nothing else is played. The page of the results is `README.md` beside this one.
