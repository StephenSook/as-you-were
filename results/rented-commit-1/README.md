# One COMMIT on the real server, while its Linux panics

Played on 25 December 2026 on the rented server, with the build 59704e324c85, after all the counted crashes there. Postgres 16.16 ran in a virtax machine on it. `psql` ran on another server and spoke to it over the network.

**A program typed.** [`term.py`](term.py) holds `psql` in a terminal and presses each key: BEGIN, INSERT, SELECT. Then the server was made to panic, and one second after that order the program pressed Enter behind `COMMIT;`. Nothing was asked before it.

| | |
|---|---|
| The order to crash | 20:04:38 UTC |
| Enter behind COMMIT | 1.00 s after the order <!-- fact: rented-commit-1-sent-after-order-s --> |
| COMMIT waited | 1.78 s, and the answer was COMMIT. `psql` itself says 1,781 ms <!-- fact: rented-commit-1-waited-s --> |
| The transaction | 745 before the crash and after it <!-- not a result: read out of psql/result.json --> |
| Its process in Postgres | 66 before and after <!-- not a result: read out of psql/result.json --> |
| The row | there. A new `psql` saw 0 rows before the crash and 1 after it |
| Postgres itself | the same start time before and after |
| After that | 60 questions for the time, until 85 s after the order: 60 answers <!-- not a result: read out of psql/result.json --> |

**It is one crash.** It shows what somebody at `psql` sees, and is no measurement. The rule for a second one was set before it: only if the recording is broken, and never because of what came out. The recording is whole, so there is no second.

**Two calls stopped before their order to crash,** and nothing was crashed in them. In the first, one of ten pings to the calling server got no answer. In the second, the trial without a crash, which comes before each crash, did not go through: `term.py` had started `psql` in a way that failed on that server. I repaired that, and played the whole scene there without a crash, before the third call. Their logs are in `not-begun/`.

**The files.** `psql/psql.cast` is the terminal as it was recorded, and `console.cast` the server's serial console (asciicast v2: `asciinema play` plays them). Each counts from its own start. `psql/keys.jsonl` has each key with its time, `psql/psql.log` what `psql` itself wrote down, `psql/result.json` all the numbers. `python3 term.py whole psql` compares the recording with the sum that was taken when it ended, and `python3 term.py words psql` says again what came out. The port of Postgres was open for the calling server alone: `port-before.txt` and `port-after.txt` say what a third server got. The names of the servers are replaced, and signs that were only noise on the serial line are left out. `term.py` is as it ran, but for the name of a server in one of its comments. The script around it, which makes the machine and orders the crash, is not here, because it is written for these servers.

The same with virtax alone was not played on this server. On virtual servers there is one session of each: [`results/psql-pair`](../psql-pair/README.md).
