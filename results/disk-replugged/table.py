# table-fast.py <result.txt>: one line per round of `fast`, read from what the rounds printed.
import re, sys
def old_left(part):
    return re.search(r"own drive, after the plug on worker-3: (?:\S+ end=(\d+) pushed=(\d+|no note.*?) left=(\S+))?", part)
text = open(sys.argv[1], encoding="utf-8").read()
print("round gap  kill  HELD in use  first plug on worker-3        not in the pool  as flushed  as before  zeros/other  2nd reading  record at end")
for part in re.split(r"(?m)^\S+ load \S+: (?=fast )", text)[1:]:
    head = part.split(",")[0].split()
    n, gap, kill = head[1], head[2], head[3]
    if "record at the end" not in part and "removed" not in part:
        print(n, gap, kill, "not finished"); continue
    held = re.search(r"record before the second write: .*?OPEN=(\S+) HELD=(\S+)", part)
    first = re.search(r"the first plug into b, on worker-3, says (\d+): (.{0,46})", part)
    tries = re.search(r"plugged into b after (\d+) tries: (\d+)", part)
    left = re.search(r"own drive, at the kill .*?: \S+ end=(\d+) pushed=(\d+) left=(\d+)", part) or old_left(part)
    reads = [eval(m, {"__builtins__": {}}) for m in re.findall(r"in b: read: (\{.*?\}) first", part)]
    end = re.search(r"record at the end: .*?OPEN=(\S+) HELD=(\S+)", part)
    one = reads[0] if reads else {}
    other = {k: v for k, v in one.items() if k not in ("as flushed", "as the write before")}
    says = "taken at once" if first and first[1] == "0" else f"refused, taken at try {tries[1] if tries else '?'}"
    print(f"{n:>5} {gap:>4} {kill:>4}  {held[2] if held else '?':<11}  {says:<28}  {(left[3] if left and left[3] else 'let go, all there'):>16} {one.get('as flushed', 0):>10} {one.get('as the write before', 0):>10}  {str(other or 0):>11}  {'same' if len(reads) == 2 and reads[0] == reads[1] else str(reads[1:]):<11}  {end[1]+'/'+end[2] if end else '?'}")
