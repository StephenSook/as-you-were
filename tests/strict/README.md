These tests check that a machine holds replies until a gate opens, then releases them in order. The gate is not finished: no worker closes it yet ([HOLD.md](../../docs/HOLD.md)).

| Open | What makes the test fail |
| --- | --- |
| [hold.py](hold.py) | A reply leaves while the gate is closed, or replies arrive out of order. |
| [hold.sh](hold.sh) | The monitor changes a memory page without listing it. |
| [minute.sh](minute.sh) | A reply is lost or repeated when only saves open the gate. |
| [still.py](still.py) | Memory changes while the machine should stand still for a save. |

Other files measure delays and test connections.

Use a disposable server number for `n`. The test replaces its disk. Set `folder` to the [monitor build](hold.sh#L25-L32) and `out` to a new folder for `steps.txt`. From the repository root on Linux with KVM, Python and jq, run `bash tests/strict/hold.sh run "$n" "$folder" "$out"`.

GitHub's [rust job](../../.github/workflows/ci.yml) checks [save-cost](save-cost/). No job runs the gate test.
