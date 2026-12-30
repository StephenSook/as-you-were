#!/usr/bin/env python3
"""anchors.py [<root of the repository>]: does each link to a heading lead to one, and each link to a file to a file?

It reads our own Markdown files, not those of virtax/. A link to a place in a Markdown file, in the same one or in another,
has to name a heading that is there, as GitHub writes its name, or an id that stands in the file. GitHub shows no error for a
dead one: the reader lands at the top of the page. A link to a file, a folder or a picture of this repository has to name one that
is there: until 29 December 2026 only links with a # were looked at, and two dead ones stood on a result page. Links to lines of
code are for jump.py. It ends with 1 when a link is dead, or when it saw fewer links than a floor: then this reading of them is wrong."""
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

FLOOR = 90
FILES = 1500  # Links to a file or a folder. There were 1,951 when this was added.
OURS = 'https://github.com/StephenSook/as-you-were/blob/main/'
FENCE = re.compile(r'^ {0,3}(```+|~~~+)[^\n]*\n.*?(?:^ {0,3}\1[`~]*[ \t]*$|\Z)', re.M | re.S)
COMMENT = re.compile(r'<!--.*?-->', re.S)
SPAN = re.compile(r'(`+)(?!`)(.+?)(?<!`)\1(?!`)', re.S)
LINK = re.compile(r'\]\(\s*<?([^)\s>]+)|^ {0,3}\[[^\]\n]+\]:\s*<?([^\s>]+)|\b(?:href|src|srcset)="([^"]+)"', re.M)
HEADING = re.compile(r'^ {0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$|<h[1-6][^>]*>(.*?)</h[1-6]>', re.M)
ID = re.compile(r'<\w+[^>]*?\b(?:id|name)="([^"]+)"')


def blank(match):
    """Takes text away and leaves its lines, so that a line keeps its number."""
    return re.sub(r'[^\n]', ' ', match[0])


def slug(heading):
    """The name that GitHub gives a heading: its words as they are shown, in small letters, with a hyphen for each space."""
    code = []
    text = SPAN.sub(lambda span: code.append(span[2]) or f'\0{len(code) - 1}\0', COMMENT.sub('', heading.strip()))
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'(?<!\w)(\*{1,3}|_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)', r'\2', text)
    text = re.sub('\0(\\d+)\0', lambda at: code[int(at[1])], text)
    return re.sub(r'[^\w\- ]', '', text.lower()).replace(' ', '-')


def places(text):
    """The names of all places in a Markdown file that a link can lead to."""
    text = FENCE.sub(blank, text)
    found, seen = set(ID.findall(SPAN.sub(blank, COMMENT.sub(blank, text)))), Counter()
    # A comment behind a heading, in the same line, leaves the space before it in the name.
    for heading in HEADING.finditer(COMMENT.sub(lambda one: blank(one) if '\n' in one[0] else one[0], text)):
        name = slug(heading[1] if heading[1] is not None else heading[2])
        found.add(f'{name}-{seen[name]}' if seen[name] else name)
        seen[name] += 1
    return found


def links(text):
    """The line and the target of each link that is not in code or in a comment."""
    text = SPAN.sub(blank, COMMENT.sub(blank, FENCE.sub(blank, text)))
    for link in LINK.finditer(text):
        yield text.count('\n', 0, link.start()) + 1, next(filter(None, link.groups()))


def main(argv, floor=FLOOR, least=FILES):
    os.chdir(argv[0] if argv else Path(__file__).resolve().parents[2])
    out = subprocess.run(['git', '-c', 'core.quotePath=false', 'ls-files', '--cached', '--others', '--exclude-standard', '--', '*.md', ':!virtax'],
                         check=True, capture_output=True).stdout.decode('utf-8')
    files, known, seen, led, bad = [path for path in out.splitlines() if Path(path).is_file()], {}, 0, 0, []
    for path in files:
        for line, target in links(Path(path).read_text(encoding='utf-8')):
            if target.startswith(OURS):
                target = '/' + target[len(OURS):]
            name, sign, place = target.partition('#')
            if re.match(r'[a-z][a-z0-9+.-]*:', name, re.I):
                continue
            name = unquote(name.partition('?')[0])
            to = Path(os.path.normpath(name[1:] if name.startswith('/') else Path(path).parent / name if name else path))
            if not sign:
                led += 1
                if not to.exists():
                    bad.append(f'{path}:{line}: there is no {to.as_posix()}')
                continue
            if to.is_dir():
                to = to / 'README.md'
            if to.suffix != '.md':
                continue
            seen += 1
            if not to.is_file():
                bad.append(f'{path}:{line}: there is no {to.as_posix()} for #{place}')
                continue
            if to not in known:
                known[to] = places(to.read_text(encoding='utf-8'))
            if unquote(place) not in known[to]:
                bad.append(f'{path}:{line}: {to.as_posix()} has no heading #{place}')
    if seen < floor:
        bad.append(f'only {seen} links to a heading seen, and there were {floor}: this check would prove nothing')
    if led < least:
        bad.append(f'only {led} links to a file seen, and there were {least}: this check would prove nothing')
    print(*bad, sep='\n', end='\n' if bad else '')
    print(f'anchors: {seen} links to a heading and {led} to a file in {len(files)} files, {len(bad)} faults')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
