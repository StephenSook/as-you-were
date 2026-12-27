#!/usr/bin/env python3
"""Ask for each public link in watch.txt. Exit 1 for a fault, 2 for a bad list."""
import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit

LIST = Path(__file__).with_name('watch.txt')
PLANT = 'page https://alarm.invalid/ missing'
OEMBED = 'https://www.youtube.com/oembed'
API = 'https://api.github.com/repos/StephenSook/as-you-were/actions/workflows'
WAIT_S, PAUSE_S = 15, 3


def address(url, local):
    parts = urlsplit(url)
    if not parts.hostname or parts.username is not None or parts.port == 0 or '\\' in url:
        raise ValueError('invalid address')
    if parts.scheme != 'https' and not (local and parts.scheme == 'http' and parts.hostname == '127.0.0.1'):
        raise ValueError('expected an HTTPS address')


class Redirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, local):
        self.local = local

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        address(newurl, self.local)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def parse(line, local):
    fields = line.split(None, 2)
    kind = fields[0]
    if kind not in ('page', 'file', 'video', 'state', 'run'):
        raise ValueError('unknown kind')
    if len(fields) != (2 if kind == 'video' else 3):
        raise ValueError('wrong number of fields')
    name = fields[1]
    want = fields[2] if kind != 'video' else ''
    if kind == 'run':
        if not re.fullmatch(r'[\w.-]+\.ya?ml', name):
            raise ValueError('expected a workflow filename')
    else:
        address(name, local)
    if kind == 'file' and not re.fullmatch('[0-9a-fA-F]{64}', want):
        raise ValueError('expected a SHA-256 sum')
    if kind in ('state', 'run'):
        if not re.fullmatch('[0-9]+', want) or int(want) < 1:
            raise ValueError('expected a positive age limit')
        want = int(want) * (3600 if kind == 'run' else 1)
    return kind, name, want


def stamp(value):
    if not isinstance(value, str):
        raise ValueError('missing time')
    then = datetime.fromisoformat(value)
    if then.tzinfo is None:
        raise ValueError('time needs a UTC offset')
    return then


def check_json(kind, data, limit):
    if not isinstance(data, dict):
        raise ValueError('expected a JSON object')
    if kind == 'video':
        title = data.get('title')
        if not isinstance(title, str) or not title.strip():
            raise ValueError('no video title')
        return 'oEmbed has a title'
    if kind == 'state':
        then = stamp(data.get('at_utc'))
    else:
        runs = data.get('workflow_runs')
        if not isinstance(runs, list):
            raise ValueError('missing workflow_runs')
        times = [stamp(r.get('created_at')) for r in runs if isinstance(r, dict) and r.get('event') == 'schedule']
        if not times:
            raise ValueError('no scheduled run')
        then = max(times)
    age = time.time() - then.timestamp()
    if age < 0:
        raise ValueError('time in the future')
    if age > limit:
        raise ValueError(f'too old ({age:.1f}s, limit {limit}s)')
    return f'age {age:.1f}s, limit {limit}s'


def ask(opener, kind, name, want):
    url = name
    if kind == 'video':
        url = OEMBED + '?' + urlencode({'url': name, 'format': 'json'})
    if kind == 'run':
        url = f'{API}/{name}/runs?event=schedule&per_page=10'
    request = urllib.request.Request(url)
    if kind == 'run' and (token := os.getenv('GITHUB_TOKEN')):
        # A redirect, even to another GitHub host, must not carry the job token.
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
    with opener.open(request, timeout=WAIT_S) as answer:
        if answer.status != 200:
            raise ValueError(f'HTTP {answer.status}')
        if kind == 'file':
            digest = hashlib.file_digest(answer, 'sha256').hexdigest()
            if answer.length:
                raise ValueError('incomplete file')
            if digest != want.lower():
                raise ValueError(f'wrong SHA-256 ({digest})')
            return 'SHA-256 matches'
        body = answer.read()
    if kind == 'page':
        if want.encode() not in body:
            raise ValueError(f'missing text {want!r}')
        return f'found {want!r}'
    return check_json(kind, json.loads(body), want)


def probe(opener, item):
    for attempt in range(3):
        if attempt:
            time.sleep(PAUSE_S)
        try:
            return True, ask(opener, *item)
        except urllib.error.HTTPError as error:
            error.close()
            reason = f'HTTP {error.code}'
        except (OSError, http.client.HTTPException) as error:
            reason = f'no answer ({error})'
        except (ValueError, OverflowError, RecursionError) as error:
            reason = str(error)
    return False, ' '.join(reason.splitlines())


def main(args, *, local=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('list', type=Path, default=LIST, nargs='?')
    parser.add_argument('--extra', action='append', default=[])
    parser.add_argument('--plant', action='store_true')
    options = parser.parse_args(args)
    try:
        lines = options.list.read_text(encoding='utf-8-sig').splitlines()
        if not any(line.strip() and not line.lstrip().startswith('#') for line in lines):
            raise ValueError('empty list')
        lines.extend(options.extra)
        if options.plant:
            lines.append(PLANT)
        items = []
        for number, line in enumerate(lines, 1):
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            try:
                items.append(parse(line, local))
            except ValueError as error:
                raise ValueError(f'line {number}: {error}') from error
    except (OSError, ValueError) as error:
        print(f'BAD {options.list}: {error}', file=sys.stderr)
        return 2

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirect(local))
    failed = False
    for item in items:
        good, reason = probe(opener, item)
        print(f'{"good" if good else "BAD"} {item[0]} {item[1]}: {reason}', flush=True)
        if not good:
            failed = True
    return int(failed)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
