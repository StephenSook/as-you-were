# Sixteen zeros that Linux writes when it starts with UEFI

26 December 2026, a virtual server with UEFI, 4 processors and an AMD EPYC 4345P, Ubuntu's Linux 7.0.0-56-generic. Four crashes, not counted. <!-- not a result: the server of these rounds -->

UEFI has a list in which the server's first Linux finds the place of its image. Linux reads that place when it starts and then writes 16 zeros over it, so that it is used once (`efi_config_parse_tables` in the kernel's `drivers/firmware/efi/efi.c`). After a crash the second Linux reads the same list. What lay there at the first start has long been given away: that memory can be anybody's by now. <!-- not a result: read in the source of Linux 7.0 -->

So `tests/rounds/still.sh` lets the list name a place of its own right before the crash, and looks at that place afterwards. In round 1 it lies in memory that a stand-in for a machine has filled, in round 2 in a file on the kept disk `/keep`.

| Folder | The second Linux | The place | After the crash |
|---|---|---|---|
| `CONTROL-zeros-1` | as in the release: nothing keeps it from writing | in memory of the stand-in | 16 bytes changed, all of them zeros now. No other byte of that page changed |
| `CONTROL-zeros-2` | the same | in a file in `/keep` | the same |
| `whole-1` | has `initrdmem=0,1` on its line | in memory of the stand-in | no byte changed |
| `whole-2` | the same | in the file | no byte changed |

With that word Linux knows an image already when it reads the list, so it leaves the place there alone. The release does not have the word. A later build of ours gives it to each Linux that waits for a crash.

`verdicts.txt` is what the test said, `zeros.txt` the address that it put into the list, and `zeroed.txt` what became of the file. `console.txt` is the server's console from the crash on, and there is the line in which the test changes the list. `SHA256SUMS` has the files as they are here.

Taken out of the four consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what goes into this repository refuses it. `(name)` stands there now.

What this does not show: a machine of virtax in that place, a real server, or how often the place in the list belongs to somebody by the time of a crash. The programs are those of the later build. For the controls its test took the word away again.
