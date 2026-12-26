# A program that needs a page when the kept region is full

25 December 2026, four rounds of one test on the build 59704e324c85, whose `virtax/` is that of the release byte for byte: `virtax/worker/kernel/tests/memory/kept.rs::a_fault_on_a_full_region_fails_and_harms_no_other`. It needs root and our module with a kept region, so no run on GitHub plays it. `results/module/suite.txt` has it for older commits. `results/full-region` is another thing: two whole machines on a region that is too small for both.

It passed 4 of 4 times. `../stops-59704e324/orders.txt` has the rule, part C. It was committed before.

The test takes every page of the kept region but one that it wrote before: 2,052,607 pages. Then an ordinary program touches one more. It gets SIGBUS and ends. What was in the first page is still there. When the pages are given back a page can be written again, and in the end the module counts as many free pages as at the start.

| The module | Rounds | The program had ended and the pages were back after |
|---|---|---|
| as a server gets it, without test hooks (`as-a-server-gets-it.txt`) | 3 of 3 | 55, 49 and 49 ms |
| the same source with its test hooks (`with-test-hooks.txt`) | 1 of 1 | 70 ms |

With the test hooks the module also compares its notes and tables with its layers and regions after the round. They agreed.

## The build and the place

Commit 59704e324, `virtax/` d7497cfb643229cd62af2c4aca01148d564e8b75. The module's source has the sum 3658ac0a0e8740fe05be02bb7edb29ff58092605d77da01eba5df9cec9fe56a9, and the release's package has the first twelve digits of it in its name (`virtax-host-dkms_0.1.19+ayw.3658ac0a0e87_all.deb`, listed in `results/left/named-left-2/where.txt`). Built from it on the computer under the virtual server:

- without test hooks: 5fac1cc7839bfb31af78e391cc25e64f1a68ecd249a505d73ca0843174e79e2b
- with test hooks: 5e3ef4320b5ed2fd122af3bc23223146bcb09d3fc98239bb35fa0dff14006aca

It ran in the virtual server that `virtax/worker/kernel/try/stock` makes, with Linux 7.0.0-56-generic of Ubuntu 24.04 and a kept region of 8 GiB, on an AMD EPYC 4345P. The control codes of the terminal are taken out of the two logs, nothing else.

## What this does not show

- There is no control. No module with a fault planted for this was made.
- The program that ends is an ordinary one. A machine that needs a page too many stands still instead: `results/full-region`.
- The other tests of the module did not run again here.
