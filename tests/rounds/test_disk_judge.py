# SPDX-License-Identifier: Apache-2.0
"""What the judge of the disk rounds takes for shown, and what it does not."""
from pathlib import Path
import re
import subprocess
import sys

import pytest

import disk_judge

HERE = Path(__file__).resolve().parent
PLAN = ['server,worker,attach,write:0:2000:1,panic',
        'server,attach,check:0:2000:1,write:2000:3000:1,panic',
        'server,attach,check:0:3000:1']
PANIC = 'planting a panic of this Linux now\n[    2.1] Kernel panic - not syncing: sysrq triggered crash\n'
LIVES = ['DID server\nDID worker\nDID attach\nFLUSHED blocks=2000\nDID write:0:2000:1\n' + PANIC,
         'DID server\nDID attach\nCHECK blocks=2000 lost=0\nDID check:0:2000:1\nFLUSHED blocks=1000\n'
         'DID write:2000:3000:1\n' + PANIC,
         'DID server\nDID attach\nCHECK blocks=3000 lost=0\nDID check:0:3000:1\nLIFE ended\n']
SHORT_BEFORE = 'REFUSED FailedPrecondition: layer l is not as a machine was told: its log ends after 1990 batches, and 2000 were answered\n'
SHORT = SHORT_BEFORE[:-1] + (": 10 are missing. The pool has 0. Nothing was deleted: all that this server's drive has of it "
                             "is in '/data/layers/l'. This build does not open the disk here again\n")
NOTHING_LEFT = SHORT.replace("all that this server's drive has of it is in '/data/layers/l'",
                             "this server's drive has nothing of it")
SHORT_IN_THE_POOL = SHORT.replace('The pool has 0', 'That is what the pool has')
SHORT_AND_NO_POOL = SHORT.replace('The pool has 0', 'How many the pool has could not be read: the pool does not answer')


def verdict(*lives, scenario='grown', plan=PLAN):
    counts, said = disk_judge.judge(scenario, plan, list(lives))
    return said


def test_a_round_whose_lives_said_all_that_was_due():
    assert verdict(*LIVES) == 'nothing lost'
    assert verdict(*(life.replace('\n', '\r\n') for life in LIVES)) == 'nothing lost'


@pytest.mark.parametrize('last', [
    'NOT STARTED the pool is not there\nLIFE ended\n',
    'DID server\nNOT SERVED Unavailable: the volume cannot be served now\nLIFE ended\n',
    'DID server\nDID attach\nLIFE ended\n',
    'DID server\nDID attach\nCHECK blocks=2000 lost=0\nDID check:0:2000:1\nLIFE ended\n',
    'DID server\nDID attach\nCHECK blocks=3000 lost=0\nDID check:0:3000:1\nLIFE failed\n',
    'DID server\nDID attach\nCHECK blocks=3000 lost=0\nDID check:0:3000:1\n',
    '',
])
def test_what_the_last_life_did_not_do_is_not_made_up_by_the_one_before(last):
    assert verdict(*LIVES[:2], last).startswith('NOT SHOWN: life 3')


def test_a_life_that_did_not_come_to_its_crash():
    assert verdict(LIVES[0], LIVES[1].replace('Kernel panic', ''), LIVES[2]).startswith('NOT SHOWN: life 2, panic')
    assert verdict(*LIVES[:2]) == 'NOT SHOWN: life 3 did not run'


@pytest.mark.parametrize('short', [SHORT, SHORT_BEFORE])
def test_blocks_that_are_lost_count_whatever_comes_after(short):
    lost = LIVES[1].replace('lost=0', 'lost=7')
    assert verdict(LIVES[0], lost, LIVES[2]) == 'LOST'
    assert verdict(LIVES[0], lost, '') == 'LOST'
    assert verdict(*LIVES[:2], 'DID server\n' + short + 'LIFE ended\n') == 'LOST, 10 batches of its log'


@pytest.mark.parametrize('said, expected', [
    ('SETTLE open=9 unanswered=0 twice=0\nCHECK blocks=40 lost=0\nDID settle\nLIFE ended\n', 'nothing lost'),
    ('SETTLE open=9 unanswered=0 twice=0\nCHECK blocks=40 lost=1\nDID settle\nLIFE ended\n', 'LOST'),
    ('SETTLE open=9 unanswered=2 twice=2\nDID settle\nLIFE ended\n', 'LOST'),
    ('SETTLE open=9 unanswered=0 twice=-1\nDID settle\nLIFE ended\n', 'LOST'),
    ('SETTLE open=9 unanswered=0 twice=0\nDID settle\nLIFE ended\n', 'NOT SHOWN: life 1, settle: DID settle'),
    ('SETTLE open=9 unanswered=0 twice=0\nCHECK blocks=0 lost=0\nDID settle\nLIFE ended\n',
     'NOT SHOWN: life 1, settle: CHECK blocks=0 lost=0'),
    ('CHECK blocks=40 lost=0\nDID settle\nLIFE ended\n', 'NOT SHOWN: life 1, settle: CHECK blocks=40 lost=0'),
])
def test_open_requests_are_counted_or_nothing_is_shown(said, expected):
    assert verdict('DID server\nDID attach-again\n' + said, plan=['server,attach-again,settle']) == expected


@pytest.mark.parametrize('short', [SHORT, SHORT_BEFORE, NOTHING_LEFT, SHORT_IN_THE_POOL, SHORT_AND_NO_POOL])
def test_a_refusal_is_good_only_where_it_must_come_and_with_its_own_words(short):
    plan = [PLAN[0], 'short-log,server,attach,check:0:2000:1']
    cut = 'CUT /data/log at 409600\nDID short-log\nDID server\n'

    def last(said):
        return verdict(LIVES[0], cut + said + 'LIFE ended\n', scenario='short-log', plan=plan)

    assert last(short) == 'refused, as it must be'
    assert last('NOT SERVED Unavailable: the volume cannot be served now\n').startswith('NOT SHOWN: life 2')
    assert last('') == 'NOT SHOWN: life 2, attach: LIFE ended'
    assert last('DID attach\nCHECK blocks=2000 lost=8\nDID check:0:2000:1\n') == 'SERVED, and must not be'
    # One that comes after the machine was served is none.
    assert last('DID attach\n' + short) == 'LOST, 10 batches of its log'
    # One whose numbers do not agree with each other says nothing.
    for one, other in ('after 1990', 'after 2000'), ('after 1990', 'after 2001'), (': 10 are', ': 11 are'), (': 10 are', ': 0 are'):
        if one in short:
            assert last(short.replace(one, other)).startswith('NOT SHOWN: life 2, attach'), other


@pytest.mark.parametrize('scenario', ['short-log', 'no-log'])
def test_a_good_refusal_does_not_make_good_what_was_lost_before_it(scenario):
    plan = [*PLAN[:2], f'{scenario},server,attach,check:0:3000:1']
    cut = 'CUT /data/log at 409600\n' if scenario == 'short-log' else ''
    last = f'{cut}DID {scenario}\nDID server\n{SHORT}LIFE ended\n'
    assert verdict(*LIVES[:2], last, scenario=scenario, plan=plan) == 'refused, as it must be'
    assert verdict(LIVES[0], LIVES[1].replace('lost=0', 'lost=7'), last, scenario=scenario, plan=plan) == 'LOST'


@pytest.mark.parametrize('scenario, is_', [
    ('no-pool', '/data/pool is not there'),
    ('short-pool', '/data/pool has 536870912 bytes of 1073741824'),
    ('other-pool', '/data/pool is another file'),
])
def test_a_pool_that_is_not_what_it_was(scenario, is_):
    plan = [PLAN[0], f'{scenario},server,attach,check:0:2000:1']
    said = ("NOT STARTED the pool volume scratch is not what it was when this server last served its disks: {}. "
            'Nothing was made or changed there: mount its drive or put it back, and start again\nLIFE ended\n')
    assert verdict(LIVES[0], f'DID {scenario}\n' + said.format(is_), scenario=scenario, plan=plan) == 'refused, as it must be'
    assert verdict(LIVES[0], f'DID {scenario}\n' + said.format('it is gone'), scenario=scenario, plan=plan).startswith('NOT SHOWN')


def test_a_log_that_is_not_on_the_drive_is_the_whole_disk():
    last = 'DID server\n{}NOT SERVED Unavailable: the volume cannot be served now\nLIFE ended\n'
    warned = 'WARNED message=a volume cannot be served volume=round cause=reading layer round-live locally: failed to fill whole buffer\n'
    assert verdict(*LIVES[:2], last.format(warned)) == 'LOST, the whole disk'
    assert verdict(*LIVES[:2], last.format('')).startswith('NOT SHOWN')


def test_a_cut_is_judged_by_what_was_confirmed_before_it():
    plan = ['server,worker,attach,pace:500', 'power,server,worker,attach,check:0:CONFIRMED:1']
    first = 'DID server\nDID worker\nDID attach\nPACED\nCONFIRMED 90.\nCONFIRMED 180.\nCONFIRMED 27'
    second = 'DID power\nDID server\nDID worker\nDID attach\nCHECK blocks={0} lost=0\nDID check:0:{0}:1\nLIFE ended\n'
    cut = '\nCUT after 5 s\n'
    assert verdict(first + cut, second.format(180), plan=plan) == 'nothing lost'
    assert verdict(first + cut, second.format(90), plan=plan).startswith('NOT SHOWN: life 2, check:0:180:1')
    # What the shell says of the QEMU it killed can stand on the last line. The dot is that number's end.
    killed = '\nCONFIRMED 180.tests/rounds/disk.sh: line 264: 17 Killed timeout 300 qemu-system-x86_64'
    joined = first.replace('\nCONFIRMED 180.\nCONFIRMED 27', killed) + cut
    assert verdict(joined, second.format(180), plan=plan) == 'nothing lost'
    # And the last of them can be the one that is gone.
    for life in first + cut, joined:
        assert verdict(life, second.format(180).replace('lost=0', 'lost=1'), plan=plan) == 'LOST'
    assert verdict(first, second.format(180), plan=plan).startswith('NOT SHOWN: life 1, pace')
    assert verdict('DID server\nDID worker\nDID attach\nPACED' + cut, second.format(0), plan=plan) == \
        'NOT SHOWN: life 1 confirmed nothing'


def test_a_cut_on_a_drive_that_forgets_says_what_the_drive_forgot():
    plan = ['server,worker,attach,pace:500', 'power,server,worker,attach,check:0:CONFIRMED:1']
    first = 'DID server\nDID worker\nDID attach\nPACED\nCONFIRMED 90.\nCUT after 5 s\n'
    second = 'DID power\nDID server\nDID worker\nDID attach\nCHECK blocks=90 lost={}\nDID check:0:90:1\nLIFE ended\n'
    gone = 'DRIVE data unflushed=16 kept=0 kept-older=0\nDRIVE pool unflushed=0 kept=0 kept-older=0\n'
    some = gone.replace('kept=0 kept-older=0', 'kept=3 kept-older=1 share=0.31')
    for drive, said in ('forget-', gone), ('some-7-', some):
        assert verdict(first + said, second.format(0), scenario=drive + 'cut-5-500', plan=plan) == 'nothing lost'
        assert verdict(first + said, second.format(1), scenario=drive + 'cut-5-500', plan=plan) == 'LOST'
        for less in '', said.split('\n')[0] + '\n':
            assert verdict(first + less, second.format(0), scenario=drive + 'cut-5-500', plan=plan).startswith('NOT SHOWN: life 1')
        told = [plan[0], 'own-end,' + plan[1]]
        assert verdict(first + said, second.format(1), scenario=drive + 'cut-5-500-own-end', plan=told) == 'LOST'
    assert disk_judge.is_control('forget-cut-5-500-plain') and not disk_judge.is_control('forget-cut-5-500')


@pytest.mark.parametrize('scenario, flushed, newest, older, good', [
    ('probe', 2048, 2048, 0, True), ('probe', 2048, 0, 0, False),
    ('forget-probe', 2048, 0, 0, True), ('forget-probe', 2048, 1, 0, False), ('forget-probe', 2047, 0, 0, False),
    ('keep-probe', 2048, 2048, 0, True), ('keep-probe', 2048, 2047, 0, False),
    ('some-7-probe', 2048, 900, 800, True), ('some-7-probe', 2048, 2048, 0, False), ('some-7-probe', 2048, 0, 0, False),
])
def test_a_drive_is_what_it_is_said_to_be(scenario, flushed, newest, older, good):
    first = 'PROBE wrote flushed=2048 unflushed=2048 cache=write back\nPACED\nCUT after 1 s\n'
    if scenario != 'probe':
        first += f'DRIVE data unflushed=2048 kept={newest} kept-older={older}\nDRIVE pool unflushed=0 kept=0 kept-older=0\n'
    second = f'PROBE read flushed={flushed} unflushed={newest} older={older}\nLIFE ended\n'
    said = verdict(first, second, scenario=scenario, plan=['probe:write', 'probe:read'])
    assert (said in disk_judge.GOOD) == good
    assert said.startswith('NOT SHOWN: life 2') != good


def test_a_life_with_ordinary_memory_in_place_of_the_kept_disk_is_judged_like_the_others():
    plan = [PLAN[0], 'unprotected,plain-start,server,worker,attach,check:0:2000:1,panic']
    last = 'DID plain-start\nDID server\nDID worker\n'
    served = 'DID attach\nCHECK blocks=2000 lost={}\nDID check:0:2000:1\n'
    crash = 'planting a panic of this Linux now\nKernel panic - not syncing: sysrq triggered crash\n'
    plan.append('plain-start,server,worker,attach,check:0:2000:1')
    second = last + served.format(0) + crash
    assert verdict(LIVES[0], second, last + served.format(0) + 'LIFE ended\n', plan=plan) == 'nothing lost'
    assert verdict(LIVES[0], second, last + served.format(3) + 'LIFE ended\n', plan=plan) == 'LOST'
    two_ends = 'REFUSED FailedPrecondition: ends after 3 and after 9 in the pool, and nothing tells which end is the true one'
    assert verdict(LIVES[0], second, last + two_ends + '\nLIFE ended\n', plan=plan).startswith('REFUSED, and must not be')


def test_a_virtual_server_that_died_by_itself_shows_nothing():
    died = 'init[1]: segfault at 0 ip 0 sp 0 error 46\n'
    assert verdict(LIVES[0], died, LIVES[2]) == 'INVALID'
    assert verdict(*LIVES[:2], LIVES[2] + died) == 'INVALID'
    # Nor what comes after it.
    assert verdict(LIVES[0], died + LIVES[1].replace('lost=0', 'lost=7'), LIVES[2]) == 'INVALID'
    assert verdict(LIVES[0], died, LIVES[2].replace('lost=0', 'lost=7')) == 'INVALID'


@pytest.mark.parametrize('second, third', [
    (LIVES[1].replace('lost=0', 'lost=7'), 'segfault at 0 ip 0 sp 0 error 46\n'),
    (LIVES[1].replace('lost=0', 'lost=7') + 'segfault at 0 ip 0 sp 0 error 46\n', LIVES[2]),
    ('DID server\n' + SHORT + 'segfault at 0 ip 0 sp 0 error 46\n', LIVES[2]),
])
def test_what_was_lost_before_a_virtual_server_died_by_itself_stays_lost(tmp_path, second, third):
    assert verdict(LIVES[0], second, third).startswith('LOST')
    assert not a_run(tmp_path, ('grown', [LIVES[0], second, third]), ('grown', LIVES))


def a_run(folder, *rounds, broken='nothing'):
    (folder / 'meta').write_text(f'broken by {broken}\n')
    for number, (scenario, lives) in enumerate(rounds, 1):
        path = folder / f'{number}-{scenario}'
        path.mkdir()
        (path / 'lives').write_text('\n'.join(PLAN) + '\n')
        for name, life in enumerate(lives, 1):
            (path / str(name)).write_text(life)
    return disk_judge.run(folder)[1]


@pytest.mark.parametrize('broken, last, holds', [
    ('nothing', LIVES[2], True),
    ('nothing', '', False),
    ('nothing', LIVES[2].replace('lost=0', 'lost=1'), False),
    # A control that measured nothing has shown nothing.
    ('cached-writes', LIVES[2].replace('lost=0', 'lost=1'), True),
    ('cached-writes', LIVES[2], False),
    ('cached-writes', '', False),
    ('cached-writes', 'NOT STARTED the pool is not there\nLIFE ended\n', False),
    ('cached-writes', 'segfault at 0 ip 0 sp 0 error 46\n', False),
])
def test_a_run_and_a_control(tmp_path, broken, last, holds):
    assert a_run(tmp_path, ('grown', [*LIVES[:2], last]), broken=broken) == holds


@pytest.mark.parametrize('broken, why, holds', [
    ('answer-once', 'layer l is not as a machine was told: how much of it was answered is not known: its mark is missing', True),
    ('unprotected-cached', 'ends after 3 and after 9 in the pool, and nothing tells which end is the true one', True),
    ('unprotected-cached', 'server w2 has it open', False),
    ('unflushed', 'ends after 3 and after 9 in the pool, and nothing tells which end is the true one', True),
    # Another refusal does not come from what was broken.
    ('answer-once', 'server w2 has it open', False),
    ('cached-writes', 'layer l is not as a machine was told: how much of it was answered is not known: its mark is missing', False),
    ('nothing', 'layer l is not as a machine was told: how much of it was answered is not known: its mark is missing', False),
])
def test_a_disk_that_is_refused_and_must_be_served(tmp_path, broken, why, holds):
    last = f'DID server\nREFUSED FailedPrecondition: {why}\nLIFE ended\n'
    assert verdict(*LIVES[:2], last) == f'REFUSED, and must not be: {why}'
    assert a_run(tmp_path, ('grown', [*LIVES[:2], last]), broken=broken) == holds


def test_each_kind_of_a_run_has_to_show_its_own(tmp_path):
    lost = [*LIVES[:2], LIVES[2].replace('lost=0', 'lost=1')]
    assert not a_run(tmp_path, ('grown', lost), ('back', LIVES), broken='cached-writes')


@pytest.mark.parametrize('said', ['NOT STARTED the pool is not there', 'REFUSED FailedPrecondition: server w2 has it open'])
def test_one_round_that_went_wrong_does_not_speak_for_one_that_showed_nothing(tmp_path, said):
    lost = [*LIVES[:2], LIVES[2].replace('lost=0', 'lost=1')]
    other = [*LIVES[:2], f'DID server\n{said}\nLIFE ended\n']
    assert not a_run(tmp_path, ('grown', lost), ('grown', other), broken='cached-writes')


def test_a_run_of_nothing_shows_nothing(tmp_path):
    assert not a_run(tmp_path)


RECORDED = sorted(path.parent for path in (HERE.parents[1] / 'results').glob('disk-*/**/verdicts'))
# One round of each gave no result: its test program had no answer in time, or asked too early.
INCOMPLETE = ('not-kept-1-to-3', 'unchanged-1-to-2', 'disk-control-unprotected-cached')
# What is broken there cannot be seen on a drive that loses nothing. That is what the run was for.
BLIND = ('no-flush-old-drive',)


def test_there_are_recorded_runs():
    assert len(RECORDED) > 5


@pytest.mark.parametrize('folder', RECORDED, ids=lambda path: path.name)
def test_a_recorded_run_is_judged_as_it_was(folder):
    lines, holds = disk_judge.run(folder)
    assert lines == (folder / 'verdicts').read_text().splitlines()
    assert holds == (folder.name not in INCOMPLETE + BLIND)


def test_the_power_cuts_are_counted_from_what_the_servers_wrote():
    folder = HERE.parents[1] / 'results' / 'disk-power'
    done = subprocess.run([sys.executable, '-I', str(folder / 'count.py')], capture_output=True, text=True, check=True)
    assert done.stdout.splitlines() == (folder / 'count.txt').read_text().splitlines()
    ordered = [line.split() for name in ('orders.txt', 'orders-unchanged.txt')
               for line in (folder / name).read_text().splitlines()
               if re.match(r'(row-\d|not-kept|unchanged) +\d+ +cut-', line)]
    played = [[row, number, path.name.split('-', 1)[1]] for row, folders in (
        ('row-1', ['row-1']), ('row-2', ['row-2']), ('not-kept', ['not-kept-1-to-3', 'not-kept-4-to-12']),
        ('unchanged', ['unchanged-1-to-2', 'unchanged-3']))
        for number, path in enumerate((path for each in folders for path in sorted(
            (path for path in (folder / each).iterdir() if path.is_dir()),
            key=lambda path: int(path.name.split('-')[0]))), 1)]
    assert [[row, int(number), order] for row, number, order in ordered] == played


def test_the_judge_says_of_the_power_cuts_what_it_said_before_it_was_repaired():
    folder = HERE.parents[1] / 'results' / 'disk-power'
    then, now = ([f'{path.parent.name} {line}' for path in sorted(folder.glob('*/verdicts-as-played'))
                  for line in path.with_name(name).read_text().splitlines() if re.match(r'\d+ cut-', line)]
                 for name in ('verdicts-as-played', 'verdicts'))
    assert len(then) == len(now) == 72
    assert [(one[:23], other[-12:]) for one, other in zip(then, now) if one != other] == [
        ('row-1 29 cut-20-500: bl', 'nothing lost')]


@pytest.mark.parametrize('patch', sorted((HERE / 'disk-broken').glob('*.patch')), ids=lambda path: path.stem)
def test_what_a_control_breaks_is_still_there(patch):
    """A patch that does not fit the code any more stops its round before the first crash."""
    done = subprocess.run(['patch', '--dry-run', '--fuzz=0', '-p2', '-d', str(HERE.parents[1] / 'virtax'), '-i', str(patch)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
