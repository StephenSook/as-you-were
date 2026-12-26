"""What README.md shows of a session and of the real server is what the raw files say."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
SESSION = ROOT / "results/stock/1-ours/1-panic-clients/psql.txt"
CONTROL = ROOT / "results/stock/1-plain/1-panic-clients"
DOTS = "..."


def parts(readme):
    """The block of the session, cut at the dots: each part a list of lines."""
    blocks = [b for b in re.findall(r"(?ms)^```\n(.*?)^```$", readme) if "postgres=#" in b]
    assert len(blocks) == 1, "README.md shows one session of psql"
    said, now = [], []
    for line in blocks[0].splitlines():
        if line == DOTS:
            said.append(now)
            now = []
        else:
            now.append(line)
    return [*said, now]


def found(readme, session):
    """Whether each part stands in the session as it is, without a gap, and the parts in this order."""
    at = 0
    for part in parts(readme):
        at = next((n + len(part) for n in range(at, len(session)) if session[n:n + len(part)] == part), None)
        if at is None:
            return False
    return True


def test_the_session_is_the_recorded_one():
    session = SESSION.read_text(encoding="utf-8").splitlines()
    assert found(README, session)
    assert not found(README.replace("766", "767", 1), session)
    assert not found(README.replace("11.616  COMMIT", "11.616  ROLLBACK", 1), session)


def test_the_session_is_one_life_with_a_panic_in_it():
    shown = "\n".join(line for part in parts(README) for line in part)
    before = SESSION.read_text(encoding="utf-8").split("Kernel panic")[0]
    who = re.search(r"(\d+) \| +(\d+) \| (\S+ \S+) \|", shown)
    assert "Kernel panic" in shown and shown.index("BEGIN;") < shown.index("Kernel panic") < shown.index("COMMIT;")
    assert re.search(rf"{who[1]} \| +{who[2]} \| {re.escape(who[3])} \|", before), "another process or transaction than before"


def test_with_virtax_alone_the_session_broke_off():
    reasons = json.loads((CONTROL / "verdict.json").read_text(encoding="utf-8"))["reasons"]
    assert {"psql_connection_lost", "postgres_writes_lost"} <= set(reasons)


def test_the_real_server_went_on_and_the_controls_did_not():
    def rows(name):
        text = (ROOT / "results" / name / "again.txt").read_text(encoding="utf-8")
        return [line.split()[:4] for line in text.splitlines() if re.match(r"[rc]-\S+ +(PASS|FAIL) ", line)]

    assert rows("rented-1") == [[f"r-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    assert sorted(rows("rented-controls-1")) == [[name, "FAIL", "FAIL", "no"] for name in ("c-makers", "c-no-capture", "c-no-disk")]
