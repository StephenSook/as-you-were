# Checks that were seen to fail

A check that has never been red may be unable to be red. Each check has a self-test (`tests/ci/selftest.sh`) that plants a fault and wants exit code 1 with its reason. This page lists red runs that happened on GitHub.

| When | Commit | Run | What was red | Why |
|------|--------|-----|--------------|-----|
| 23 December 2026 | ad4e941 (merge into main) | [51404996545](https://github.com/StephenSook/as-you-were/actions/runs/51404996545), first attempt | jobs `zig` and `rust`, cancelled at their time limits | A real fault, not a planted one. The download of Zig from ziglang.org stalled, and `curl --retry` does not treat a stalled transfer as an error. The same step took 20 seconds in the runs of the morning, so the branch had been green; no cache is involved. | <!-- not a result: a time read from the run logs -->
| 23 December 2026 | lane/ci-2 before its merge | [51413905514](https://github.com/StephenSook/as-you-were/actions/runs/51413905514) | job `site` | Real: tests of the page that wait for its next version. The job ran the page as another branch held it. |
| 23 December 2026 | a throwaway branch, faults planted | [51418512961](https://github.com/StephenSook/as-you-were/actions/runs/51418512961) | `text`, `papers`, `rust`, `zig`, `claims`, `module`, `suite (rest-1)`, `virtax-suite` | Planted, one fault for each: a shell warning, a C file without a licence line, unformatted Rust and Zig, a number that no result holds, a module that does not compile, a failing test in a crate of virtax. Each job's log gives that reason. |
| 23 December 2026 | ef75fa6 (lane/witness-fix) | [51450004513](https://github.com/StephenSook/as-you-were/actions/runs/51450004513) | job `witness` | Real: the caller cut its connections with a socket filter, and newer Linux lets only CAP_NET_ADMIN put one on a TCP socket. The tests had run as root before. |

## Not seen red on GitHub

- `history` and `secrets`: the hooks of this repository refuse the commit that would plant their fault, and they are not gone round. Their self-tests plant it.
