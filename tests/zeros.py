#!/usr/bin/env python3
"""Print the table for docs/TESTS.md, or compare it with the page."""
import argparse
import json
from pathlib import Path
import sys

FACTS = Path("results/facts.json")
PAGE = Path("docs/TESTS.md")
ROOT = Path(__file__).resolve().parents[1]
BEGIN, END = "<!-- zeros begin -->", "<!-- zeros end -->"

# Choose by the question the round asked, even when the recorded answer was bad.
# Each entry names the failure, the unit of a try and, where one exists, the
# fact that counts the tries. For example, n for lost blocks counts power cuts.
CHECKS = [
    ("age-bad", "connections", "age-connections"),
    ("age-long-waits-elsewhere", "connections", None),
    ("age-not-protected", "looks", "age-looks"),
    ("age-keep-grew", "looks", "age-looks"),
    ("stay-keep-grew", "looks", "stay-looks"),
    ("away-crash-ours-59704e324-missing", "downloads", None),
    ("away-crash-ours-59704e324-reset", "downloads", None),
    ("ours-public-lost", "judged crashes", None),
    ("one-of-three-ours-called-dead", "servers", None),
    ("three-59704e324-one-called-dead", "servers", None),
    ("device-address-after", "devices", None),
    ("cold-without", "starts", None),
    ("place-placed-less", "starts", None),
    ("place-placed-none", "starts", None),
    ("restarts-unprotected", "starts", None),
    ("idle-without-shadow-stacks", "servers", None),
    ("module-struct-pages-wrong", "pages", None),
    ("power-cuts-blocks-lost", "blocks", "power-cuts-blocks-confirmed"),
    ("forgets-blocks-lost", "blocks", "forgets-blocks-confirmed"),
    ("forgets-2-blocks-lost", "blocks", "forgets-2-blocks-confirmed"),
    ("killed-server-runs-failed", "runs", None),
    ("killed-server-ring-runs-failed", "runs", None),
    ("silent-monitor-repair-let-go", "turns", None),
    # Only the build that resumes promises to keep work since the last point.
    *[(f"points-{series}-ours-{what}-gone", "rounds", None)
      for series in ("rounds", "again") for what in ("answers", "writes")],
    # The cut test needs a handover. With a working network refusal is expected.
    *[(f"elsewhere-ours-{build}-cut-{what}", "handovers", None)
      for build in ("00354d0e3", "35828c8be") for what in ("refused", "stayed", "no-start")],
    *[(f"still-{series}-{what}", "instants", None)
      for series in (1, 2) for what in ("idle-differ", "idle-not-whole", "load-differ",
                                       "load-not-whole", "pages-not-told", "pages-while-still")],
    ("traps-at-once-before", "turns", None),
    ("traps-at-once-after", "turns", None),
    ("traps-loose-after-a-crash", "rounds", None),
]


def result(name, fact, text):
    source, line = fact["source_line"].rsplit(":", 1)
    folder = Path(source).parts[1]
    if folder == "metal":
        folder += "/age" if name.startswith("age-") else "/long-stay"
    page = f"results/{folder}/README.md"
    if (ROOT / page).is_file():
        return f"[{folder}](../{page})"
    if (ROOT / source).is_file():
        return f"[{folder}](../{source}#L{line})"
    # Some copies lack the network recordings. Link to the entry we can read.
    line = text[:text.index(json.dumps(name))].count("\n") + 1
    return f"[{folder} (fact only)](../results/facts.json#L{line})"


def table(text):
    facts = json.loads(text)
    rows = ["| Fact | Value | Tries | Unit of a try | Results |", "|---|---:|---:|---|---|"]
    for name, unit, count in CHECKS:
        fact = facts[name]
        tries = facts[count]["value"] if count else fact["n"]
        names = f"{name}, {count}" if count else name
        rows.append(f'| `{name}` | {fact["value"]} | {tries} | {unit} | {result(name, fact, text)} <!-- fact: {names} --> |')
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = table(FACTS.read_text(encoding="utf-8"))
    if not args.check:
        print(expected)
        return
    lines = PAGE.read_text(encoding="utf-8").splitlines()
    if lines.count(BEGIN) != 1 or lines.count(END) != 1 or lines.index(BEGIN) >= lines.index(END):
        sys.exit("docs/TESTS.md needs one zeros begin and one zeros end, in order")
    if lines[lines.index(BEGIN) + 1:lines.index(END)] != expected.splitlines():
        sys.exit("docs/TESTS.md differs from the table printed by python3 tests/zeros.py")


if __name__ == "__main__":
    main()
