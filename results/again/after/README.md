# What is a server like three minutes after a crash?

Two rounds on 27 December 2026, each with one crash of a virtual server that was made anew for it. They are trials and no counted series, and no real
server is among them.

**What was asked.** Most of my rounds look at the first seconds after a crash. Here the second Linux ran for three minutes first. Is the machine still the
same one? Has anything on the server failed since? And does the server still call itself protected against the next crash?

[`after.sh`](../../../tests/qemu/after.sh) asks that. It ends with the number of answers that were wrong.

| Folder | Panic, UTC | On processor | Answers that were wrong | Without a second Linux, s | Processors after it | Whole looks of `raise-watch` |
|---|---|---|---|---|---|---|
| [`processor-1`](processor-1) | 08:02:10 | 1 | 0 | 4.3 | 3 of 4 | 1 |
| [`processor-0`](processor-0) | 08:05:44 | 0, with which the server had started | 0 | 3.7 | 4 of 4 | 1 |

In both rounds, three minutes after the crash:

- The machine was the same start as before the crash.
- No service had failed, and systemd called the start of the system done.
- `raise status` said that the server is protected against the next crash. `raise-watch`, which looks each minute, had found nothing wrong.
- `raise status` named what stays as it is until the next restart: 350 MiB of memory stay away, and drives and cards take fewer requests at a time. In `processor-1` it named the missing processor too.
- `raise grow` was called twice more at the same moment, beside a look of `raise-watch`. That changed nothing.

**For about the first 20 seconds after a comeback `vx` shows "not protected".** The worker of my build writes that; virtax alone has no such word. It waits for the first look of `raise-watch`, because until then it does not know
whether the server is ready. That look began after about 21 s. By `raise status` the server was ready earlier: after the 4.3 and 3.7 s in the table. In the log of the server the worker wrote it about the machine 7.9 s after the start of the second Linux, and 6.6 s in
the other round. That `vx machine list` and `vx machine get` show the same word is read in the code: I did not ask `vx` in those seconds. The worker writes no line when it takes the word back, so I do not know that moment.

I had written down what I expected before the rounds, and each point came. That is my word: these notes are not public.

**The build** is 54224aa0e. It is the build 376e6b61b of the other pages with one repair, and both are lab commits, not public under these ids ([their ids here](../../../docs/COMMITS.md)): the look that `raise-watch` makes each minute now asks
too whether a crash would write down the machines that run. Before that only its look at everything asked it, beside `raise loaded` and `raise status`. So such a server could count as protected for up to a day although a crash
would have written down none of its machines. That holds for 376e6b61b, the build of the other pages. These two rounds did not try the repair, because such a server was not made here. The servers had 8,448 MiB, 1 GiB kept for machines, 4 processors and a BIOS.

## What this does not show

- What comes after three minutes. I did not wait for hours or days here.
- A server at work. One machine with 512 MiB ran, and its program only slept. No connection was open, and nothing worked on the drive.
- A server with a way to the internet. The rounds were played in a net without one, so its name servers never answered. That is no matter of the crash: on three servers of the same morning that had not crashed it was the same, from 38 s after their
  start on. That is my word, the journals are not here.
- That it always goes like this. Each kind was played once.
- A second crash after the three minutes. Crashes in a row are in [`ten`](../ten).

## The files

| File | What it is |
|---|---|
| `checks.txt` | each question of the test and its answer |
| `status.txt` | what `raise status` said after three minutes |
| `watch.txt` | what `raise-watch` had written into the log since the crash: the names of the steps of its first look, as each began. None of them is a fault |
| `journal-lines.txt` | the lines of the server's log about that first look, and the one in which the worker of my build says "not protected" |
| `steps.txt`, `net.txt` | what the second Linux and `raise-net` wrote down about the comeback |
| `server.txt` | the load of the computer, the size of the server, and the hashes of my programs on it |

`tests/rounds/test_again_after.py` holds this page against them.
