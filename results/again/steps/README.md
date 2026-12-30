# A second crash in the middle of `raise grow`

After a crash the server runs on in its second Linux, and [`raise grow`](../../../docs/DESIGN.md) makes it safe against the next one. That takes some
seconds and has several steps. What if the server crashes again in between? This test crashes it at each of 15 places.

Played on 27 December 2026 in four rounds, each on a virtual server that was made anew, with the joined build 376e6b61b, a lab commit, not public under this id ([its id here](../../../docs/COMMITS.md)). **No machine ran on the server.** The rounds are a test
of the steps, and no counted series. No real server is among them.

**How each one goes.** The server starts as usual and crashes. Its second Linux comes up, and there the test runs `raise grow`. At the named place the
server crashes again. At seven places a control build of `raise` does that after its own step, and at six a test module in the kernel. In `unlisted` and `end` the test
crashes the server about 3 s after `raise grow` has ended. In `unlisted` that module had also kept one function of the kernel from doing its work.
Several times a second the server writes on its console whether it calls itself protected. The longest gap was 0.9 s, and the last word came 2 to 295 ms before the second
crash. That last word is the one in the table.

**What has to come** stands for each place in [`steps.txt`](../../../tests/rounds/still/steps.txt), and was there before the rounds:

- `restarted`: no next second Linux was ready, or nothing could start it in that moment. The server restarts as after any crash. Then it must not have
  called itself protected.
- `back`: the next second Linux goes on.
- It may call itself protected only at the end, when all was done and nothing went wrong.

| Place | Where it crashed | Said "protected" before | What came | Round |
|---|---|---|---|---|
| `looked` | when it was known which memory may be taken | no | restarted | 27-0103 |
| `marked` | when the dead Linux was not read any more | no | restarted | 27-0103 |
| `place-half` | in the kernel, while the place for the next Linux was taken | no | restarted | 27-0103 |
| `place-named` | in the kernel, while that place got its name | no | restarted | 27-0103 |
| `place` | when that place was there | no | restarted | 27-0103 |
| `enough` | when there was the memory that loading needs | no | restarted | 27-0103 |
| `loading` | in the kernel, while the next Linux was loaded | no | restarted | 27-0103 |
| `loaded` | when it was loaded | no | back | 27-0159, 27-0449 |
| `list` | in the kernel, when it writes its list for the next Linux anew, at the first time | no | restarted | 27-0108 |
| `list-later` | the same, at the fifth time | no | restarted | 27-0108 |
| `memory-half` | in my module, at the twelfth block of memory that it handed over | no | back | 27-0159, 27-0449 |
| `memory` | when all memory was there | no | back | 27-0159, 27-0449 |
| `checked` | after the last check | no | back | 27-0159, 27-0449 |
| `unlisted` | after all of it, but from the fifth time on the kernel had not written that list anew. `raise grow` noticed: "NOT PROTECTED: 10 blocks of memory are not in the list for the second Linux" (6 blocks in 27-0449) | no | back | 27-0159, 27-0449 |
| `end` | after all of it | yes | back | 27-0159, 27-0449 |

All 15 ended as they have to. Six of them did not at the first try. They were played twice more, and ended right both times.

## Six of them were wrong at first

In the rounds 27-0103 and 27-0108 all six places that have to end with `back` ended with `restarted`. `steps.py` said WRONG six times, and in `end` even that
the server had called itself protected and was not. The raw files of these six are here too.

The next Linux had come up each time, and had found the kept memory. What ended it was my test. The program that stands there for the machines
looks at pages that the test had marked. A part of its list was of an older start of the server. At one of these addresses the kernel
refused the look (`look: FAILED memory at ...: Operation not permitted`), the program gave up, and the server restarted as it has to when nothing goes on. In all six
the address was 39 to 272 MiB above the start of the new Linux. I take it for that Linux's own memory. The consoles say where it begins, and not where it ends.

I changed the test (commit f788ff1ba): in this test the program leaves the pages of the older start out. Then I played these six again, and only these. That is 27-0159.

**That repeat had another layout, so it showed less than I wanted.** In the six wrong ones 2 GiB were kept, and the next Linux lay directly behind the kept memory
(`elfcorehdr=0x1c0000000`). In 27-0159 1 GiB was kept, and it never lay directly behind. In the six wrong ones the program also ended before it had said how many of the kept
pages were whole. In the round [`guilty/machine`](../guilty) the second Linux after the second crash did lie
there, with 2 GiB kept, and three of three machines went on. But that crash came after a finished `raise grow`.

**So I played the six once more in the old layout.** That is 27-0449: 2 GiB kept, and the next Linux at `0x1c0000000` in all six. I had written down before what has to come: six of
six, and all pages whole. It came. Before that round I changed the test once more (commit 1f3940d09): it now also counts the pages of the region that the server had made at its usual start.
The program no longer looks at the older addresses. So this shows that the old layout goes right, and not that one of them lay in the new Linux's memory again.

## What this does not show

- What a machine or a connection would have noticed. None was there. [`guilty`](../guilty) and [`ten`](../ten) have machines, but no crash before `raise grow` was done.
- Nine places were played once, and the six that end with `back` twice with the result in the table. That shows that it can go right, not how often it goes wrong. Two rounds were begun before, at 00:31 and 00:51 UTC, and ended before any crash: a package was missing on
  the server, and my programs did not compile in a folder that had parts of two versions. Their files are not here.
- In the six of 27-0159 and the six of 27-0449, 1,000 of 1,000 marked pages in the kept memory were whole. In 27-0449 all 64 pages of the region were whole too that the server had made at its usual start. In 27-0159 the program could not count those yet, and printed
  `look: FAILED 0 of the 1 regions of kept memory are of this crash`. The region is the one that the server made at its usual start, and the program expects one of the
  Linux that had just died. So for the pages of that region 27-0159 says nothing.
- The kept region had 2 GiB in 27-0103, 27-0108 and 27-0449, and 1 GiB in 27-0159. The firmware was a BIOS, and there was no IOMMU.
- Which build it was is my word. `programs.txt` in 27-0159 and 27-0449 has the hashes of the programs, and they are the same in both. `raise-first` and `raise-state` are byte for byte those of the
  joined build on the page [`first-crash`](../first-crash). `raise` has another hash: this test compiles without the flags of a release. In the two rounds before these, the test did not write the hashes down. They
  were played from the same folder of compiled programs, and `raise`, `raise-first` and `raise-state` in it are older than all four rounds. That is my word too.
- `where.txt` names the source by its tree. The three trees differ only in the test. They are not public by these numbers either. In 27-0449 the change of 1f3940d09 was made by hand, because that tree has
  a few lines more in the same file.

## Count it again

    python3 tests/rounds/still/steps.py results/again/steps/27-0159 loaded memory-half memory checked unlisted end
    python3 tests/rounds/still/steps.py results/again/steps/27-0449 loaded memory-half memory checked unlisted end

`tests/rounds/test_again_steps.py` holds this table against `steps.txt` in each folder, and `steps.txt` against the consoles.
`tests/rounds/still.sh steps` plays it.

| File | What it is |
|---|---|
| `steps.txt` | what came at each place, as the loop wrote it down |
| `<place>.console.txt.xz` | the server's console from before the second crash until it was back |
| `<place>.wake.jsonl` | what the Linux that woke wrote down of itself. Empty where none woke |
| `where.txt` | the kernel, the processor, the firmware, the size of the kept region, and the source by its tree |
| `programs.txt` | the hashes of the programs, in 27-0159 and 27-0449 |
| `unlisted.said.txt`, `end.said.txt` | what `raise grow` said there, in 27-0159 and 27-0449 |
| `image.txt` | the hash of the image of the second Linux. It has the test's program in it, so it changed with the test |

Taken out of the consoles: the hash of a key that Ubuntu's kernel makes for itself, `(hash)`, and one word, the name of an
application in Ubuntu's own list of AppArmor profiles, `(name)`, because my checks of what goes into this repository refuse both.
