"""sum.py <file of numbers.py>: one line. Per 100,000 runs too, since one server runs longer than the other."""
import json
import pathlib
import sys

file = pathlib.Path(sys.argv[1])
lines = [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []
last = next((line for line in reversed(lines) if "runs" in line), {})
if any(line.get("ready") == "it counts nothing" for line in lines):
    print("runs not counted")
elif not last.get("runs"):
    print("NO COUNT:", [line["tool"] for line in lines if "tool" in line][-3:])
else:
    each = {name: 1e5 * last[name] / last["runs"] for name in ("elsewhere", "shared")}
    print(f"{last['runs']} runs{'' if last.get('ended') == 0 else ' (NOT WHOLE)'}, moved {last['moved']} times, {last['elsewhere']} under the number of "
          f"another real processor ({each['elsewhere']:.2f} in 100,000), {last['shared']} under one that another one held ({each['shared']:.2f})")
