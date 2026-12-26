These tests check whether a second Linux can mount the server's mirrored drives after a crash.

| Open | What makes the test fail |
| --- | --- |
| [run.sh](run.sh) | The second Linux cannot mount the root file system or starts copying between drives too soon. |
| [guest.sh](guest.sh) | A file saved before the panic changes, or a new file fails its checksum. |
| [legs.py](legs.py) | The drives still differ after Linux tries to make them match. |

[plug.py](plug.py) connects the drives late to test a slow start.

For one mirror layout, set `program` to the path of the built `raise-next`. Run `bash tests/raid/run.sh "$program" raid1-1.2` from the repository root. Use the full tree, KVM and a readable Linux kernel with matching drivers. See [required Ubuntu tools](run.sh#L5-L6). Root access is optional.

The script prints failures and saves logs if `KEEP` names a folder. No GitHub job runs it.
