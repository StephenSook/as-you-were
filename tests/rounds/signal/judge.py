"""judge.py <folder>...: did the machine see the question of the crash by itself, or only when the next one came?

The first line of a round says it:
  SEEN BY ITSELF     the machine took it in 10 seconds or more before the first question after the crash
  ONLY WITH THE NEXT it lay there until another packet came: nobody had told the machine of it
  NEVER SEEN         questions after the crash were answered, and it was not among those that had come in
  NO ANSWER          nothing answered after the crash
  NO ROUND           the server did not crash at the place, or not with this question
THEN SILENT is added when the machine answered after the crash and then left the last 10 questions or more without an answer.
Exit code: 0 all were seen by themselves and went on, 1 one was not or did not, 2 one is no round.
"""
import json
import re
import sys
from pathlib import Path

FAR = 10.0  # seconds of the machine's clock. signal.sh waits for longer than that before it asks again
SILENT = 10  # questions without an answer at the end, one each second
PAUSE = 1.0  # seconds. A crash takes a machine longer than that, and nothing else takes a quiet one that long


def judge(folder):
    folder = Path(folder)
    rows = [json.loads(line) for line in (folder / "asked.jsonl").read_text().splitlines()]
    crash = int((folder / "question.txt").read_text())
    console = (folder / "console.txt").read_text(errors="replace")
    stood = re.search(r'planted: processor \d+ has a machine\'s at "([^"]*)"', console)
    answers = [row["answer"] for row in rows if "answer" in row]
    early = [said for said in answers if said["q"] < crash]
    late = [said for said in answers if said["q"] > crash]
    if not stood:
        return "NO ROUND", "the server did not crash with a program at the place"
    if not early:
        return "NO ROUND", "no answer before the crash"
    if not late:
        return "NO ANSWER", f"{sum('asked' in row for row in rows)} questions in all"
    if any(said["boot"] != early[0]["boot"] for said in late):
        return "NO ANSWER", "another start of the machine answers"
    length, end = late[0]["longest"]
    if length < PAUSE:
        return "NO ROUND", f"the machine never stood still for longer than {length:.3f} s, so no crash was under it"
    if any(said["q"] == crash and said["now"] < end - length / 2 for said in answers):
        return "NO ROUND", "the question of the crash was answered before it, so something else was at the place"
    asked, heard = max(row.get("asked", 0) for row in rows), max(said["q"] for said in late)
    then = ", THEN SILENT" if asked - heard >= SILENT else ""
    went = f"the last answer is to {heard} of {asked}"
    came = {int(number): at for said in answers for number, at in said["came"].items()}
    after = min(at for number, at in came.items() if number > crash)
    if crash not in came:
        return "NEVER SEEN" + then, f"{len(late)} answers after the crash; {went}"
    before = after - came[crash]
    return (("SEEN BY ITSELF" if before >= FAR else "ONLY WITH THE NEXT") + then,
            f"{before:.3f} s before the next one; {went}; the machine's longest pause {length:.3f} s, over {came[crash] - end:+.3f} s before it came")


if __name__ == "__main__":
    codes = []
    for name in sys.argv[1:]:
        word, why = judge(name)
        print(f"{Path(name).name}|{word}|{why}")
        codes.append({"SEEN BY ITSELF": 0, "NO ROUND": 2}.get(word, 1))
    sys.exit(max(codes, default=2))
