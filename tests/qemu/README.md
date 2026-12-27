These tests crash a virtual server and check whether a machine keeps answering on the same connection.

| Open | What makes the check fail |
| --- | --- |
| [try.py](try.py) | The machine survives on plain virtax or loses its connection on our build. |
| [server.sh](server.sh) | The console misses the requested panic or reports a different panic. |
| [install.sh](install.sh) | Removal fails to restore the original boot settings. |
| [test_loading.py](test_loading.py) | [image.sh](image.sh) accepts a damaged package or loses a partial download. |

Other files build releases, set up clusters and test recovery with little free space.

Run `python3 -B tests/qemu/test_loading.py` from the repository root with Bash and curl. It uses a local web server. Virtual servers need x86-64 Linux and KVM.

GitHub runs this and selected `test_try.py` cases in [text](../../.github/workflows/ci.yml). `witness (root)` runs the other Python test files. [try](../../.github/workflows/try.yml) records the crash run.

Compare [plain virtax](../../results/plain-1) and [saved GitHub runs](../../results/github-ours).
