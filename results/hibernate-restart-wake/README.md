# Out of the second Linux without losing the machine: hibernate, restart, wake

After a crash the server runs on in its second Linux. It has less memory there, and on some servers one processor less, until it is restarted. A restart ends its machines, unless they can go to another server first. For a server that stands alone there is another way, with virtax's own commands:

```
vx machine hibernate <machine> --wait
systemctl reboot
vx machine wake <machine> --wait
```

**In 4 of 4 counted rounds the machine kept its memory through that, and the server held the next crash.** Two rounds were with 16489dd1d84f and two with 969a6ec05115 (public as fb0fea232ff3, the same tree), both lab commits and not public under these ids. <!-- not a result: uncounted rounds, their files are here -->

These are virtual servers, with one small machine each (512 MiB). It was not tried on a real server.

## One round

1. The server's Linux crashes, and the machine goes on in the second Linux.
2. The machine is hibernated, the server restarts as usual, and the machine is woken.
3. New callers connect. The machine has to be the same start of the same machine and program, its count has to go on, and none of its memory may be wrong.
4. The server's Linux crashes once more. The new connections have to go on.
5. The machine's own file is compared with what every caller got.

| Commit | Seed | Hibernate | Restart, until the server is protected again | Wake | Second crash: the callers heard nothing for | The old connection that asks |
|---|---|---|---|---|---|---|
| 969a6ec05115 | 1 | 1.4 s | 11.0 s | 0.9 s | 1,547 and 1,611 ms | went on 8.6 s after the wake |
| 969a6ec05115 | 2 | 1.5 s | 10.5 s | 0.8 s | 1,625 and 1,724 ms | was reset |
| 16489dd1d84f | 1 | 1.5 s | 11.8 s | 0.9 s | 1,721 and 1,421 ms | went on 12.0 s after the wake |
| 16489dd1d84f | 2 | 1.4 s | 10.7 s | 0.7 s | 1,593 and 1,597 ms | went on 8.6 s after the wake |

<!-- not a result: read in said.txt of each round -->

- After the restart the server had all of its 4,092 MiB again. In the second Linux it had 3,715.
- In each round the machine's file has one start, and no line is missing or came twice.
- **A real server restarts far slower.** The machine is away for as long as that takes.

## What becomes of the connections

- **New connections worked in all four rounds.**
- **Old ones are not kept for certain.** One that asked again and again went on in three rounds and was reset in one. One that only listened stayed silent in all four, for as long as I looked: about 188 s. Why, I did not look into. So callers may have to connect again.

## The round before these four

The first round of all (969a6ec05115, seed 1) says NOT HELD. The machine had kept its memory there too. My program then stopped, because it had not reckoned with the machine counting everybody who asks in one row: the old connection had begun to ask again. The second crash was not played. I changed the program, wrote that into the [plan](plan.md), and played seed 1 again. The plan was written before the first round and was not public. Its files are in `before-969a6ec05-seed-1`.

## The files

`plan.md` is the plan with what was added to it. `sleep.py` played the rounds, with the callers and the count of `tests/hundred` and `tests/chain`. Each folder has what the round said (`said.txt`), the machine's own file (`numbers.txt.gz`) and every line of the callers, before and after the wake (`old-` and `new-`). Addresses of servers are taken out.
