# S244/S245: our reports on virtax's newest release, v0.1.25. Plan, written before the first run (time below)

Question: is each fault that we reported, and that virtax says is repaired, gone in v0.1.25? The test is the one of the report, as it stands on GitHub, copied by a
program. Nothing of virtax's source is changed. Each test also runs on the last release before the repair, where it has to fail: else the test shows nothing.

| Report | Repair said to be in | Test | Before | Now | Runs each |
| 2024 | v0.1.21 | overwritten.rs of the report | v0.1.20 | v0.1.25 | 10 (a race: a run can pass by chance) |
| 2057 | v0.1.21 | two tests at the end of worker/storage/tests/engine.rs | v0.1.20 | v0.1.25 | 10 |
| 2069 | v0.1.22 | three tests at the end of worker/storage/tests/engine.rs | v0.1.20 | v0.1.25 | 10 |
| 2164, 2172, 2199, 2370 | v0.1.22, v0.1.22 (first step only), v0.1.22, v0.1.23 | on virtual servers, each with a plan of its own, after these three | | | |

GONE: all runs pass on v0.1.25, and it failed before. STILL THERE: a run fails on v0.1.25 in the way of the report. NOT SHOWN: the test does not build on v0.1.25, or it
did not fail before. If a test needs a change to build on v0.1.25, the change is told line by line.
Written 2026-12-29 03:05:02 UTC
