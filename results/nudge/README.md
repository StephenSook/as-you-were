# Telling callers to send again: tried, not shown, taken out

While a server is away, a caller's Linux sends lost words again after pauses that double each time. So a caller can wait on although the machine is back. I built a program, `raise-net nudge`, that tells such callers right after the comeback that they can send again at once. For a connection it sends up to three ICMP messages "host unreachable" (RFC 6069), and behind each of them the machine's last ACK once more: at most seven small packets.

**Two turns of crashes did not show that callers wait less with it, so I took it out.** They showed no harm either: in all 23 crashes every connection went on, without a reset or an error.

It worked only when the owner of a server had switched it on. It is not in the source any more, and the release de53afe1b does not have it at all.

## What was played

- The build was the release de53afe1b with one program exchanged: `raise-net` with [`program.patch`](program.patch) in it, which is my commit 5872af01f. Each round names the SHA-256 of that program in its `facts.txt`.
- There were two virtual servers on one test computer. One had a machine, and its Linux was made to panic. The other one was the caller, with ten connections to that machine. On five of them both ends speak, ten times a second, and on five only the caller asks. One more stayed silent, and one more went through nginx.
- Rounds without the program and with it were mixed. The rule for the answer was written down before the first round that counts: [`PLAN.txt`](PLAN.txt) and [`PLAN-2.txt`](PLAN-2.txt). In these plans a "half" is a turn on the test computer. The "coordinator" hands these turns out and decides what stays in: it is the AI agent that coordinated the other agents under my direction ([how I built it](../../README.md#how-i-built-it)).

## The two answers

| Turn | Rounds that count | "Shown" would have needed | Answer |
| --- | --- | --- | --- |
| first | 3 without it, 3 with it | with it each open connection sends again within 0.1 s, and without it the middle one waits for more than 0.3 s | **not shown**: in 5 of these 6 rounds there was no connection that a message could help |
| second | 3 without it, 3 with it | each round with it is at least 0.2 s below each round without it | **not shown**: 0.102 to 1.000 s without it, 0.055 to 0.106 s with it |

The second turn looked only at connections that were stuck: by the clock of the caller's TCP no repeat was due while the network came back. That was decided from what was there before the program could begin. The number of a round is the middle wait of its stuck connections, from when the machine answered again.

| Round | Program | The machine was away | Stuck, of five | Their middle wait |
| --- | --- | ---: | ---: | ---: |
| `v1` | off | 1.663 s | 3 | 0.105 s |
| `v2` | on | 1.571 s | 2 | 0.100 s |
| `v3` | off | 1.565 s | 3 | 1.000 s |
| `v4` | on | 1.647 s | 3 | 0.106 s |
| `v5` | off | 1.596 s | 3 | 0.102 s |
| `v6` | on | 1.538 s | 2 | 0.055 s |

In `v1`, `v5` and `v6` the machine had already received what the caller had said, and only its answer was lost. The machine speaks ten times a second, and its next word ended the wait, with the program and without it. The caller cannot know which of the two was lost. My rule looks only at the caller, so it took these connections for stuck too.

This does not say that the program does nothing. It says that I could not show that it helps, and the second plan said before its first round that there would be no third turn.

## What else these rounds say

- **The machine is not seen to be away longer with it.** This was asked of all twelve rounds of the first turn, `n1` to `n12`. From when the second Linux told virtax's worker of the machine until the machine went on it took 712 to 1,112 ms without the program, and 703 to 777 ms with it. No program of mine for the network runs before that.
- **One control did not fail as it should.** In `red` the program left out the ACK behind each message. I expected nginx to give its connection up, or an error that stays. Neither came. So the good rounds do not show that this ACK is needed.
- **What it could cost.** A caller's program that wants to hear of every error of its connection (`IP_RECVERR`) can hear "no route to host" from such a message, and end a connection that would have gone on. That is too much for a gain that is not shown.
- **Not tried in a crash:** a caller with another system than Linux, and a real server.

## Files

| File | What is in it |
| --- | --- |
| `first-turn.tar.xz` | `n1` to `n6`, which count. `n7` to `n12`, played only to see whether the machine is away longer. `red`, the control. `try-off`, `try-tell` and `try3`, trials before them. The first two had no question on its way through nginx yet, and `judge.py` calls that wrong |
| `second-turn.tar.xz` | `trial4`, a trial, and `v1` to `v6`, which count |
| `first-turn.txt`, `second-turn.txt` | What the two programs below say of these rounds |
| `outside.py`, `inside.py` | What ran on the caller and in the machine. In the first turn all connections had Linux's own shortest wait, 200 ms |
| `judge.py`, `answer.py` | The judge of a round, and the rule of the second plan |

In each round `told.json` has what the caller heard, `packets.jsonl` every packet that it saw, `steps.txt` the times of the second Linux, and `verdict.txt` what the judge said. To ask again, in this folder:

```
mkdir /tmp/turns && for turn in first second; do tar -xJf $turn-turn.tar.xz -C /tmp/turns; done
python3 judge.py table /tmp/turns/n{1..6}
python3 answer.py say /tmp/turns/v{1..6}
```
