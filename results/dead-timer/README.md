# When the board's old timer gives no tick after a crash

When Linux starts, it wants to see some ticks of an old timer on the board (IRQ 0). Behind an IOMMU that passes on the interrupts it ends itself when they do not come: `Kernel panic - not syncing: timer doesn't work through Interrupt-remapped IO-APIC` (`check_timer` in `arch/x86/kernel/apic/io_apic.c`). When that Linux is my second one, the machines are lost.

**This page is one half of the story.** On the real server the timer was not dead: an interrupt of the dead Linux held it back, and the network cards too. So the word on this page was not enough there. With it the second Linux came up, heard no network card, and the machines were lost all the same (b7be05f6d0e3, 28 December, 22:04 UTC). [`left-interrupt`](../left-interrupt/README.md) has the cause and the repair, which needs this word too. <!-- not a result: one try on a real server -->

On 28 December 2026 that happened on a real server, with the build 16489dd1d84f, at the second crash in a row on processor 0. The build b7be05f6d0e3 is the same with one word more on the second Linux's line, `no_timer_check`: Linux then leaves that look out. Both are lab commits, not public under these ids. **With that fault planted, the older build lost its machine at the first crash, and the newer one held it through 6 of 6.** All of it is uncounted, and on virtual servers. <!-- not a result: uncounted runs, their files are here -->

**Why the fault has to be planted.** Linux leaves that look out by itself in a virtual server of KVM (`arch/x86/kernel/kvm.c`). So none of my virtual servers ever met it, and none of my usual tests there can show whether the word helps.

## The kernel alone

`small.sh` starts Ubuntu's kernel 7.0.0-56-generic in a small virtual server, without a crash and without anything of mine. It does not see KVM there, and it has QEMU's IOMMU of AMD. The word `acpi_skip_timer_override` makes it look for the timer at a pin where QEMU has none.

| The kernel's line | Ended with that panic | Came up |
|---|---|---|
| the planted fault | 5 of 5 | 0 of 5 |
| the planted fault and `no_timer_check` | 0 of 5 | 5 of 5 |

<!-- not a result: counted in the files of small/ -->

In the five that came up, IRQ 0 had 2 to 6 ticks in all. A pause of two seconds took two seconds, a drive was read and written, and a network card got its address. Two starts with a living timer, with the word and without it, came up too. <!-- not a result: read in the files of small/ -->

**One condition.** Without the timer of ACPI (`pmtmr=0`) the kernel did not come up with the word either: it hung, for the 40 seconds that I gave it. Linux measures each processor's own timer by it, and without it by the ticks that are missing. That is one try (`words/said-first.txt`). The real server has that timer. <!-- not a result: one try, and one line of a log -->

**Other words.** With the same fault I tried, once each, what the crash kernels of Ubuntu 24.04, Fedora and SUSE have on their lines. All three ended with the same panic, and so did `hpet=disable` and `disable_timer_pin_1`. `intremap=off` and `amd_iommu=off` ended with another panic of the same look. Ubuntu's line and `no_timer_check` together came up. <!-- not a result: one try each, in words/ -->

## The whole product

`plant.sh` plants the fault under a whole server with virtax: a table of the firmware makes every Linux on it look for the timer at the wrong pin. The first Linux gets `no_timer_check` by hand, or it would not start. Then `tests/chain/chain.sh` crashes the server again and again, with one machine and two connections, and never restarts it in between.

| Build | IRQ 0 | Crashes held | Longest silence |
|---|---|---|---|
| 16489dd1d84f | no ticks | 0 of 1: the second Linux ended with that panic, and the machine was lost | |
| b7be05f6d0e3 | no ticks | 6 of 6, four of them on processor 0 | 2,933 ms |
| b7be05f6d0e3 | alive | 3 of 3, one of them on processor 0 | 4,087 ms |

<!-- not a result: uncounted rows, their files are in whole/ -->

After the sixth crash the running Linux had not had one tick of IRQ 0. <!-- not a result: whole/join-115/planted-after.txt -->

## What this does not show

- **What the real server needs.** Here a wrong pin keeps the ticks away, and nothing else is wrong. There more was held back than that timer, and the word alone did not save the machines.
- A real server at all, or how often the fault comes.

## The files

| File | What is in it |
|---|---|
| `small.sh`, `small/` | The program, and the console of each of its 12 starts |
| `words/` | One start for each other line. `said-first.txt` is the output of the first five tries, before the ten |
| `plant.sh`, `qemu-dead` | How the fault was planted under a whole server |
| `whole/` | A folder for each row: the count of each crash, both counters' words, and what the server said before and after. `join-113/console.txt` is its console from the crash to the second panic |

Addresses of servers are taken out. The programs are as they ran, but for the names of folders and two comments. `hp.bin` is the firmware's table, 61 bytes that say `Hewlett-Packard` and `HP Compaq nx6115`: Linux knows that laptop as one whose timer is at that pin.
