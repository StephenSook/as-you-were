These tests check whether virtax can delay a machine's stop and pass its processors to a device.

| Open | What makes the test fail |
| --- | --- |
| [apply.sh](apply.sh) | A patch does not fit the imported virtax source. |
| [try.sh](try.sh) | The patched programs fail the checks on a fresh QEMU server. |
| [inside.sh](inside.sh) | A machine stops while its note still asks the worker to wait, or starts with a refused processor. |

[processors.c](processors.c) supplies a test device that can refuse a processor.

From the repository root, run `bash tests/hooks/apply.sh` with Git. It needs the import commit named in `docs/VIRTAX-IMPORT.md` and the patches in `docs/hooks/`. It tests the patches separately in a temporary Git index without building virtax.

No GitHub job runs these tests. The [server results](../../results/two-hooks) show the patches in use.
