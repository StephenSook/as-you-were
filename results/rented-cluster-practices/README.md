# The practice rounds of the rented cluster, not counted

These rounds ran on the same rented servers as [`rented-cluster`](../rented-cluster/), before its counted run, as step 3 of
its plan. They count for no number there.

- `practice` ran with the tests of lab commit 31376e9fb. It did not come as written: each worker sent its machines'
  traffic out of its card toward the helper, so every machine's round broke off before any crash, as addendum 5 of the
  plan says. Its records stop before they name a commit. Then the servers stayed as they were, and `hand-1` is the usual
  restart of servers 2 and 3 by hand that came after it.
- `practice-2` ran with the tests of lab commit ac50e5d06, as the counted run did, and with its words. All eight machines
  went on <!-- fact: rented-cluster-practices-went-on -->, and the ninth one that was made after the crash answered.
  <!-- fact: rented-cluster-practices-new-answered -->

`<run>.tar.xz` holds the files of each run, `<run>.log` what the test printed and `<run>.txt` its first and last line.
`summary.txt` is counted from the archives with the programs of the runs, which lie in
[`../rented-cluster/tests-ac50e5d06/`](../rented-cluster/tests-ac50e5d06/):
`python3 results/rented-cluster/tests-ac50e5d06/tests/rounds/cluster_sum.py --check results/rented-cluster-practices`.
The ones in this repository's own `tests/` are of another commit and do not read these runs.
The files were made clean as in [`rented-cluster`](../rented-cluster/).
