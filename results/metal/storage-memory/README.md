# Why the storage server takes more memory while machines write

One look at one server, made while four machines worked on it for three and a half hours (As You Were itself, build 00354d0e3, a rented server with 12 processors). Two of the machines wrote small transactions the whole time, each of them flushed. The question was whether anything of ours grows without an end.

**What was seen.** The storage server's own memory went from 122 MiB <!-- fact: storage-memory-first --> to 232 MiB <!-- fact: storage-memory-after-70 --> in the 70 minutes after the start, and in the more than two hours after that only to 241 MiB <!-- fact: storage-memory-last --> (`looks.txt`, one look each minute, 3.5 hours). <!-- fact: storage-memory-hours --> In the whole time the two disks wrote 67.4 GB into their logs. <!-- fact: storage-memory-written -->

**What it is.** Of the memory that glibc held for it after 74 minutes, 58 MiB were in use <!-- fact: storage-memory-in-use --> and 181 MiB were free, but not given back. <!-- fact: storage-memory-kept --> They lie in 96 heaps, <!-- fact: storage-memory-heaps --> the most that glibc makes for 12 processors. Most of these have hardly anything in them but 1 MiB of free room at their end (`inside-the-heaps.txt`). The number of heaps with that much rose from look to look, until nearly all of them had it (`heaps-*.txt`).

**Who takes it.** For one minute every large request for memory was counted (`large-pieces.txt`). Only one kind of thread asks for exactly 1 MiB of zeros: `virtax-fill`. It is ours and not virtax's: since commit 59cb4bbf5 a thread fills each new file of 64 MiB of a disk's log before the log needs it (`fill` in `virtax/worker/storage/src/engine/store.rs`). About 4.7 of these threads started in a minute here. <!-- fact: storage-memory-fills --> Each takes its 1 MiB, writes it 64 times and ends.

**Why it adds up.** This part is how glibc is known to work, and it fits the numbers, but we did not trace it. A new thread gets a heap that no other thread has. When there is none, it gets the next one in the ring. The storage server had more threads than heaps, so each `virtax-fill` left its 1 MiB in another heap.

**Where it ends.** glibc makes at most 8 heaps for each processor. So we expect about 8 MiB for each processor of the server, and more only where two of these threads meet in one heap. <!-- not a result: worked out from the way glibc is set --> At the end 95 of the 96 heaps had it. <!-- fact: storage-memory-heaps-that-keep -->

**An explanation that was wrong first.** We took the disks' own threads for the cause, because each write is copied into a new buffer. The count says no: none of them asked for more than 64 KiB. <!-- fact: storage-memory-disk-threads-largest -->

**What it does not show.** One server, three and a half hours, two busy disks with small writes. How much virtax's own storage server grows under the same load was not measured. Its threads that bring logs into the pool ask for up to 4.4 MB at a time, <!-- not a result: the largest request in large-pieces.txt --> and some of the larger heaps are theirs.

**The files.** `looks.txt` the storage server's memory once a minute; its `pss` also counts pages of the machines that it reads and writes, `anon` is its own. `heaps-1` to `heaps-6` the sizes of its pieces of memory. `inside-the-heaps.txt` how much of each heap is in use, read without looking at what is in it. `large-pieces.txt` requests of 256 KiB and more in one minute, and the sizes of all requests for zeros by thread. `fills.txt` when a `virtax-fill` started. `logs.txt` the storage server's own lines about its logs. The programs are `rig/storagememory.py.txt` and `rig/age`.
