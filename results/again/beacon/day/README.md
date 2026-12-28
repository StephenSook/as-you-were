# The 24 hours were lost after 12 hours and 41 minutes: 1,082 crashes were held, and at the next one the machine broke

**This row was lost.** It was to go on for 24 hours, or until the first fault, on one virtual server. The fault came at crash 1,083.

**1,083 crashes in 12 h 41 min: the program that played them counted 1,082 as held, and then the row ended. The server was protected again after each of the 1,082 and whole after 1,082 of 1,082. It wrote: LOST in round 1083 at 18:40:47.250 UTC: the machine looks at its memory: not within 60 s (None). It calls a crash a round. Of the three counts the loop's own says HELD, the second says NOT COUNTED: FileNotFoundError: numbers.txt, the third says NOT KNOWN asks unusual field 6 step, listens unusual field 6 step, bad numbers.txt.gz, no disk start, disk asks empty, asks unmatched suffix, disk listens empty, listens unmatched suffix.**

**It is a virtual server, and nothing here says that a real one goes on for that long.** The line above is what [`tests/chain/hours.py`](../../../../tests/chain/hours.py) prints. Its SHA-256 stands in the plan, so the line could not be chosen after the row.

## How it ended

**The server came back after all 1,083 crashes. After the last one the machine on it still answered, but its program did not go on as it has to.** What is tested here is that the machine goes on. So this is a loss.

- The program in the machine looks at 80 MiB of its own memory every 5 seconds. After crash 1,083 it looked twice more, the second time 11.9 seconds after the panic, and then not again. The program that plays the row waits 60 seconds for the next look. None came, and by the plan that is a fault.
- Both connections were still open, and no line of either was missing or came twice. An answer took about twice as long as in the hours before.
- The machine's own file could not be read, because "the machine's worker, or init in the machine, does not answer" (`left.txt`). Init is the first program in the machine, and the server asks it when it wants something from there.
- The second count could not be made without that file. The third one found no line missing and no wrong page, but it says NOT KNOWN: for that file, and because the number of the machine's looks once jumped by more than the time allows, right after crash 1,010.

**The trouble began more than an hour before.** We have a lead to the cause, and no proof of it. This is what we saw:

- After the comeback of crash 1,000, at 17:28:49 UTC, the machine's own init said for the first time "Too many open files", and soon after that it stopped answering the server. This is our own word: it stands in the server's own journal, and no file here shows it.
- With the comeback of crash 1,002, at 17:30:32, the machine became slower all at once. Half of the answers had come within 5.7 ms, and from then on half of them came within 11.3 ms. That stayed so until the end. We counted it from `asks.txt`, which is too large for this folder.
- From then on the two processors that the server had were busy for 98 % of the time. Before, it was mostly about 40 %, and up to 82 % in the hours when other work ran beside it. The server's own work went from about 30 % to 72 %. [`processors.txt`](processors.txt) has both, 10 minutes at a time. In our one look into the server the program that runs the machine used the most.
- After that there were long pauses, also when a comeback was already over. The table of the hours below has only the silence at each crash. So here are the 7 pauses that began more than 5 seconds after a panic. No line was lost in them.

| Began at, UTC | How long | After crash | How long after its panic |
|---|---|---|---|
| 17:35:28 | 18.5 s | 1,008 | 26 s |
| 17:51:01 | 2.8 s | 1,027 | 10 s |
| 17:55:06 | 21.5 s | 1,032 | 21 s |
| 18:14:11 | 7.9 s | 1,053 | 16 s |
| 18:31:06 | 13.7 s | 1,072 | 25 s |
| 18:39:39 | 3.4 s | 1,083 | 8 s |
| 18:40:16 | 28.4 s | 1,083 | 45 s |

[`pauses.txt`](pauses.txt) has all 46 times over 2.5 seconds without a new line, those at a crash too: 21 in the first 1,001 crashes, and 25 in the 82 since then.

**The lead.** After the row we measured on other virtual servers. After each comeback one more connection stays open in the machine's init. The same happens after each hibernate and wake with virtax 0.1.19 alone, without any part of ours. We reported it to virtax's makers, with the numbers: [#2889](https://github.com/boxd-sh/virtax/issues/2889). That fits to init's first "Too many open files" at crash 1,000. But these files do not prove that it is what ended this row, and nothing here clears our build.

**We broke one rule of the plan.** It says of the server: "It is not restarted, not helped and not looked into by hand while the row runs." We looked into it once: one login, from 18:23:39.321 to 18:23:40.312 UTC, between crash 1,063 and crash 1,064. It only read. [`look-inside.txt`](look-inside.txt) has the commands and the answer. The trouble was 55 minutes old by then, and the row was lost 17 minutes later. We do not think that the look had a part in that, and we cannot exclude it. We had meant to look a second time in the last of the 24 hours, which the plan forbids too. It did not come to that.

## Start and end

The start was on 2026-12-28 at 05:56:56 UTC, and it was over at 18:41:25 UTC. The build is 16489dd1d84f. [`day-plan-3.txt`](../day-plan-3.txt) is the plan, public on 28 December 2026 at 05:54:50 UTC. The line for this start was public at 05:56:39 UTC, and the line for its end at 18:51:21 UTC. The three times at which something was public are those of GitHub's list of activity. There is no second row.

## The times by the hour

The longest silence at the 1,082 crashes that held was 7,527 ms, at crash 1045, 18:07:28.184 UTC. Crash 1,083 is not in that. Its silence was 8.5 s. The longest pause of the whole row was 28.4 s, after that crash, and the longest one between two held crashes 21.5 s. Both are in the table above.

| Hour | Crashes | Silence, middle, ms | Silence, most, ms | Protected again after, middle, s | most, s | Stays away, most, MiB | Not whole | Load, most |
|---|---|---|---|---|---|---|---|---|
| 1 | 88 | 1,768 | 4,788 | 7.6 | 13.6 | 352 | 0 | 7.2 |
| 2 | 85 | 1,809 | 3,764 | 8.1 | 10.3 | 256 | 0 | 19.1 |
| 3 | 85 | 1,793 | 3,782 | 8.0 | 10.3 | 256 | 0 | 18.4 |
| 4 | 85 | 1,798 | 3,666 | 8.0 | 9.9 | 256 | 0 | 20.5 |
| 5 | 89 | 1,760 | 1,838 | 7.8 | 8.7 | 256 | 0 | 12.9 |
| 6 | 89 | 1,777 | 1,949 | 7.6 | 8.6 | 256 | 0 | 12.4 |
| 7 | 83 | 1,769 | 1,824 | 7.4 | 8.5 | 256 | 0 | 11.7 |
| 8 | 87 | 1,766 | 1,889 | 7.6 | 8.3 | 256 | 0 | 11.5 |
| 9 | 86 | 1,773 | 3,655 | 7.4 | 9.3 | 256 | 0 | 10.4 |
| 10 | 89 | 1,775 | 1,832 | 7.5 | 8.6 | 256 | 0 | 6.1 |
| 11 | 88 | 1,766 | 1,824 | 7.3 | 8.0 | 256 | 0 | 2.0 |
| 12 | 81 | 1,787 | 4,092 | 7.8 | 11.5 | 256 | 0 | 3.8 |
| 13 | 47 | 1,865 | 7,527 | 10.4 | 11.4 | 256 | 0 | 3.9 |

The server had two processors of the computer, one core with two threads, at the lowest priority, and other work ran beside it, most of all in the first ten hours. So these times are no measure of speed. When the trouble began, little other work ran: from crash 1,000 on the load was at most 3.9.

## The beacon

Of the numbers of the beacon that came, the longest wait was 3.25 s after one was due, and 0 questions had no answer. 1,083 draws, wrong: crash 156.

**One draw is flawed.** For crash 156 the service said before the time of its round that the round is there already (answer 200), where it has to say that it is not (425). We do not know why. The pause and the processor follow from the round's signature as for all others, and the row had named that round 11 seconds before it was due. But for this one crash the files do not show that the number was not known before.

Anybody can ask the service for each number again:

    python3 tests/chain/beacon.py check results/again/beacon/day --ask

It ends with an error and names crash 156, for the reason above.

## What this does not show

- A real server.
- How often a crash goes wrong. It is one start of one server, and its crashes are not independent of each other.
- That another machine would break at the same place. It was one machine, and it was never restarted.
- A hang, lost power or a broken drive. Each crash was ordered.

## The files

- `rounds.jsonl` has a line for each crash that was held, and `draws.jsonl` each number of the beacon.
- `own-count.txt`, `second-count.txt` and `third-count.txt.xz` are the words of the three counting programs, `stopped.txt` and `left.txt` those of the program that played the row. In the third one the path of the folder on our computer is taken out.
- `looks.jsonl.xz` is what each Linux had of the server, `whole.txt.xz` what the program says that compares them, and `panics.txt` when the console showed each panic.
- `rounds.txt.xz` is what the loop said of each crash, `second-linux.txt.xz` what each second Linux said on the console, and `meta.json` what was played, with the machine's last words.
- `pauses.txt` has the pauses, `processors.txt` the two processors, and `look-inside.txt` our one look.
- `notes.txt.xz` has the memory and the load of the computer, once a minute, and the time of our look.
- [`LEFT-OUT.txt`](LEFT-OUT.txt) has the SHA-256 of the files that are too large for the repository. Without them a reader cannot repeat the counts.
