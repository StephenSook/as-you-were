# Two hooks, tried on one server

26 December 2026, a virtual server with virtax 0.1.19 and Linux 7.0.0-56-generic of Ubuntu 24.04, made anew by `tests/qemu/server.sh`. Two of its programs were changed: `virtax-worker` was built from the import commit and [`6-machine-notes.patch`](../../docs/hooks/6-machine-notes.patch), `virtax-vmm` from the import commit and [`2-processor-device.patch`](../../docs/hooks/2-processor-device.patch). After that build only tests and a paragraph for virtax's `README.md` were added to the patches.

`tests/hooks/try.sh 1 <folder of the programs> tried.txt`

| File | What |
|---|---|
| `tried.txt` | The run that counts. All that `tests/hooks/inside.sh` looks at was as it has to be. |
| `tried-before.txt` | The run before it, with four checks wrong. They look for the lines of the test's own kernel module in the kernel's log, by a mark that the module did not put there, and by a name of the files that the kernel writes in another way. The module was given the mark, and `inside.sh` the right name. The two programs stayed the same. |

A first run was ended after its part for hook 6, because the computer was needed for something else. All of that part was right. It is not here.

What this does not show:

- A crash. The test's kernel module only holds on to the processors' files and lets them go. It does nothing with them.
- A move to another server, and a machine with more than two processors.
- A capture, a hibernation or a resize of a machine that has a note.
- What either hook costs.
