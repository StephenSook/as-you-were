#!/usr/bin/env python3
# Does a public address serve the files that were built, byte for byte?
#   served.py list <folder> <base> prints the SHA-256 and the path of each file in it. It stops when a page names
#                                  something on the same host outside <base>, the folder that the site has there
#   served.py ask <address> <list> gets each of them from the address, without a login, and compares
# A page is asked at the address that a link has: evidence/index.html at evidence/.
# At the end it asks for a page that is not there. The answer has to be 404 with our own page for it.
import hashlib
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

GONE = 'no-such-page/at-all'
# GitHub shows a new version after some seconds, now and then after minutes.
TRIES, PAUSE_S, WAIT_S = 20, 15, 30


def listed(folder):
    files = sorted(p for p in Path(folder).rglob('*') if p.is_file())
    return [(hashlib.sha256(p.read_bytes()).hexdigest(), p.relative_to(folder).as_posix()) for p in files]


def outside(folder, base):
    found = []
    for page in sorted(Path(folder).rglob('*.html')):
        for name in re.findall(r'(?:href|src|srcset)=["\'](/[^"\']*)', page.read_text(encoding='utf-8')):
            if not name.startswith('//') and not name.startswith(base):
                found.append(f'{page.relative_to(folder).as_posix()} names {name}, outside {base}')
    return found


def address(base, path):
    return base.rstrip('/') + '/' + (path[:-len('index.html')] if path.split('/')[-1] == 'index.html' else path)


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=WAIT_S) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def faults(base, want, get=fetch):
    found = []
    for digest, path in want:
        url = address(base, path)
        try:
            status, body = get(url)
        except OSError as error:
            found.append(f'{path}: no answer ({error})')
            continue
        if status != 200:
            found.append(f'{path}: {status}')
        elif hashlib.sha256(body).hexdigest() != digest:
            found.append(f'{path}: other bytes than were built')
    own = [digest for digest, path in want if path == '404.html']
    if own:
        try:
            status, body = get(base.rstrip('/') + '/' + GONE)
            if status != 404:
                found.append(f'a page that is not there: {status} instead of 404')
            elif hashlib.sha256(body).hexdigest() != own[0]:
                found.append('a page that is not there: another page than our 404.html')
        except OSError as error:
            found.append(f'a page that is not there: no answer ({error})')
    return found


def read(name):
    want = [tuple(line.split('  ', 1)) for line in Path(name).read_text(encoding='utf-8').splitlines()]
    if not any(path == 'index.html' for _, path in want):
        sys.exit(f'served: {name} names no index.html, so the check would prove nothing')
    return want


def main(args):
    if len(args) == 3 and args[0] == 'list':
        files, wrong = listed(args[1]), outside(args[1], args[2])
        if not files:
            sys.exit(f'served: no file in {args[1]}')
        if wrong:
            sys.exit('\n'.join(f'served: {one}' for one in wrong))
        for digest, path in files:
            print(f'{digest}  {path}')
        return 0
    if len(args) == 3 and args[0] == 'ask':
        base, want = args[1], read(args[2])
        if not base.startswith('https://'):
            sys.exit(f'served: "{base}" is no https address')
        for turn in range(TRIES):
            found = faults(base, want)
            if not found:
                print(f'served: {len(want)} files at {base}, each as it was built, and our own page for one that is not there')
                return 0
            if turn < TRIES - 1:
                time.sleep(PAUSE_S)
        for fault in found:
            print(f'served: {fault}')
        return 1
    sys.exit('usage: served.py list <folder> <base> | served.py ask <address> <list>')


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
