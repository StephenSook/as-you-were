These models check who may restart a machine when another server takes over, and whether servers can lose an agreed change. That takeover is not part of this tree: here a machine goes on in its own server.

| Open | What makes a search fail |
| --- | --- |
| [Doors.tla](Doors.tla) | Two owners can run the machine at once, or its memory and disk come from different saves. |
| [OneWay2.tla](OneWay2.tla) | A new leader loses an agreed log entry. |
| [check.sh](check.sh) | A search times out or its state count differs from [pins.txt](pins.txt). |
| [twins.sh](twins.sh) | The checker cannot show how a deliberate fault breaks the expected rule. |

Other files set search limits and record which faults the models miss.

Run `bash models/parts.sh check` from the repository root. Bash checks for missed or repeated searches without starting Java.

GitHub's [parts job](../.github/workflows/models.yml) runs this check. `page` checks published counts. `search` runs the models and `long` runs on request. See [saved reports](results/) and [what the searches cover](../docs/MODELS.md).
