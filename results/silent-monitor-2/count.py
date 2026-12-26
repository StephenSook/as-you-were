#!/usr/bin/env python3
# Counts the turns from what the test and the programs wrote in each: whether the test passed, how often the worker let the
# disk go, how often the link of the disk ended, and which worker the cluster names as the disk's holder at the end.
#   python3 -I results/silent-monitor-2/count.py > results/silent-monitor-2/count.txt
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMITS = {'before': 'virtax eb9615f39c2d63b7744c29b245071b3c229a45e5', 'repair': 'virtax 27841f519fb2e06db866c7992673eca78fdd8292'}
let_go = {}
for build in COMMITS:
    for takes in (3, 1):
        turns = sorted((HERE / 'turns').glob(f'{build}-*-after-{takes}-s.txt'))
        if len(turns) != 5:
            sys.exit(f'{len(turns)} turns of {build} with {takes} s, not 5')
        rows = []
        for path in turns:
            text = path.read_text(encoding='utf-8')
            verdict, = re.findall(r'^test result: (ok|FAILED)\. (?:1 passed; 0 failed|0 passed; 1 failed);', text, re.M)
            ended, holder = re.findall(r'^SEEN .* links_ended: (\d+), .* held_by: (None|Some\("worker-\d"\)) \}$', text, re.M)[0]
            wrong = re.findall(r'^SEEN .* failed: \[(.*?)\], wrong: \[(.*?)\]', text, re.M)[0]
            rows.append((verdict == 'ok', text.count('no machine here uses this warm volume; it is dropped'), int(ended),
                         holder != 'None', any(wrong)))
        passed, gone, links, held, bad = (sum(bool(row[i]) for row in rows) for i in range(5))
        let_go[build, takes] = gone
        print(f'{build}, the monitor answers after {takes} s: {len(rows)} turns, the test passed in {passed}; the disk was let go in '
              f'{gone}, its link ended in {links}, a holder was named at the end in {held}, a request failed or a block was wrong in {bad}')
for build, commit in COMMITS.items():
    print('FACT ' + json.dumps(dict(id=f'silent-monitor-{build}-let-go', value=let_go[build, 3], unit='of the turns: the disk was let go',
                                    n=5, worst=None, commit=commit, run='the test of results/silent-monitor-2/test.patch')))
