#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Judges the rounds of disk.sh by what each life said, line for line.

  disk_judge.py ROUND      one round: its name, what was counted, and what that means
  disk_judge.py FOLDER     every round in a folder, and whether the whole run shows what it has to

A round is a folder with "lives", the steps of each life, and what the lives said in 1, 2 and so on.
"""
from collections import Counter, deque
from pathlib import Path
import re
import sys

COUNTS = ('blocks', 'lost', 'unanswered', 'twice')
HEADS = ('DID ', 'FLUSHED ', 'CHECK ', 'SETTLE ', 'FORGOTTEN ', 'PACED', 'CONFIRMED ', 'CUT ', 'NOT STARTED ',
         'DRIVE ', 'PROBE ', 'NOT SERVED ', 'REFUSED ', 'planting a panic of this Linux ', 'LIFE ')
# A virtual server that died by itself, seen on this kind of host, says nothing about the disk.
DIED = re.compile(r'segfault at .* error (44|46)|exitcode=0x0000008b')
CHANGED = r"NOT STARTED .* is not what it was when this server last served its disks: .*"
# In the rounds of before it ended there.
SHORT = (r'REFUSED .*: its log ends after (\d+) batches, and (\d+) were answered'
         r'(?:: (\d+) are missing\. '
         r'(?:That is what the pool has|The pool has \d+|How many the pool has could not be read: .*)'
         r"\. Nothing was deleted: (?:all that this server's drive has of it is in '.*'"
         r"|this server's drive has nothing of it)\. "
         r'This build does not open the disk here again)?')
# The server's own drive does not have what the disk's log says that it has.
UNREAD = re.compile(r'^WARNED .* cause=reading layer \S+ locally: ', re.M)
# The words of the refusal that such a round has to end in.
REFUSALS = {
    'elsewhere': r'REFUSED .*: server w2 has it open',
    'short-log': SHORT,
    'no-log': SHORT,
    'no-pool': CHANGED + r' is not there\..*',
    'short-pool': CHANGED + r' has \d+ bytes of \d+\..*',
    'other-pool': CHANGED + r' is another file\..*',
}
PROBED = 'the drive is what it is said to be'
GOOD = ('nothing lost', 'refused, as it must be', PROBED)
WRONG = ('LOST', 'SERVED')
# A control whose fault another check of the server finds: it refuses the disk in these words, where
# the disk would be served.
FOUND = {
    'answer-once': 'its mark is missing',
    'unprotected-cached': 'nothing tells which end is the true one',
    'unflushed': 'nothing tells which end is the true one',
}


# The drives that a scenario runs on, before its name. Those of drive.py have a word there.
DRIVE = re.compile(r'(?:(forget|keep|some)(?:(?<=some)-\d+)?-)?(.+)')
# How many sectors of 512 bytes probe writes, once with a flush, and twice elsewhere without.
SECTORS = 2048
# What such a drive has of the second kind after the power cut: the newest content, and the one before it.
KEEPS = {
    None: lambda newest, older: newest == SECTORS,
    'keep': lambda newest, older: newest == SECTORS,
    'forget': lambda newest, older: newest == older == 0,
    'some': lambda newest, older: newest and older and newest + older < SECTORS,
}


class Stuck(Exception):
    """A life said something else than was due, or nothing."""


class Life:
    def __init__(self, text, drive=None):
        self.text, self.drive = text, drive
        said = (line.rstrip('\r') for line in text.split('\n'))
        self.lines = deque(line for line in said if line.startswith(HEADS))

    def says(self, due):
        line = self.lines.popleft() if self.lines else ''
        found = re.fullmatch(due, line)
        if not found:
            raise Stuck(line)
        return [int(number) for number in found.groups()]

    def power_goes(self):
        self.says(r'CUT after \d+ s')
        for which in ('data', 'pool') if self.drive else ():
            self.says(rf'DRIVE {which} unflushed=\d+ kept=\d+ kept-older=\d+(?: share=[\d.]+)?')

    def does(self, step, counts):
        """Takes what a step says, and adds what it counted."""
        name, *numbers = step.split(':')
        if name in ('plain', 'unprotected', 'own-end'):
            return
        if name in ('panic', 'storm'):
            when = 'now' if name == 'panic' else f'after {numbers[0]} confirmed writes'
            self.says('planting a panic of this Linux ' + when)
            if not re.search('Kernel panic.*sysrq', self.text):
                raise Stuck('no panic')
            return
        if name == 'pace':
            self.says('PACED')
            while self.lines and self.lines[0].startswith('CONFIRMED '):
                self.lines.popleft()
            self.power_goes()
            return
        if name == 'probe' and numbers == ['write']:
            self.says(f'PROBE wrote flushed={SECTORS} unflushed={SECTORS} cache=write back')
            self.says('PACED')
            self.power_goes()
            return
        if name == 'probe':
            flushed, newest, older = self.says(r'PROBE read flushed=(\d+) unflushed=(\d+) older=(\d+)')
            if flushed != SECTORS or not KEEPS[self.drive](newest, older):
                raise Stuck(f'not such a drive: flushed={flushed} unflushed={newest} older={older}')
            return
        if name == 'write':
            self.says(f'FLUSHED blocks={int(numbers[1]) - int(numbers[0])}')
        elif name == 'check':
            blocks = int(numbers[1]) - int(numbers[0])
            lost, = self.says(rf'CHECK blocks={blocks} lost=(\d+)')
            counts.update(blocks=blocks, lost=lost)
        elif name == 'settle':
            unanswered, twice = self.says(r'SETTLE open=\d+ unanswered=(\d+) twice=(-?\d+)')
            counts.update(unanswered=unanswered, twice=abs(twice))
            # What it holds is not asked of a disk that still owes an answer.
            if not unanswered and not twice:
                blocks, lost = self.says(r'CHECK blocks=([1-9]\d*) lost=(\d+)')
                counts.update(blocks=blocks, lost=lost)
        elif name == 'forget-open':
            self.says(r'FORGOTTEN open=\d+')
        elif name == 'short-log':
            self.says(r'CUT \S+ at \d+')
        elif name == 'cut-off':
            self.says('CUT OFF .+')
        self.says('DID ' + re.escape(step))


def confirmed(text):
    """How many blocks were said to be written before the power was cut. The last number can be torn: one
    that is whole has its dot, as disk.sh reads it too."""
    return max((int(found) for found in re.findall(r'^CONFIRMED (\d+)\.', text, re.M)), default=0)


def short_by(said):
    """How many batches a refusal says that a log lacks: none, unless its numbers agree with each other."""
    found = re.fullmatch(SHORT, said)
    if not found:
        return 0
    lacks = int(found[2]) - int(found[1])
    return lacks if lacks > 0 and int(found[3] or lacks) == lacks else 0


def went_missing(counts):
    return counts['lost'] or counts['unanswered'] or counts['twice']


def judge(scenario, plan, texts):
    """What a round counted, and what that means. Of one whose virtual server died by itself only what had
    gone wrong before that counts."""
    for number, text in enumerate(texts):
        if died := DIED.search(text):
            counts, said = judge_lives(scenario, plan, [*texts[:number], text[:died.start()]])
            return (counts, said) if said.startswith(WRONG) else (Counter(), 'INVALID')
    return judge_lives(scenario, plan, texts)


def judge_lives(scenario, plan, texts):
    drive, scenario = DRIVE.fullmatch(scenario).groups()
    counts, wanted, blocks = Counter(), REFUSALS.get(scenario), 0
    if not plan:
        return counts, 'NOT SHOWN: no life was planned'
    for number, steps in enumerate(plan, 1):
        if number > len(texts):
            return counts, 'LOST' if went_missing(counts) else f'NOT SHOWN: life {number} did not run'
        life, last = Life(texts[number - 1], drive), number == len(plan)
        served = False
        for step in steps.replace('CONFIRMED', str(blocks)).split(',') + ['the end'] * last:
            try:
                if step == 'the end':
                    life.says('LIFE ended')
                else:
                    life.does(step, counts)
            except Stuck as stuck:
                said, short = str(stuck), short_by(str(stuck))
                # What an earlier check found lost stays lost, however good the refusal after it is.
                if went_missing(counts):
                    return counts, 'LOST'
                if last and wanted and not served and re.fullmatch(wanted, said) and (short or wanted != SHORT):
                    return counts, 'refused, as it must be'
                if short:
                    return counts, f'LOST, {short} batches of its log'
                if said.startswith('NOT SERVED ') and UNREAD.search(life.text):
                    return counts, 'LOST, the whole disk'
                if served and last and wanted:
                    return counts, 'SERVED, and must not be'
                refused = re.fullmatch(r'REFUSED \w+: (.*)', said)
                if refused and not wanted:
                    return counts, f'REFUSED, and must not be: {refused[1]}'
                return counts, f'NOT SHOWN: life {number}, {step}: {said or "nothing more was said"}'
            served |= step.startswith('attach')
        if 'pace:' in steps:
            blocks = confirmed(life.text)
            if not blocks:
                return counts, f'NOT SHOWN: life {number} confirmed nothing'
        if last and wanted:
            return counts, 'SERVED, and must not be'
    if went_missing(counts):
        return counts, 'LOST'
    if scenario == 'probe':
        return counts, PROBED
    if not counts['blocks']:
        return counts, 'NOT SHOWN: no block was read'
    return counts, 'nothing lost'


def is_control(scenario):
    """In these the list of open requests is thrown away, or the storage server keeps nothing."""
    return DRIVE.fullmatch(scenario)[2] == 'storm-used-index' or scenario.endswith('-plain')


def read(folder):
    """A round's scenario, and what is said of it."""
    scenario = folder.name.split('-', 1)[1]
    plan = (folder / 'lives').read_text().splitlines()
    files = [folder / str(number) for number in range(1, len(plan) + 1)]
    texts = [file.read_text(errors='replace') for file in files if file.exists()]
    counts, verdict = judge(scenario, plan, texts)
    said = ' '.join(f'{name}={counts[name]}' for name in COUNTS)
    return scenario, verdict, f'{folder.name.replace("-", " ", 1)}: {said}: {verdict}'


def run(folder):
    """The lines of a run, and whether it shows what it has to."""
    broken = re.search('^broken by (.*)$', (folder / 'meta').read_text(), re.M)[1]
    rounds = sorted((path for path in folder.iterdir() if re.match(r'\d+-', path.name)),
                    key=lambda path: int(path.name.split('-')[0]))
    said = [read(path) for path in rounds]
    lines = [line for _, _, line in said]
    valid = [(scenario, verdict) for scenario, verdict, _ in said if verdict != 'INVALID']
    if len(valid) < len(said):
        lines.append(f'{len(said) - len(valid)} of {len(said)} rounds are INVALID: the virtual server died by itself')
    # Each scenario has to be seen once at least.
    holds = bool(said) and {scenario for scenario, _ in valid} == {scenario for scenario, _, _ in said}
    controls = [each for each in valid if broken != 'nothing' or is_control(each[0])]
    others = [each for each in valid if broken == 'nothing' and not is_control(each[0])]
    if controls:
        # Not in each crash, as chance has a say, but in one of each kind.
        def went_wrong(verdict):
            found = verdict.startswith('REFUSED') and broken in FOUND and FOUND[broken] in verdict
            return verdict.startswith(WRONG) or found

        wrong = [scenario for scenario, verdict in controls if went_wrong(verdict)]
        lines.append(f'a control{"" if broken == "nothing" else ", broken by " + broken}: '
                     f'something went wrong in {len(wrong)} of {len(controls)} rounds')
        holds &= {scenario for scenario, _ in controls} == set(wrong)
        holds &= not any(verdict.startswith(('NOT SHOWN', 'REFUSED')) and not went_wrong(verdict)
                         for _, verdict in controls)
    if others:
        good = sum(verdict in GOOD for _, verdict in others)
        lines.append(f'nothing went wrong in {good} of {len(others)} rounds')
        holds &= good == len(others)
    return lines, holds


def main(folder):
    if (folder / 'lives').exists():
        print(read(folder)[2])
        return 0
    lines, holds = run(folder)
    print('\n'.join(lines))
    return 0 if holds else 1


if __name__ == '__main__':
    sys.exit(main(Path(sys.argv[1])))
