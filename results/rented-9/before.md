# Plan of 100 crashes of a real server in a row, with no restart in between, written down before the first one

This page is a plan. It says nothing about how the crashes end. It is public before the first crash, together with `what.txt`, which has the SHA-256 of the build and of each program, and with the programs themselves in `programs/`.

**What is asked.** Does a real server that crashes 100 times, one crash after the other and never restarted in between, keep its machines each time?

- [`results/rented-4`](../rented-4/README.md) had 100 crashes of a real server under load. That was the release de53afe1b, and the server was restarted before each crash.
- [`results/rented-8`](../rented-8/README.md) had eight crashes in a row without a restart, with the build below. That was with little load.
- Here it is the build below, without a restart, under load, 100 times.

## The build

Commit 16489dd1d84fb7ed09f0051b56c1d65605829d38, the one that I want to hand in. SHA-256 of its `release.txt`: c7f6070554bd8cdb889ce01cb47e181d21005122afca3c7043fd218cc74d132b. It has been on this server since `results/rented-8` and is not installed anew. Right before the row the script compares the program `raise` on the server with its sum in `what.txt`. The sums of virtax's programs on it are written into `row/meta.json`.

## The server, and who asks

- **It is the server that crashed in rented-8:** AMD EPYC 4245P, 12 processors, Ubuntu 24.04, Linux 7.0.0-56-generic. Its updates are paused. Its firewall has the three lines for virtax's own device `vx-ing` that [`docs/LIMITS.md`](../../docs/LIMITS.md) names, as in rented-8.
- **The server that asks is another one than in rented-8.** That one was given back. The new one is at the same provider and stands in another city, so the questions go over the internet. In one minute of measuring, 1,200 of 1,200 small packets came back, each after 35 to 36 ms. <!-- not a result: a measurement before the plan --> A fault of the internet between the two servers can end the row too, see "When it ends".

## The machines

Both are made after the last usual start of the server, and both have to live through all 100 crashes.

1. **The asked machine.** It is the one of rented-8: 2 processors, 512 MiB. It is asked over one connection, the next time 50 ms after each answer, and it speaks every 100 ms by itself over another one. It writes each line to its disk before it sends it, and it looks at 80 MiB of its own memory every 5 seconds.
2. **The loaded machine.** It is the one with the load `disk` of rented-4 (`loads.py`, with one number changed: 25 MiB a second and not 100, because the row takes hours). It gets one number after the other over one connection, writes each to its disk past all caches, and confirms it only then. Beside that it writes 25 MiB a second to the same disk. At the end it reads all confirmed numbers again, past its own memory.

## Who picks the moments

drand is a public service that gives out a new signed random number every 3 seconds, with a number for each round. The chain is its `quicknet`, with the hash `52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971`.

- **The round for a crash is named only when the crash before it is over and its readings are done.** For crash 1 that is when both machines work. It is the next round that is due at least 10 seconds later. Its number is written down before it is due.
- From that round's signature come the wait, 0 to 29 seconds, and the processor that panics. `tests/chain/beacon.py` has the rule. Here it draws one of 12 processors and not one of 4, and after the first crash the number is taken from the 11 that are left: the drawn 11 then means processor 0, so that one comes twice as often.
- The program asks the service for the round before it is due too, and the service has to answer that it is not there yet. If it does not say so, that round is not used, and another one is named before anything is crashed. This rule looks at that one answer and not at the value, although the value is known by then. Each round that was not used is kept in `row/unused-draws.jsonl`, and the page says how many there were. After 20 of them for one crash the row ends.
- So neither I nor the program knows the moment of a crash before the one before it is over. `python3 results/rented-9/programs/draws.py results/rented-9/row --ask` asks the service for each round again and compares.
- The checks right before a crash come after the drawn moment, so each crash comes some seconds later than drawn. `rounds.jsonl` has that as `late_s`.
- When the row begins is my choice.

## What happens at each crash

- Right before it, the watchdog in the server's chipset is set to 900 seconds and has to count down, and a new mark has to be heard on the server's console. If one of them is not so, nothing is crashed. After the crash the watchdog is stopped.
- The server's Linux panics by `echo c > /proc/sysrq-trigger` on the processor that was drawn.
- After the readings below the next round is named. So a crash comes about every two minutes, and 100 of them take about four hours.

## What is read after each crash

As in rented-8, with one time changed:

1. **The security processor:** its line "tee enabled".
2. **`raise status`,** until it says yes, with the time.
3. **Memory:** the 80 MiB in the asked machine, and 8 GiB of the second Linux's memory in the server, filled and then looked at again and again for 60 seconds. After each tenth crash it is 300 seconds, as in rented-8. It cannot see the first 23 seconds or so after a panic.
4. **Each device on the bus,** its driver, and whether it may write into memory by itself.
5. **What the server got back:** its memory, processors, drives and network cards (`tests/rounds/next/whole.py`).
6. **The kernel's log of each comeback,** whole. Out of it `row/after-<n>-card.txt` has every line of the network card's driver `ice` with its time, for both ports (0000:01:00.0 and 0000:01:00.1). So it can be read when each port started, next to the other one.
7. **The console,** from the first crash to the last. It is recorded by the server that asks, so it is also there for a comeback that fails. It can have a gap of up to about a minute when a login on it ends, about every two hours. No crash is ordered while no mark is heard.

## When a crash is whole

All of this has to be so:

- **Both machines** go on: one start of each and of its program, and the same three connections as before crash 1.
- **No line** of the asked machine is missing or comes twice, and each is on its disk. No confirmed number of the loaded machine is missing or wrong. That is looked at after each crash in what came over the line, and on both disks at the end.
- **No wrong page** in the asked machine and none in the 8 GiB.
- **`raise status` says yes** within 240 seconds after the panic, without help.
- **The server is whole:** `whole.py` names nothing that is wrong. It allows at most 768 MiB away, asks for at least 95 % of the memory and for 11 processors, and each drive and network card has to be there. From the second crash on the graphics unit has to be off and the USB controller alive, as in rented-8.

Two programs count beside the loop: `tests/hundred/count.py`, which reads only the raw files, and the third count of the branch `wip/hundred-third-count`, which was written without sight of the other two. Both look only at the asked machine. Only `real.py` and `loads.py` judge the loaded one. When the counts do not agree, or one says NOT COUNTED or NOT KNOWN, the row did not hold.

## When it begins, and how often

- The row begins when its script is started. Before that a line with the time is public in `starts.txt`, beside this page.
- **It is started once.** Only if it breaks off before crash 1 is ordered, it may be started a second time, with a public line that has the reason. The page tells both starts then.

## When it ends

- **Only 100 of 100 is called held.** In every other case the title of the page says after how many crashes the row ended. That is so too when no crash could be ordered, or when the time ran out.
- **At the first crash that is not whole.** Nothing more is ordered. That crash is not made again, none is added, and there is no second row. The page says at its top after which crash it ended and what was not whole.
- **That is so for every reason,** also when the fault lies in my program, in the server that asks, in the line between the two, or in the hardware. The page names the reason if I find it, and says so if I do not.
- **If no crash can be ordered** because the console is not heard for 15 minutes or the watchdog does not count, the row ends before that crash. Then the page says how many were held until there, and why it stopped.
- **These times end it as well:** the asked connection has no next line within 180 seconds, or the other one within 60 seconds more. The loaded machine does not confirm 20 more numbers, or writes nothing more, within 60 seconds. The asked machine does not look at its memory within 60 seconds. `raise status` says no again right before the next crash. A crash that both callers did not feel for 0.6 seconds. The beacon does not answer for 10 minutes.
- **A long silence alone ends nothing until 180 seconds.** The longest one stands at the top of the page.
- **An order that fails because its login over the internet failed** is given again, at most twice more, and each time is written down. That is not so for the order that crashes the server.
- **The fault of the network card** that is described under "What is known before" is a loss like any other. If the second Linux dies in the driver `ice`, the page says so at its top, gives the console's text of it, and says after how many good comebacks it came.
- **If the server does not come back by itself,** the row is over and lost. Then I look at its console, keep what it says, and start the server in the usual way for the control. The page tells what I did.
- After crash 100 it is over.
- The last order is given before 30 December 2026, 20:00 UTC. If the row has not begun by 30 December 2026, 12:00 UTC, nothing is crashed by this plan, and the page says so.
- The page comes whatever the result is.

## The control that has to fail

After the row, whatever came of it, the same test is played with virtax alone, as in [`results/rented-controls-2`](../rented-controls-2/README.md). My build is taken off with its own `remove.sh`, the server is restarted, and virtax v0.1.19 is installed as its makers publish it. Then the server crashes three times. Each time both machines are made anew, and the drawn moment comes from the beacon as above. One setting is made by hand, as in those controls: `kernel.panic = 10`, so that the server starts again by itself.

A part of the control that broke off before its crash was ordered is begun again, and the page tells it. In 3 of 3 both machines have to lose their connections. If one goes on, this test cannot tell one from the other, and the page says so at its top. If time runs out after the row, the page says that the control was not played.

## What I expect

- **I do not know whether it holds 100 times.** Of the eleven comebacks of this server with this build that I know, one failed (next part). If each crash had that chance, 100 in a row would be very unlikely. I think that it came from what the network card was doing in that test, and I have not shown that.
- **Silent** for at most 4.5 seconds at each crash. In rented-8 it was at most 3.4.
- **Ready again** within 13 seconds. In rented-8 it was 7.0 to 8.6.
- **Memory that stays away:** at most 612 MiB, and no more after crash 100 than after crash 2.
- **11 of 12 processors** after each crash.
- **What could end it,** written down before: the network card's driver, as below. Something that grows a little with each crash. A fault that comes once in some dozens of crashes. The line over the internet.

A number beyond these is told at the top of the page. It ends nothing by itself.

## What is known before

- **One comeback of this server with this build has failed,** on 28 December 2026, in the test of a cluster: the second Linux died about one second after its start, in the driver of the network card (`ice_flow_rem_entry`). The cause is not known. After that ten crashes came, eight in a row and two of the control, and each comeback that was wanted worked ([rented-8](../rented-8/README.md)).
- **A row of 24 hours on virtual servers was lost with the same build,** on 28 December 2026 ([its page](https://github.com/StephenSook/as-you-were/blob/2dedbbb215b1a325a76c6669b9816d9d2306f3c6/results/again/beacon/day/README.md)). 1,082 crashes were held in 12 hours and 41 minutes. At crash 1,083 the machine no longer did its work: it did not look at its memory within 60 seconds. It still had both connections, and no line was missing. For about 70 minutes before that it had used much more of the processors than in the 11 hours before. The cause is not proven. There is a lead: after each comeback one more connection stays open in the machine's init, also with virtax alone ([#2889](https://github.com/boxd-sh/virtax/issues/2889)). In that row init had no room for more after about 1,000 comebacks. This row has 100. So by the lead it should not happen here, and if it does, the lead was wrong or not all of it.
- **100 crashes in a row are not independent of each other.** So no percentage will be given from them, not even from 100 of 100.
- It is one server, one kind of processor, one kernel, two small machines, and a panic that is ordered. No hang, no lost power, no broken drive.

## How the orders reach the server

- **The panics** are ordered by the server that asks, over a login with a key of its own. That key was made there for this and never leaves it. The server that crashes takes it from that one address only, and only for the orders of these programs. A small program there, `gate.py`, refuses every other order. The key is taken away when this plan and the next one, `results/rented-10`, are over.
- **The console** is the text console that the provider gives. A key on my own computer signs one login at a time for the server that asks, each about two hours long. That key is on neither server. The only thing written to the console is a mark, by the server's own kernel, to see that the console is heard.
- **While the row runs I do not log in to the crashing server by hand.** The only logins there are those of `real.py`, through `gate.py`.
- **Two programs on my own computer run beside the row.** One asks the server that asks, every 30 seconds, whether the console is still recorded. When that login has ended, or is open and sends nothing, it signs a new one. When the login is older than 100 minutes, it signs the next one while `real.py` looks at the server's memory, because then nothing is crashed. The other one reads the last lines that `real.py` wrote. Neither logs in to the crashing server.
- If anything else has to be done, the page says what, when and why.

## The next plan

`results/rented-10` will be another plan for the same server: 25 crashes of other kinds, each after a usual start. It is no repeat of this row and does not replace it.

## The programs

`programs/` has the programs that crash, ask and judge, and `gate.py`. `what.txt` has their SHA-256, that of the tests that they stand on, and that of the list of orders `gate.json`. The scripts that start all this and sign the logins are not published, because they name the servers.

- `real.py`, `real.sh`, `servermem.py` and `loads.py` are those of rented-8 and rented-4 with these changes: up to 100 crashes, a round of the beacon for each crash, 60 seconds for the look at 8 GiB and 300 after each tenth, the loaded machine beside the asked one with 25 MiB a second, the strict end when a crash is not whole, the lines of both ports of the card, a failed login that is tried again, a recording that has only the packets between the two servers, and the part with virtax alone. One thing is repaired: a port that turns out to be open to others is closed at once.
- `draws.py` checks the draws. `test_real.py` has the tests in which each call to a server is replaced, 72 of 72 right. `practice.py` is for the practice below.
- The tests that they stand on are those of the build's own commit.

## What was tried before this plan, in no number

- **On the real server, without a crash,** on 28 December 2026: the whole trial, and the one in which the machine changes a byte of its own memory. The trial went through four times. The changed byte was made four times, and both counters saw it each time. Between them the programs were changed. The last one of both is with the programs as they are here.
- **One trial did not go through.** A stranger on the internet knocked at the port of the server that asks. The recording took that packet too, and the second counter called it a second connection. In a row of four hours that would come again. So the recording now has only the packets between the two servers. In the last trial I knocked at that port myself.
- Three more starts did not begin, because the machine of the trial before was still there.
- **On virtual servers, with crashes:** a row of 5 crashes was held four times, the last time with the programs as they are here. One crash with virtax alone lost both machines, as it has to. The first practice was on a smaller virtual server, and it broke off: that server had too little memory for both machines, the look at its memory and the next second Linux.
