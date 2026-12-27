# Plan of three controls on the same rented server, written down before the first one

This page is a plan too. Each control is the crash of `results/rented-1` with one thing taken away. In each the machine must NOT go on, and the judges have to say FAIL. If one of them passes, the rounds of `results/rented-1` prove nothing.

| Round | What is taken away | How |
|---|---|---|
| `c-makers` | all of As You Were | `raise/install/remove.sh`, a restart, then virtax 0.1.19 as its makers publish it, with their installer, and one more restart. The five programs of virtax and the version of its module are compared with the makers' release |
| `c-no-disk` | the kept disk | the storage server is started without its two settings for it |
| `c-no-capture` | what the processors were doing | the program that prepares this loses the right to be run, then a restart. The file stays as the release has it |

They are played once each, in this order, after the three rounds. `turn-<number>-<kind>.txt` has every step that made the server so, with its time. Between them the server is made ours again.

`c-makers` runs without `--takeover`, so its plan already says FAIL. The other two run with it: there the plan says PASS, the judges have to say FAIL, and `run.py` ends with 1.
