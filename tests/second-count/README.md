# A second count of the rented crashes

After the server crashed, did the machine keep running or start again?
This program checks the replies on both connections and the writes on disk.

It was written apart from both judges of [tests/rounds](../rounds/README.md), from the raw files
of eight rounds under shuffled names. No code, verdict or other word of a judge was with them.
The rules were written down before the program. After a first look at the files,
five points changed. The end of [RULES.md](RULES.md) records each change and why.

From the repository root, with Python 3.12 and its standard library, run

    python3 tests/second-count/count.py --table

The rows follow the original order, r1 to r8. The program ends with 1 when it cannot
decide a round, and with 0 when each one went on or began anew.

| Round | Boot | A | B | Data ms | Reply ms | Matched | Blocks | Clock ms | Verdict |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| d-makers-1 | new | RST | RST | 561.683 | 562 | 672/673! | 0/672! | ? | BEGAN ANEW |
| b-1 | same | on/FIN | on/FIN | 1930.789 | 1931 | 1494/1494 | 1494/1494 | -0.768 | WENT ON |
| d-no-disk | new | RST | RST | 752.273 | 753 | 638/639! | 0/638! | ? | BEGAN ANEW |
| b-3 | same | on/FIN | on/FIN | 1979.450 | 2019 | 549/549 | 549/549 | -0.108 | WENT ON |
| d-makers-2 | new | RST | RST | 1946.840 | 2145 | 235/236! | 0/235! | ? | BEGAN ANEW |
| b-2 | same | on/FIN | on/FIN | 2029.741 | 2029 | 547/547 | 547/547 | +0.189 | WENT ON |
| d-makers-3 | new | RST | RST | 386.333 | 586 | 164/165! | 0/164! | ? | BEGAN ANEW |
| d-no-capture | new | RST | RST | 492.131 | 690 | 166/167! | 166/166 | ? | BEGAN ANEW |

The caller opened connection A. The machine opened B.
`on/FIN` means the connection closed after the work. `RST` means it reset.
`Data` gives the longest gap between data packets from the machine.
`Reply` gives the longest gap between answers. Neither counts a final silence.
The recordings hold packet headers only. They cannot show what the packets carried.

`Matched` counts valid answers against requests. `Blocks` compares the final file
length in blocks with the expected count. An `!` marks a failed check.
`Clock` compares elapsed time on the machine and at the caller through the
first request after the gap. A `?` means the comparison was missing.

The tests check both judges' `again.txt` tables for these and six unseen older rounds.
They compare every verdict and, where the machine went on, the gap between answers.

**The 100-round build.** The same program also counts the crashes of [the 100-round build, de53afe1b](../../results/rented-3/README.md). They were played after it was written, and it was not changed for them.

    python3 tests/second-count/count.py --table results/rented-3/e-?/judged/?-panic

It ends with 0 and says `WENT ON` for each of them, as both judges do.

What a second count shows: the saved files agree with each other. It cannot show that they were not made up.
