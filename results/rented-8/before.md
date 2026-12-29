# Plan of ten crashes of a second rented server, eight of them in a row, written down before the first one

This page is a plan. It says nothing about how the crashes end. It is public before the first crash, together with `what.txt`, which has the SHA-256 of the build and of each program. `order.txt` has each crash's wait and processor. It comes from a public random number that is not there yet when this page goes public. It is public before the first crash too.

**What is asked.** After a crash, is a real server ready for the next one by itself, eight times in a row, without a restart, and does the machine on it go on each time? [`results/rented-7`](../rented-7/README.md) asked this for six crashes. Three things are different here:

- **The build** is the one that I want to hand in. rented-7 had the one before it.
- **The server** is another one, of the same kind. In rented-7 it was the one that asked the machine, and the server that crashed there is the one that asks now.
- **I cannot pick the moments.** In rented-7 the seed of the order was a number of mine, public before the first crash. Here a public service gives it after this plan is public.

## The build

Commit 16489dd1d84fb7ed09f0051b56c1d65605829d38, unpacked from its release files. SHA-256 of `release.txt`: c7f6070554bd8cdb889ce01cb47e181d21005122afca3c7043fd218cc74d132b.

New in it since rented-7, for a crash: after a comeback `raise` writes the list of the network at once, which the next second Linux needs to bring the connections back. Before, that list came some seconds later. The waits below are so long that this series does not test it.

## The two parts

Each part begins with a usual start of the server, and has one machine and two connections from another server.

1. **The row:** eight crashes, no restart between them.
2. **The control that has to fail:** two crashes, with the word `off` in `/etc/raise/grow`. That switches off what is tested here. The first crash has to be held as always. Then `raise status` has to stay at no for 300 seconds. With the second crash the machine and both connections have to be lost. If they are not, this test cannot tell one from the other, and the result says so.

That is ten, and more are not allowed. A crash that was ordered counts, whatever came of it. None is made again and none is added. There is a trial of all the programs before, without a crash.

## Who picks the moments

drand is a public service that gives out a new signed random number every 3 seconds. Each one is called a round and has a number.

- The chain is drand's `quicknet`. Its hash is `52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971`, and its public key begins with `83cf0f2896adee7e` and ends with `a6e9c76a4bc09e76eae8991ef5ece45a`.
- The round is **35220492**, due at **28 December 2026, 13:34:00 UTC**. That is after this page is public and before the first crash.
- `order.py` in this folder says how the seeds come from that round's signature, and how the waits and processors come from the seeds. The second part is the rule of rented-7: with the two seeds of that series it prints the same lines as its `order.txt`.
- Anybody can ask the service for that round and make the list again: `python3 results/rented-8/order.py`.

If the service has no answer for that round one hour after it was due, nothing is crashed until a new text is public.

## What happens at each crash

- Right before it, `tests/metal/watchdog.py` loads the driver of the watchdog in the server's chipset, sets it to 900 seconds and has to see it count down. If it does not, nothing is crashed. So a server that hangs starts again by itself. After the crash the watchdog is stopped, and between the crashes none runs.
- The server's Linux panics by `echo c > /proc/sysrq-trigger` on the processor that was drawn.
- The machine is asked every 50 ms over one connection, and it speaks every 100 ms by itself over the other one. It writes each line to its disk before it sends it. It looks at 80 MiB of its own memory every 5 seconds.
- From one crash to the next 430 to 470 seconds pass, or more when the readings take longer.

## What is read after each crash

The same as in rented-7:

1. **The security processor:** what the kernel's log says of its driver `ccp`. The words that count are "tee enabled".
2. **`raise status`,** once a second from the comeback on, with the time of each change.
3. **Memory, in two places:** the 80 MiB in the machine, and 8 GiB of the second Linux's memory in the server, filled and then looked at again and again for 300 seconds. The second look is not done after a crash of the control.
4. **Each device on the bus:** its driver, and whether it may write into memory by itself.
5. **What stays away of the server's memory,** and why.

Both looks at memory have to fail once without a crash before the first one: one byte is changed on purpose in each place, and each look has to find it.

## What counts as held

A crash is held when all of this is so:

- one start of the machine and one start of its program;
- the same two connections as before the first crash of the part;
- no line missing, none twice, and each line on the machine's disk;
- no wrong page in the machine and none in the 8 GiB;
- a device that one Linux of the part kept off the bus has no driver and no bus in any later one;
- in the row, from the second crash on: the `driver_override` of the graphics unit says `off-until-the-restart`, its driver `amdgpu` wrote no line about it into the kernel's log, and the USB controller 0000:07:00.4 is alive (the log has no "HC died" of it). The graphics unit is 0000:07:00.0, as on the server of rented-7;
- `raise status` says yes within 240 seconds after the panic, without help.

Three programs count. One is the loop that orders the crashes. The second, `tests/hundred/count.py`, reads only the files that were written. The third was written without sight of the other two and is public on the branch `wip/hundred-third-count`. When they do not agree, the part is not held.

`tests/rounds/next/whole.py` says beside that what the server itself got back. That is told for each crash and ends nothing.

## What I expect

- **The row:** 8 of 8 held. I am less sure of that than I would like, because one comeback of this server has failed already (see "What is known before"). If that happens here, the crash is lost, the row ends, and the page says so at its top. **The control:** lost with its second crash.
- **Silent** for at most 4.3 seconds at each crash. In rented-7 it was 1.9 to 3.4 seconds.
- **Ready again** within 13 seconds. In rented-7 it was 7.5 to 8.6 seconds.
- **Memory that stays away:** at most 612 MiB, and no more after the third crash than after the second. rented-7 had 548 MiB after its first crash and 612 MiB after each later one, and it says why another start of the server can give 128 MiB less.
- **11 of 12 processors** from the first crash on another processor than the one that the server started with.

A number beyond these is told at the top of the page. It ends nothing.

## When it ends

- At the first part that does not come as written here. Then nothing more is ordered, and the parts that were not played are named as not played.
- The last order is given before 29 December 2026, 19:00 UTC, because the server is given back at a fixed hour. A part that has no time any more is named as not played.
- If the row has not begun by 29 December 2026, 16:30 UTC, nothing is crashed by this plan, and the page says so.
- The page comes whatever the result is, and it names each crash that was ordered.

## What is known before

- **What this cannot show.** Eight crashes in a row are not independent of each other, so no percentage is given. It is one server, one kind of processor (AMD EPYC 4245P), one kernel, one small machine, and crashes that were ordered. No hang, no lost power, no broken drive.
- **The look at 8 GiB cannot see the first 10 seconds or so after each panic,** and the rest of the memory is not looked at.
- **The server was used before this.** It was installed anew on 28 December 2026. Then it took part in a test of a cluster in which two servers crash (`results/rented-cluster`, plan on the branch `suite/rented-cluster-plan`). It crashed there on purpose three times: once before anything of mine was on it, and twice with this build. For this plan the cluster's programs are taken off, the build is installed on it alone, and it gets a usual start before each part.
- **One of those two comebacks failed.** The second Linux died about one second after its start, in the driver of the server's network card (Intel E800, `ice_flow_rem_entry`), while it set up the card's second port. Then the server started anew, and its machines were lost. After the other crash the second Linux came up. I do not know the cause. In that test the second port carried the traffic between the servers of the cluster. Here it is up, and nothing of this plan uses it.
- **Its automatic updates are paused,** and its kernel stays at 7.0.0-56-generic, so that no update restarts a program in the middle of a part.

## The programs

They are those of rented-7, and [its plan](../rented-7/before.md#the-programs) says what they do. `what.txt` has the SHA-256 of each.

- **`real.sh` and `servermem.py`** are the same files, byte for byte.
- **`real.py`** has two numbers changed: a part may have 8 crashes and not only 6, and no crash is ordered after 29 December 2026, 19:00 UTC, and not 21:00. Nothing else is changed. The tests of that program, in which each call to a server is replaced, pass as before: 17 of 17.
- **The tests that they stand on** are the files of the commit daaf1fff1e64, the same as in rented-7, and not those of the build above. In that build `tests/chain/chain.py` is newer, because it can ask the beacon by itself, and `real.py` does not fit to it. The judging programs are the same files in both commits.
- **`order.py`** is new. It asks for one number and prints a list, and it does not run on either server.

`real.py`, `real.sh`, `servermem.py` and the older `tests/chain/chain.py` are not public when this plan is published.
