# Plan of 25 crashes of a real server that die in five other ways, written down before the first one

This page is a plan. It says nothing about how the crashes end. It is public before the first crash, together with `what.txt`, which has the SHA-256 of the build and of each program, and with the programs themselves in `programs/`.

**What is asked.** Every crash that I ordered on a real server so far was ordered in the same way: `echo c > /proc/sysrq-trigger`. Servers die in other ways. Do the machines go on then too?

## The build, the server and who asks

As in [`results/rented-9`](../rented-9/before.md): commit 16489dd1d84fb7ed09f0051b56c1d65605829d38, SHA-256 of its `release.txt` c7f6070554bd8cdb889ce01cb47e181d21005122afca3c7043fd218cc74d132b, the same real server and the same server that asks. For the control of rented-9 the build was taken off this server, and after that three other builds were tried on it, to find the cause of the loss in rented-9 and to repair it. Those trials get a page of their own. Then the build of this plan is installed anew from these files, with its own installer. In rented-8 my script for that broke off at its last step, and two steps were made by hand. If that happens again, the page says which. After it the trial of rented-9 is made once more, without a crash. No round begins before it has gone through, and the page tells each try.

## Which ways this kernel offers, and which not

Ubuntu's kernel 7.0.0-56-generic has the kernel's own two test drivers for this switched off: `CONFIG_LKDTM is not set` and `CONFIG_TEST_LOCKUP is not set`. <!-- not a result: read in /boot/config-7.0.0-56-generic --> Its magic key makes only the one crash that all rounds so far had. So the five ways come from a small kernel module of mine, `die.c`, in `programs/`. It is loaded right before the crash and only for it, and it is no part of the build. A crash that this module makes is a planned one and no fault that came by itself.

## The five ways

Each is a series of its own with five rounds.

| Series | How the server dies | What its console has to show, or it was not this way |
|---|---|---|
| `oops` | A program calls the kernel, and the kernel writes to an address that is not there | "BUG: kernel NULL pointer dereference", "Oops", the program's name, and no `<IRQ>` |
| `irq` | The kernel finds a mistake of its own (`BUG`) in the hard interrupt of a timer | "kernel BUG at", "Oops: invalid opcode", `<IRQ>`, and the module's line that this was a hard interrupt |
| `vcpu` | An interrupt takes a processor out of a machine, and in that interrupt the kernel panics, before the machine's thread goes on | The module's line that an interrupt took this processor out of a machine, with the name and number of the machine's thread, `<IRQ>`, then the panic |
| `lockup` | One processor stands still with its interrupts off, until Linux' own watchdog ends the server | "Watchdog detected hard LOCKUP", the program's name, "Kernel panic - not syncing: Hard LOCKUP" |
| `write` | The kernel panics right before it gives a write to a drive, while it counts at least 16 more writes to the same part of that drive as under way | The module's line with the size of the write, the drive and the number of the others, then the panic |

- **`oops` and `irq` never say "Kernel panic".** With a second Linux in place the kernel goes into it at the end of the Oops, before that line. So these two leave the usual path of all my rounds so far, and the moment of the crash is the first line of their own text. `as_way.py` puts that line into the two programs that look for the panic.
- **`write`** looks at each request at the last step before a drive gets it (`blk_mq_start_request`). How many of the 16 others the drive already had is not known. In 45 seconds under this load Linux often counted that many on this server, and at times more than 80. <!-- not a result: measured before the plan with inflight.py -->
- **`lockup` is a real hang.** Nothing tells Linux of it. Its watchdog looks at each processor with an interrupt that cannot be switched off, and `kernel.hardlockup_panic = 1` makes a panic of what it finds. My installer sets that. On virtual servers it took about half a minute ([`results/ways-to-die`](../ways-to-die/README.md)).
- **If a round dies in another way than its series says,** it is told in the table as "another way", and it is not made again. The counters know only the first line of the series' own death. If the console shows another first line, they cannot count the round, and then it is not held. In `vcpu`, `lockup` and `write` they know every "Kernel panic". If such a round is held, it is not counted in "so many of 5": the table then says, for example, "4 of 4, and one died in another way and was held".
- **What is not here:** a reset, lost power, a fault of the memory that the hardware reports, a hang of all processors, and a hang in the firmware. After a reset or without power the machines start again from their disks, as with virtax alone.

## A round

1. **One usual start of the server.** So no round stands on the one before it.
2. **Both machines of rented-9 are made:** the asked one with its two connections, and the loaded one that writes to its disk and confirms.
3. **The moment.** One round of the public beacon drand is named after `raise status` has said yes and the readings before the crash are done. From it come the wait, 0 to 29 seconds, and a number. For `oops`, `irq` and `lockup` that number is the processor that crashes. For `vcpu` it picks one of the four threads that run a machine's processor. For `write` the server dies on the processor that gives the write to the drive.
4. **The crash,** with the watchdog of the chipset set to 900 seconds and a mark heard on the console before.
5. **The readings of rented-9,** with 60 seconds for the look at 8 GiB.

**The order of the 25** comes from one round of the beacon that is named here: round 35234932, due at 2026-12-29 01:36:00 UTC, after this page is public. The five series are shuffled into each other, so that no way has all the early or all the late rounds. `order.py` makes the list.

## What counts as held

The list "When a crash is whole" of rented-9 holds here for each round, with these differences:

- The time of the crash is the first line of its death on the console. For `lockup` that is the panic at the end of the hang. Right before the processor stands still the module writes a line of its own. The page gives the time from that line to the panic too.
- Each round has one crash, so the two rules that begin with the second crash (the graphics unit and the USB controller) are not asked.
- `tests/hundred/count.py` and the third count of the branch `wip/hundred-third-count` count again from the raw files. Both look only at the asked machine. When the counts do not agree, or one says NOT COUNTED or NOT KNOWN, the round was not held.

These parts of rented-9 hold here too:

- its times. A long silence alone ends nothing until 180 seconds after the crash
- a failed login is tried again, but never for the order that crashes
- a round of the beacon that is not used, and its rule
- the console and its login. Between two rounds a new login is signed when the old one is older than 90 minutes
- the way of the orders through `gate.py`. Its list has the five orders of this plan now, and not the usual panic

## When it begins, and how often

- Before round 1 a line with the time is public in `starts.txt`, and so is the order of the 25 in `order.txt`.
- **Each round is started once.** There are three exceptions, and in each of them nothing has crashed: the round broke off before its crash was ordered, the order did not arrive because its login failed, or the module was not loaded. Such a round is started again at once, before the next number, at most twice. After that it is told as not played. The page tells each of these starts.
- That an order did not arrive, or that the module was not loaded, is said only when the same Linux still runs and both machines go on with all three connections. In every other case the round is not held.
- **A round whose crash was ordered and that has no result counts as not held.**
- **Between two rounds** a script on my own computer logs in to the server. It restarts it, checks it, and takes away the machines of the round before, also those of a lost one after all of it was fetched. During a round only `five.py` logs in.

## When it ends

- **A round that is not held ends nothing.** The next one begins after a usual start. None is made again, and none is added. Each series is told as "so many of 5", or of those that were played when the time runs out. A series with a loss stands at the top of the page.
- **If the server does not come back by itself** within at least 20 minutes, everything stops. Then I look at its console, and nothing is installed anew. The rounds that were not played are named as not played.
- **If a script of mine stops between two rounds,** I put it right and go on with the next number, and the page tells it. The programs in `what.txt` are not changed between the rounds. If one has to be, the page says so, and the rounds before and after are told apart.
- **"Did not die"** is said of a round only when the same Linux still runs 90 seconds after the order and both machines go on with all three connections. It is neither held nor lost then, and it is not made again. If the server stands still, is gone or has started anew without a line of a death, the round is not held. Only a series in which no round died is called not played, with the reason. It is not replaced by an easier one.
- The last order is given before 31 December 2026, 20:00 UTC.
- The page comes whatever the result is. No round of it touches the number of rented-9.

## What I expect

- **`oops`, `irq` and `write`:** 5 of 5 each. As soon as the second Linux starts, they take the same way as the ordered crash.
- **`vcpu`:** 5 of 5. KVM has the machine's state in its own fields at that moment, so this should be no harder than the ordered crash. A panic while the processor still runs the machine's own code would be harder, and this module cannot make one.
- **`lockup`:** 5 of 5, and I am less sure here. The connections may hear nothing for as long as the watchdog needs. After that TCP still waits, because it waits longer each time before it sends something again. In three practice rounds on a virtual server the watchdog needed about 30 seconds each time, and the silence was 32 to 53 seconds. So I expect up to 60 seconds of silence here and not 4.5. The panic comes out of an interrupt that cannot be switched off, and the processor that stood still has to be left behind.
- The other times as in rented-9: ready again within 13 seconds after the panic, at most 612 MiB away.

## What is known before

- **Practice on virtual servers.** Each way was played there once with the programs and the module as they are here, except that `write` was satisfied with 2 other writes under way, because a virtual drive has fewer. All five rounds were held, and each server died in its own way. Before that, with earlier versions, ten more rounds were held and seven broke off. My program did not know the first line of an Oops and of a `BUG`, the module read a counter for the whole drive that stays empty when the writes go to one of its parts, and the first practice server had too little memory for both machines.
- **Three comebacks of this server with this build have failed** before. One was in the driver of its network card, and two were lost because the next second Linux did not get the ticks of a timer that it waited for. [rented-9](../rented-9/README.md) tells all three.
- **The fault in the network card's driver came a second time,** on 29 December 2026, with a build that I had tried here for the other fault. The console has the same place in the driver (`ice_flow_rem_entry`). That was the first crash after a usual start, with the same load as this plan. This build starts the card in the same way, because of a word of my own (`async_probe`, `raise/net/image.sh:96`) that starts both of its ports at once. So the same can happen to each of these 25 crashes. By my count it came in 2 of 57 comebacks that started the card in this way. So one of the 25 may well be lost to it (an ESTIMATE from 2 of 57: about one in 25). <!-- not a result: counted from the kernel's logs and from my notes --> If that happens, the round is not held, and the page names the driver.
- **Those two were second crashes without a restart in between.** Here each crash comes after a usual start, so these 25 do not test that fault, and they do not show that it is gone.
- **A row of 24 hours on virtual servers with this build was lost,** after 1,082 held crashes. The cause is not proven, and there is a lead. rented-9 says more.
- **Five rounds of a way show little.** 5 of 5 would fit to a true share of 48 of 100 or more, with 95% confidence (Clopper-Pearson, two-sided). <!-- not a result: calculated from the number of rounds --> They can show that a way does not work. They cannot show that it always works.
- It is one server, one kind of processor and one kernel, and the module is mine.
