# The last words of a Linux that crashed, read while its machine ran on

One crash of a virtual server, on 28 December 2026 at 19:51 UTC, with the build before the one that I hand in (`16489dd1d84f`, a lab commit: [its id here](../../docs/COMMITS.md)). The machine went on, and [the command in `docs/INSTALL.md`](../../docs/INSTALL.md#after-a-crash) printed **the whole call trace of the panic**. <!-- not a result: one uncounted crash, its files are here -->

It is one crash, it was ordered, and it counts for nothing. I played it to see that command do what the page says.

- **What was played.** `tests/rounds/run.py` with one round: a restart as a control, the same time without a crash, and the crash. `round.txt` has what it said of the three. The restart has to be FAIL, since the machine is another start then. The caller heard nothing for 3,153 ms. <!-- not a result: one uncounted crash -->
- **What the command printed.** 200 lines, which is as many as the program keeps, about 16 seconds after the panic. The last 33 are in [`said.txt`](said.txt), from the order to crash to the end of the trace. The 167 before them are left out here: that is what Linux wrote when it started. <!-- not a result: counted in the file of one uncounted crash -->
- **Nothing of the trace is missing.** The server's serial console showed the same lines while Linux died ([`console.txt`](console.txt)). Each line of `said.txt` stands there, and the console has no other line of that Linux after the order. `tests/rounds/test_last_words.py` compares the two.
- **Who can read it.** Both files, the one in `/keep` and the copy on the drive, belong to root and have the mode 0600 (`files.txt`). I read them as root, and did not try another user. <!-- not a result: the mode of two files -->

**What it does not show:** a panic that came by itself, a real server, or a Linux whose log was damaged when it died.

| File | What is in it |
| --- | --- |
| `said.txt` | What the command printed, from the order to crash on |
| `console.txt` | The serial console, from the order to crash until the machine went on |
| `round.txt` | What the test said of its three parts |
| `files.txt` | The two files on the server, and that they are the same |
| `status-after.txt` | `raise status` in the second Linux, right after the command |
