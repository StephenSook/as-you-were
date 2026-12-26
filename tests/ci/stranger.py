#!/usr/bin/env python3
"""Type the commands of the front page, in its order, as somebody would who has only the page and a terminal.

Only a command that the list below has word for word reaches the shell. A line of the page that clones the repository is
where a reader can begin, so it is typed in an empty folder of its own.

--list shows the plan. --type FOLDER types it: use a computer that nobody needs. --no-kvm types what a laptop can do.
--from URL COMMIT clones another state, for a try before the release.
"""
import argparse
import os
import pty
import re
import shlex
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import NamedTuple


class Type(NamedTuple):
    seconds: float
    question: str = ''  # what the command may ask. The answer is yes, once it has asked
    laptop_skip: str = ''


CLONE = 'git clone https://github.com/StephenSook/as-you-were.git'
CHECK = CLONE + ' && cd as-you-were && ./try check'
START = CLONE + ' && cd as-you-were && ./try'
SERVER = 'needs x86-64 Linux and KVM'
REPAIR = 'Shall I run it now? [Y/n]'
RULES = {
    'raise status': 'needs a server with raise installed',
    CHECK: Type(900),
    'python3 tests/second-count/count.py --table': Type(120),
    'vx machine back --silent': 'can start a second copy of a running machine',
    'vx run': 'needs a cluster and a machine',
    'vx ssh': 'needs a cluster and a machine',
    'vx host': 'needs a virtax cluster',
    'python3 tests/ci/theirs.py': Type(180),
    START: Type(3600, REPAIR, SERVER),
    './try': 'the text names it again, and the line above it has run it',
    './try plain': Type(1800, REPAIR, SERVER),
    './try forget': Type(120, '', 'needs the Linux test servers'),
}


def commands(page):
    """One shell line per instruction. Keep continuations and repeated examples."""
    fence = pending = ''
    start = first = 0
    shell = comment = False
    for number, line in enumerate(page.splitlines(), 1):
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                if pending:
                    raise ValueError(f'line {start}: unfinished command')
                fence = ''
            elif shell:
                if not pending and (not line.strip() or line.lstrip().startswith('#')):
                    continue
                if not pending:
                    start = number
                pending += line
                if line.endswith('\\'):
                    pending += '\n'
                else:
                    yield start, pending
                    pending = ''
            continue
        # The page carries notes for the people who check the tables.
        if comment:
            _, end, line = line.partition('-->')
            comment = not end
        opening = re.match(r'\s*(`{3,}|~{3,})(.*)', line)
        if opening:
            fence, kind = opening.groups()
            shell = kind.strip() == 'sh'
            first = number
            continue
        for match in re.finditer(r'<!--.*?(?:-->|$)|(`+)([^`]+)\1', line):
            if match[0].startswith('<!--'):
                comment = not match[0].endswith('-->')
                continue
            word = match[2]
            # A bare name such as vx is prose. ./try alone runs a round.
            if word.strip() == './try' or re.match(
                    r'\s*(?:python3?|git|curl|vx|raise|virtax-install|\./\S+|(?:tests|raise|virtax)/\S+)\s', word):
                yield number, word
    if fence:
        raise ValueError(f'line {first}: unclosed fence')


def plan(page, rules, laptop):
    rows = []
    seen = set()
    errors = []
    for number, command in commands(page):
        seen.add(command)
        if command not in rules:
            errors.append(f'line {number}: no rule for {command}')
            continue
        rule = rules[command]
        if laptop and isinstance(rule, Type) and rule.laptop_skip:
            rule = rule.laptop_skip
        rows.append((number, command, rule))
    if not seen:
        errors.append('no commands on the page')
    errors.extend(f'no longer on the page: {name}' for name in rules if name not in seen)
    if errors:
        raise ValueError('\n'.join(errors))
    return rows


def before_release(command, source):
    if not source or not command.startswith(CLONE):
        return command
    address, commit = source
    return (f'git clone --no-checkout -- {shlex.quote(address)} as-you-were'
            f' && git -C as-you-were checkout --detach {commit}' + command[len(CLONE):])


class Terminal:
    """A reader's window. Some commands ask only where there is one. It keeps what was said, and answers what is asked."""

    def __init__(self):
        self.ours, self.theirs = pty.openpty()
        self.said, self.question = b'', b''
        self.changed = threading.Condition()
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            try:
                piece = os.read(self.ours, 65536)
            except OSError:  # so Linux says that the last one has closed it
                return
            if not piece:
                return
            with self.changed:
                self.said += piece
                if self.question and self.question in self.said:
                    self.question = b''
                    os.write(self.ours, b'yes\n')
                self.changed.notify_all()

    def ask(self, question):
        with self.changed:
            self.said, self.question = b'', question.encode()

    def until(self, end):
        """What was said before the word end, or all of it when that word does not come."""
        with self.changed:
            self.changed.wait_for(lambda: end in self.said, 5)
            return self.said.partition(end)[0].decode('utf-8', 'replace').replace('\r\n', '\n')

    def close(self):
        os.close(self.theirs)


def type_one(shell, terminal, command, rule):
    """Its exit code, what went wrong beside that, and what it said."""
    # Braces, unlike a pipe or parentheses, keep a cd in this shell. Only the exit code goes to our side of it.
    end = 'END_' + os.urandom(16).hex()
    terminal.ask(rule.question)
    timed_out = False

    def expire():
        nonlocal timed_out
        timed_out = True
        try:
            os.killpg(shell.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    timer = threading.Timer(rule.seconds, expire)
    timer.start()
    try:
        shell.stdin.write(f'{{\n{command}\n}} <&2 >&2\ncode=$?; echo {end} >&2; echo $code\n'.encode())
        shell.stdin.flush()
        status = shell.stdout.readline()
        code = int(status) if status else shell.wait()
    finally:
        timer.cancel()
        timer.join()
    said = terminal.until(end.encode())
    if timed_out:
        return code, f'timed out after {rule.seconds}s', said
    return code, '' if status else 'shell ended before reporting status', said


def run(rows, folder, source):
    if not any(isinstance(rule, Type) for _, _, rule in rows):
        raise ValueError('nothing to type')
    folder.mkdir(parents=True, exist_ok=True)
    terminal, readers = Terminal(), 0
    with subprocess.Popen(['sh'], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=terminal.theirs, start_new_session=True) as shell:
        for number, command, rule in rows:
            if isinstance(rule, str):
                print(f'line {number}: {command} ({rule})')
                continue
            if command.startswith(CLONE):
                readers += 1
                begin = folder.resolve() / str(readers)
                begin.mkdir()
                type_one(shell, terminal, f'cd {shlex.quote(str(begin))}', Type(5))
            command = before_release(command, source)
            print(f'line {number}: {command}', flush=True)
            code, problem, said = type_one(shell, terminal, command, rule)
            print(f'line {number}: exit {code}', flush=True)
            if code or problem:
                if problem:
                    print(f'line {number}: {problem}')
                print(*said.splitlines()[-40:], sep='\n')
                return 1
    terminal.close()
    return 0


def main(argv, rules=RULES):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--list', action='store_true')
    mode.add_argument('--type', type=Path, metavar='FOLDER')
    here = Path(__file__).resolve().parent
    parser.add_argument('--page', type=Path, default=here.parent.parent / 'README.md')
    parser.add_argument('--no-kvm', action='store_true')
    parser.add_argument('--from', dest='source', nargs=2, metavar=('URL', 'COMMIT'))
    args = parser.parse_args(argv)
    try:
        rows = plan(args.page.read_text(encoding='utf-8'), rules, args.no_kvm)
        if args.source:
            address, commit = args.source
            if not re.fullmatch('[0-9a-fA-F]{40}', commit):
                raise ValueError('--from needs a full commit id')
            if not any(c.startswith(CLONE) and isinstance(r, Type) for _, c, r in rows):
                raise ValueError('--from needs the clone command')
            print(f'*** BEFORE RELEASE: CLONE FROM {address} AT {commit} ***')
        if args.list:
            for number, command, rule in rows:
                print(f'{number}\t{command}\t{"typed" if isinstance(rule, Type) else rule}')
            return 0
        return run(rows, args.type, args.source)
    except (OSError, ValueError) as error:
        print(f'stranger: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
