# What the callers of a machine that cannot come back are told

25 December 2026, two crashes of a virtual test server with one kind of processor (`bash tests/rounds/next.sh left <n> <folder>`). Three machines run on it, and each has opened connections to the outside before the crash. The other end of each connection says something every 100 ms, as whoever waits for an answer does. The programs are those of commit 59704e324.

| Machine | `named-left` | `named-left-2` |
|---|---|---|
| `stays`: one network card | goes on, same connection, silent for 1.145 s | goes on, same connection, silent for 1.171 s |
| `wide`: nine network cards | goes on, same connection over its first card, silent for 1.174 s | goes on, same connection over each of the nine cards, silent for 1.127 to 1.134 s |
| `broken`: one byte of what is kept of it was written over right before the crash | does not go on. The other end got a reset 1.8 s after the machine's last word | does not go on. The other end got a reset 1.7 s after the machine's last word |
| Verdict | WRONG | as it should be |

So in two rounds the other end of a connection to a machine that was gone was told so, and did not wait for ever.

`named-left` stays WRONG: the test wanted an ordinary machine with nine cards not to come back, but the limit of 8 nets is only for a strict machine (`docs/KEPT.md`). The test was corrected after that round, and then the second one was played. The corrected rule finds nothing wrong in the raw output of the first round. That is no result, because the rule is younger than the round.

In `named-left` only the first card of `wide` had a connection. In `named-left-2` each of the nine has one, bound to its card, so that its frames go over that card alone in both directions.

`far.jsonl` is what the other ends heard, `steps.txt` is what the second Linux did with each machine, and `left.txt` ends with what the test said. `tests/rounds/test_left.py` judges the second round again.

## What this does not show

- Two crashes are no rate, and nine cards were asked in one of them only.
- Another kind of processor, and a real server.
- A strict machine with nine cards. More than 8 nets of a strict machine are not kept, and it is not protected then.
- A connection that was opened from outside through a public port. All of these were opened by the machines.
- Another end that only listens. Here each one spoke all the time, so nothing is known of one that waits without a word.
