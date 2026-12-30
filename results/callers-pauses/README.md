# Two settings of the caller, so that it does not wait after the machine is back

After a crash the machine is silent for about two seconds on a real server. A caller whose question was lost on the way asks again by itself, but its Linux doubles the pause each time. On the real server it asked again about 2.0 and 3.9 s after the last answer, so a machine that was back after 2.1 s was heard only after 3.9 s ([the numbers](../../docs/NUMBERS.md#the-same-steps-with-newer-builds)). <!-- not a result: read on that page -->

Linux 6.15 and later can keep these pauses short. **On the computer of the caller, not on the server:**

```
sysctl -w net.ipv4.tcp_rto_max_ms=1000
sysctl -w net.ipv4.tcp_retries2=255
```

**With the first one the caller heard the machine at most 1.0 s after the network was back, and with the usual setting up to 4.7 s after it.** The second one is needed beside it, or the caller gives up too early. See below. <!-- not a result: uncounted rows, their files are here -->

29 December 2026, virtual servers, 969a6ec05115 (a lab commit, public as fb0fea232ff3, the same tree: [both ids](../../docs/COMMITS.md)), callers on Linux 7.0. Not tried on a real server.

## What came

Two rows of ten crashes with no restart in between, with the same seed. All 20 crashes were held by the usual judge.

| Who asks | Setting | Waits | The middle one | The longest | Longer than 1 s |
|---|---|---:|---:|---:|---:|
| The judged caller, first row | usual | 10 | 1.9 s | 2.8 s | 10 |
| The judged caller, second row | 1000 | 10 | 0.5 s | 1.0 s | 0 |
| Four more callers, both rows | usual | 80 | 1.7 s | 4.7 s | 56 |
| Four more callers, both rows | 1000 | 80 | 0.5 s | 1.0 s | 0 |

<!-- not a result: printed by waits.py -->

- A wait here is the time from when the network was back until the caller's next answer.
- The judged caller waited less in the second row in 10 of 10 crashes. The four others set it for their own connection (`TCP_RTO_MAX_MS`), so usual and 1000 met the same crash.
- An older setting, `tcp_thin_linear_timeouts`, changed nothing: 1.7 s in the middle and 4.7 s at the longest.
- `python3 waits.py usual capped` counts all this out of the files.

**The loss was planted.** A virtual server's cable keeps what is sent to it while its Linux is dead, and hands it over later. So in a first look all callers were back after 3.2 to 3.5 s with every setting (`look-without-loss`; `look` is a crash with the loss, before the rows). The card of a real server loses these packets. So everything to the server was thrown away from about half a second before the panic until 3.8 to 5.8 s later, at the same moments in both rows. This shows what the setting does with lost packets. It does not show how long a real server's card is away.

**What to expect on a real server, by arithmetic and not by a test:** 1000 is the smallest value that Linux takes. The repeats at 2.0 and 3.9 s become 2.0, 3.0 and 4.0 s. So the 3.9 s become about 3.0 s.

## Why the second setting

Linux gives up a connection after a number of repeats, and with shorter pauses that number is reached much sooner. [Its own page](https://github.com/torvalds/linux/blob/v7.0/Documentation/networking/ip-sysctl.rst) says of `tcp_retries2`: "If tcp_rto_max_ms is decreased, it is recommended to also change tcp_retries2." `giveup.py` measured it in an empty network: an open connection asks, and nothing arrives any more.

| `tcp_rto_max_ms` | `tcp_retries2` | The caller gives up after |
|---:|---:|---:|
| 1000 | 15, as usual | **15 s** |
| 1000 | 100 | 100 s |
| 1000 | 255, the most | 256 s |
| 120000, as usual | 15, as usual | 951 s |

<!-- not a result: giveup.txt -->

The 951 s are what I measured. Linux's page calls 924.6 s "a lower bound for the effective timeout" with the usual 15.

Alone, the first setting would end a connection that is silent for more than 15 s. That is nearer than it looks: in [another test](../panic-in-capture/README.md) callers heard nothing for 12.1 s.

## What it costs

- The first one counts for every TCP connection that this computer opens after it. On a connection whose sent data stays unanswered it then repeats once a second. Both together give up such a connection after 256 s, where the usual settings took 951 s.
- A program can set the first one for its own connections alone: `setsockopt(IPPROTO_TCP, TCP_RTO_MAX_MS)`.
- It does nothing for a connection on which only the machine sends. There the machine's own Linux repeats.

## The files

`plan.md` was written before the first crash and was not public. It says what changed before the counted rows, and when. `rto.py` played the rows with the judge of `tests/chain`. `usual` and `capped` have what each row said, every line of the judged callers, and the waits of the 16 others in each crash (`others.jsonl`). The packets were written down too, and are not here, because they are large.
