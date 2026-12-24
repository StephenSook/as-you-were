#!/usr/bin/env python3
"""<command> | record.py <file>   passes on what the command says and keeps it with the moment of each line, in the form of
                               asciinema (asciicast 2). So a run can be watched again: asciinema play <file>"""
import json
import sys
import time

if len(sys.argv) != 2:
    sys.exit(__doc__)
sys.stdin.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.reconfigure(encoding="utf-8")
with open(sys.argv[1], "x", encoding="utf-8", newline="\n", buffering=1) as out:
    out.write(json.dumps({"version": 2, "width": 160, "height": 48, "timestamp": int(time.time())}) + "\n")
    began = time.monotonic()
    for line in sys.stdin:
        out.write(json.dumps([round(time.monotonic() - began, 3), "o", line.replace("\n", "\r\n")], ensure_ascii=False) + "\n")
        print(line, end="", flush=True)
