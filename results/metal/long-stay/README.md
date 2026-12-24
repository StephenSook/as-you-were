# What a server is like after a comeback, until its next restart

After a crash the machines run on under a small second Linux. This trial asks what the server's owner notices of that, and whether anything fills up with the time. It was made with As You Were itself (build 00354d0e3) on a rented server. It is one stay after one crash, not a counted round.

**What was done.** One machine with 2 processors and 512 MiB. The server's kernel was crashed on purpose, and the server was then left in its second Linux for 42 minutes. <!-- not a result: from log.txt, one stay --> The drives and the card were measured before the crash, three times in the second Linux, and twice after an ordinary restart, each time for 8 s for each line. The questions to the machine came from another server in the same place, three times for 8 s with one caller and with eight.

| | the first Linux | the second Linux |
|---|---|---|
| memory of the server's own Linux, MiB | 17,959 <!-- fact: stay-memory-first --> | 2,958 <!-- fact: stay-memory-second --> |
| processors | 12 <!-- fact: stay-processors-first --> | 11 <!-- fact: stay-processors-second --> |
| requests at a time, for each queue of a drive | 1,023 <!-- fact: stay-requests-first --> | 64 <!-- fact: stay-requests-second --> |
| queues of the card in use | 3 <!-- fact: stay-card-queues-first --> | 1 <!-- fact: stay-card-queues-second --> |
| random reads of 4 KiB, a second | 917,289 <!-- fact: stay-small-reads-first --> | 918,131 <!-- fact: stay-small-reads-second --> |
| reads of 4 KiB one after the other, a second | 13,685 <!-- fact: stay-one-at-a-time-first --> | 13,687 <!-- fact: stay-one-at-a-time-second --> |
| random writes of 4 KiB, a second | 368,207 <!-- fact: stay-small-writes-first --> | 368,450 <!-- fact: stay-small-writes-second --> |
| large reads of an old file, MB/s (two and three measurements, the first column is the lower of two) | 3,881 <!-- fact: stay-large-reads-first --> | 3,935 <!-- fact: stay-large-reads-second --> |
| random reads of 4 KiB, one processor with 256 at a time, a second | 524,302 <!-- fact: stay-deep-reads-first --> | 529,644 <!-- fact: stay-deep-reads-second --> |
| the same with four processors, a second | 1,155,073 <!-- fact: stay-deep-reads-four-first --> | 1,153,052 <!-- fact: stay-deep-reads-four-second --> |
| random writes of 4 KiB, one processor with 256 at a time, a second | 316,725 <!-- fact: stay-deep-writes-first --> | 316,372 <!-- fact: stay-deep-writes-second --> |
| large reads of a new file, 8 at a time, MB/s | 6,697 <!-- fact: stay-new-file-8-first --> | 6,787 <!-- fact: stay-new-file-8-second --> |
| large reads of a new file, 32 at a time, MB/s | 7,051 <!-- fact: stay-new-file-32-first --> | 6,609 <!-- fact: stay-new-file-32-second --> |
| answers of the machine a second, one caller | 14,366 <!-- fact: stay-answers-1-first --> | 14,757 <!-- fact: stay-answers-1-second --> |
| answers of the machine a second, eight callers | 45,219 <!-- fact: stay-answers-8-first --> | 49,180 <!-- fact: stay-answers-8-second --> |
| the longest wait of any of those answers, ms | 2.92 <!-- fact: stay-longest-answer-first --> | 3.14 <!-- fact: stay-longest-answer-second --> |

Each number is the middle one of three measurements unless the line says otherwise. The first four lines are read once. The five lines with 256 at a time and with a new file are from another stay on the same server, five hours later, after the crash of `results/metal/age` (`deep/`).

**What it says.** Until the next restart the server's own programs have less memory, the server does without one processor, and it is not protected against a second crash. The drives and the machine were as quick as before with this load, also when one processor asked for four times as much at once as a queue takes there. One line is lower: with 32 large reads at a time a new file came 6 % slower. <!-- not a result: worked out from the two numbers in the table --> The machine even gave a little more answers in the second Linux; we did not look into why, so we claim nothing from it.

**A number that was wrong first.** The first measurement of large reads gave 6,769 MB/s <!-- not a result: the mistake, told on purpose --> before the crash and 3,942 after it, <!-- not a result: the mistake, told on purpose --> and that looked like a loss. It was the file. Before the first measurement it had been written in one piece; the small writes of the same measurement then went all over it. The control in the first Linux: a new file gave at least 6,701 MB/s, <!-- fact: stay-large-reads-new-file --> and after 8 s of small writes over it 3,924 MB/s. <!-- fact: stay-large-reads-after-writes --> In the second Linux a new file came as quickly, as the table says.

**What grows with the time.** There were 36 looks, one each minute. <!-- fact: stay-looks --> `/keep`, the kept disk, stayed the same to the KiB. <!-- fact: stay-keep-grew --> The monitor of the machine took 4.6 MiB more, nearly all of it in the first eight minutes of the looks, <!-- not a result: from grow.txt, one stay --> and virtax's own programs less than 1 MiB each. The rest is in `check.txt`.

**The card can have its queues back.** The driver takes one queue in such a Linux and allows eleven. `ethtool -L` set them to 3 and back while callers were connected, five times without an error. <!-- not a result: from card-queues-first.txt and card-queues.txt, one server --> Four of these were timed from the other server with a ping every 5 ms: each took at most 7.8 ms, <!-- fact: stay-queues-took --> one ping was lost each time, <!-- fact: stay-queues-lost --> and the longest hole was 15.2 ms. <!-- fact: stay-queues-hole --> The connections went on. Whether more queues make anything quicker was not measured, and As You Were does not do it by itself.

**What it does not show.** One server, one kind of card and drive, one machine that was hardly busy between the measurements. Forty minutes are not a day.

**The files.** `before.txt` and `after.txt` what the server says of itself, `status.txt` what `raise status` said before the crash and `status-after-the-restart.txt` after the restart, `steps.txt` the steps of the comeback, `drives-1` to `drives-5` the measurements of the drives in the order in which they were made, `fresh-first-linux.txt` the control with the new file, `deep/` the later measurement in both Linuxes, `rate-*.txt` the questions, `grow.txt` and `look.txt` the looks, `card-queues*.txt` the card, `asked.jsonl` what four callers at home waited for the whole time (their own line broke off now and then, so a wait of 3 s there says nothing about the server). `rate-first-linux-beside-my-own-fio.txt` is set aside: a measurement of the drives had just ended before it, and it was made again. The programs are in `rig/stay`.
