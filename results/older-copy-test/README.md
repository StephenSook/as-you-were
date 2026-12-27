# One of virtax's own tests, again and again

How often is `power_loss::a_whole_copy_an_older_build_left_keeps_what_a_checkpoint_made_safe` red? It is a test of virtax's storage engine, in `worker/storage/tests/engine/power_loss.rs`. Its text here is that of the release.

It was played on 27 December 2026 with two builds: `ours` is commit 036859a4f of this branch, and `import` is 38c71c1e6, virtax v0.1.21 as it was published. The two took turns, so both had the same drive under them. Four pairs ran at once on four processors of the computer that we rent for tests.

| File | What ran beside it | `ours` | `import` |
|---|---|---|---|
| `calm.txt` | nothing of ours on purpose | 2 of 800 red | 5 of 800 red |
| `busy.txt` | a program of ours that wrote 64 MiB to the same drive and synced it, again and again | 118 of 400 red | 118 of 400 red |

Each line of the files is one turn: which of the four pairs, the build, `green` or `red`, and how many milliseconds the turn took.

The load in `busy.txt` was made by us, so its numbers say nothing about how often the test is red elsewhere. Other tests of ours used the computer meanwhile, also during `calm.txt`.

On GitHub's computers the job with this test was played 4 times with this tree, and the test was red in 3 of them: in the [run of 036859a4f](https://github.com/StephenSook/as-you-were/actions/runs/51983888849) at the first play and not at the second, and in the [run of b7b2ed31f](https://github.com/StephenSook/as-you-were/actions/runs/52039522133) at both. That commit adds one text file and no code.

We did not change the test.
