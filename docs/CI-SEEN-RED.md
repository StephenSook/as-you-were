# Checks that were seen to fail

A check that has never been red may be unable to be red. Each check has a self-test (`tests/ci/selftest.sh`) that plants a fault and wants exit code 1 with its reason. This page lists red runs that happened on GitHub.

| When | Commit | Run | What was red | Why |
|------|--------|-----|--------------|-----|
| 23 December 2026 | ad4e941 (merge into main) | [51404996545](https://github.com/StephenSook/as-you-were/actions/runs/51404996545), first attempt | jobs `zig` and `rust`, cancelled at their time limits | A real fault, not a planted one. The download of Zig from ziglang.org stalled, and `curl --retry` does not treat a stalled transfer as an error. The same step took 20 seconds in the runs of the morning, so the branch had been green; no cache is involved. | <!-- not a result: a time read from the run logs -->
