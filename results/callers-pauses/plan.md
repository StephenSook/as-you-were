# S143: one setting of the caller, against the doubling pauses of its TCP. Plan, written before the first crash (time below)

A caller whose question was lost in a crash sends it again after pauses that double. On a real server the repeats came about 2.0 and 3.9 s after the last answer. So a machine that is
back after 2.1 s is heard only after 3.9 s. Linux 6.15 and later have `net.ipv4.tcp_rto_max_ms`: no pause gets longer than that. Its smallest value is 1000 (500 and 999 were refused by
Linux 7.0 before this plan). It is set at the caller. Nothing changes on the server.
What the arithmetic says: the pauses double from about 0.24 s on, so with 1000 the repeats come at about 2.0, 3.0 and 4.0 s. A wait of 3.9 s becomes 3.0 s, not 2.2 s. And the wait
after the machine's return is 1 s at most, in place of up to the whole time that it was away.

Virtual servers, build 969a6ec05, two rows of ten crashes with no restart in between, 25 to 35 s apart, the same seed (143) in both, played and judged by tests/chain/chain.py. The
callers run in the test network's own namespace, on Linux 7.0.
1. Row `usual`: the namespace has the usual 120000. Row `capped`: 1000, set before the callers connect. The judged connection that asks follows that setting and nothing else.
2. In both rows 16 more connections ask a second machine beside it. They have the setting as an option of their own socket, so all of them meet the same crash. Four kinds:
   `usual` (120000), `capped` (1000), `thin` (TCP_THIN_LINEAR_TIMEOUTS: the first six repeats come at even pauses; Linux has it since 2010, also as `net.ipv4.tcp_thin_linear_timeouts`),
   and `both`. On this fast test network all repeats would come at the same moments, 3.0 and 6.2 s for `usual`, and a virtual server is back after 3.1 to 3.6 s. So a result would hang
   on that one meeting. Therefore each kind has four connections whose shortest pause is 200, 170, 140 and 120 ms (TCP_RTO_MIN_US; Linux takes no more than 200): the next repeat of `usual` after 3 s then comes at
about 6.2, 5.3, 4.3 and 3.7 s. The packets are written down.
Counted: for each crash the longest silence of each connection, and how much longer it is than the shortest one of all in that crash (which stands for the machine's return).
Expected: `capped` is never more than about 1 s behind the return, `usual` can be up to 3 s behind it. On row 1 against row 2 nothing much, for the reason above.
It becomes a tip for callers when `capped` (or `thin`, or `both`) is shorter than `usual` in the middle and at the worst of the 2 x 10 crashes, and no connection of its kind is lost. If not,
that is told and no tip is written. A longer wait of any kind is told too.
Written 2026-12-29 05:44:16 UTC
Changed before the first crash, 2026-12-29 05:44:46 UTC: the shortest pauses were 200 to 250 ms, and Linux refuses more than 200.

After the short look (one crash, seed 1) and before any counted crash: all 17 connections that ask heard again after 3.2 to 3.5 s, the usual ones too, whatever their pauses. The cable of a virtual
server keeps up to a thousand packets while its Linux is dead and hands them over when it is back, so no repeat is lost there. The card of a real server loses them. (The row `usual` had begun and was
stopped before its first crash.) So the loss is planted: from about half a second before the panic until 3.8 to 5.8 s later, drawn by the seed for each crash and the same in both rows, everything that goes to
the server is thrown away behind the bridge, where the caller's Linux does not hear of it. What comes from the server is not touched. Counted is now, for each connection, how long after the cable was back
its next answer came. Both rows and the four kinds stay as they are, and so do the words for the result. By the arithmetic `usual` waits for up to 3 s after that and `capped` for 1 s at most.
This says what the setting does when packets are lost for that long. It does not say how long a real server's card is away.
Added 2026-12-29 05:48:47 UTC
