# A page of a machine's memory is broken

**What this shows, and what not.** QEMU reported the errors, and the memory below was good. So this shows what Linux, our module and virtax do when they are told of a broken page, and what is written down of it. It is no real read of a broken place. None of these runs is counted: they say what happens, and not how often. <!-- not a result: how the runs were made -->

On 27 December 2026 we played six ways twice each, on three virtual servers, and one of them two more times. Four of the ways are with a build made after the release, commit 305660564, whose module keeps a list of broken pages. The release de53afe1b has no such list. Two ways are with virtax v0.1.19 alone. Server 3 had four machines with a caller each and a fifth one, and the page was one of that fifth machine's. Four more machines ran on another server, and all four went on in every run. We had written down what we expected of each run before the first one began (`orders-1.txt`). <!-- not a result: how the runs were set up -->

| Run | What was reported | The machine with the page | The four others of server 3 | No answer from them for | Did a new machine get the page? |
| --- | --- | --- | --- | --- | --- |
| `ours-words-read-1` | the page, as read by its own machine | was ended | 4 went on | 0.3 to 0.4 s | no, 4 new ones were made |
| `ours-words-read-panic-1` | the same, and then the server's Linux crashes | was ended | 4 went on | 6.9 to 7.0 s | no, 4 new ones were made |
| `ours-words-found-panic-1` | the page, found by the hardware and not read yet. Then the server's Linux crashes | went on | 4 went on | 3.7 to 4.3 s | no, 4 new ones were made |
| `ours-words-kernel-1` | the page, as read by the server's own Linux | started from its disk | 0 went on, 4 started from their disks | 16.8 to 17.9 s | it was not looked at: everything started again |
| `plain-words-read-1` | the page, as read by its own machine | was ended | 4 went on | 0.3 to 0.4 s | no, 3 new ones were made |
| `plain-read-1` | the page, as read by its own machine | runs again | 0 went on, 4 started from their disks | 24.3 to 25.2 s | it was not looked at: everything started again |
| `ours-words-read-2` | the page, as read by its own machine | was ended | 4 went on | 0.3 s | no, 4 new ones were made |
| `ours-words-read-panic-2` | the same, and then the server's Linux crashes | broke off by a fault of our test | | | |
| `ours-words-found-panic-2` | the page, found by the hardware and not read yet. Then the server's Linux crashes | went on | 4 went on | 5.1 to 6.0 s | no, 4 new ones were made |
| `ours-words-kernel-2` | the page, as read by the server's own Linux | started from its disk | 0 went on, 4 started from their disks | 18.2 to 19.1 s | it was not looked at: everything started again |
| `plain-words-read-2` | the page, as read by its own machine | was ended | 4 went on | 0.4 s | no, 3 new ones were made |
| `plain-read-2` | the page, as read by its own machine | runs again | 0 went on, 4 started from their disks | 24.4 to 25.3 s | it was not looked at: everything started again |
| `ours-words-read-panic-try` | the same, and then the server's Linux crashes | was ended | 4 went on | 4.3 to 4.4 s | no, 4 new ones were made |
| `ours-words-read-panic-3` | the page, as read by its own machine. But the processor was in Linux' own code just then | started from its disk | 0 went on, 4 started from their disks | 20.0 to 20.7 s | it was not looked at: everything started again |

<!-- not a result: uncounted runs. One or two builds ran on the same computer beside most of them, so these times are no measurement -->

- **`read`: only the machine that reads its broken page is ended.** The others of that server did not notice it. Our module put the page on its list and wrote "the hardware gave up on page" with its number and "it is not given out again" into the server's log. Then new machines were made until next to nothing was left of the kept memory, and none of them got the page.
- **`read-panic`: the list outlives a crash.** After the machine had ended the server's Linux crashed. Our second Linux went on with the four others. The page was marked as broken there too, and no new machine got it.
- **`found-panic`: an error in a page that was not read yet.** Linux found it when it looked, and our module put the page on its list. After the crash all five machines went on. We had expected that the machine keeps its page until it is stopped. But our look found the page in the memory of no machine any more. When that machine was stopped, no new machine got the page either.
- **`kernel`: when Linux itself reads the page, everything of that server starts again.** Processor 1 read it, and QEMU called the state of that processor whole. Linux did not get over it and ended. Our second Linux let nothing go on, and `raise status` says "an error of the hardware ended the dead Linux (machine check)". So an error in one page of one machine cost all five a start from their disks. A line that each of the four had put on its disk before was there afterwards.
- **virtax alone** ended the one machine in `read` as well, and Linux marked the page, so no new machine got it.

**Why there are two kinds of servers.** Linux gets over such a read only when the processor says that it can. QEMU's processors here do not say so. For the runs with `-words` server 3's Linux had `setcpuid=succor,overflow_recov` on its command line, which Linux itself calls "for TESTING ONLY". Without these words its Linux ends at the first report, and all machines of that server start from their disks: that is `plain-read`. <!-- not a result: settings of the test -->

**The error had to be reported more than once.** The program of a machine lives through the first report: virtax's monitor is written in Rust, and Rust's own handler takes the first signal. A real broken place reports itself at each read. Our test does so by reporting again, once a second, until the machine has ended. That took two or three reports. <!-- not a result: what page.py does, and `times` in each page.json -->

**One run broke off by a fault of our test.** In `ours-words-read-panic-2` the test reported the error again while the processor was still at work on the one before. A processor resets then, and QEMU does the same: "Previous MCE still in progress, raising triple fault" (`read-panic-2.txt`). So the test had reset the server, and the run says nothing. It stays in the list as it came out. Since then the test asks the processor first. With that test we played the run two more times, on the same day. `ours-words-read-panic-try` came out as expected. In `ours-words-read-panic-3` (`orders-2.txt`) the processor was in Linux' own code in the moment in which QEMU reported the read. So Linux took it for a read of its own and ended, and our second Linux let nothing go on, as in `kernel`. We had expected something else, and the list says 1 for it. QEMU cannot wait for the moment in which the machine itself reads, so a run of `read` can always end like that.

**What stays open**

- What it does on a real AMD processor to fill a broken page with zeros for a new owner. AMD has an instruction of its own that clears a broken place, and Linux does not use it there. An ordinary write can be quiet, and then the page is good again or stays broken. Or it is an error in Linux itself, and then the server crashes. The list keeps such a page from a new owner, so neither can come up there. No virtual server can show which one is true.
- A real broken place, and a processor whose state is damaged with it. For that the later build lets nothing go on ([`hardware-refusal`](../hardware-refusal/README.md)).
- What a machine finds when it reads such a page later, in which the hardware had found an error before anything read it.

| File | What it is |
| --- | --- |
| `orders-1.txt`, `orders-2.txt` | The two lists, each written before its first run, with what we expected, and below it how each run ended. `ours-words-read-panic-try` was played right before the second one and is in none |
| `words.txt` | For each run: what Linux wrote of the error, what the Linux after it said of that, and `raise status` after the run |
| `read-panic-2.txt` | How the run that broke off ended |
| `*.tar.xz` | All files of a run, as in [`hardware-refusal`](../hardware-refusal/). `page.json` has what became of the page |
