import hashlib
import io
import json
import sys
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import call, patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).parent))
import watch  # noqa: E402

NOW = 1800000000
FILE = bytes(range(256)) * 2048
SUM = hashlib.sha256(FILE).hexdigest()
VIDEO = 'https://www.youtube.com/watch?v=abc&start=2'


def stamp(age):
    return datetime.fromtimestamp(NOW - age, timezone.utc).isoformat().replace('+00:00', 'Z')


def run(age, event='schedule'):
    return {'event': event, 'created_at': stamp(age), 'updated_at': stamp(1)}


class Reply(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.calls.append((self.path, self.headers.get('Authorization')))
        result = self.server.replies[0]
        if len(self.server.replies) > 1:
            self.server.replies.pop(0)
        if result == 'slow':
            self.server.hold.wait(60)
            return
        if result is None:
            return
        status, body, headers = result if isinstance(result, tuple) else (200, result, {})
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass  # The client can abandon a response. Tests check what it read.


class Watch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Reply)
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
        thread = threading.Thread(target=cls.server.serve_forever, args=(0.01,))
        thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'list'
        self.page = f'page {self.base}/ As You Were'
        self.file = f'file {self.base}/asset {SUM.upper()}'
        self.video = f'video {VIDEO}'
        self.state = f'state {self.base}/status 60'
        self.run_line = 'run watch.yml 3'
        self.calls = self.server.calls = []
        self.server.hold = threading.Event()
        self.addCleanup(self.server.hold.set)
        self.enterContext(patch.multiple(watch, API=self.base, OEMBED=self.base + '/oembed', WAIT_S=30))
        self.env = self.enterContext(patch.object(watch, 'os'))
        self.env.getenv.return_value = None
        self.clock = self.enterContext(patch.object(watch, 'time'))
        self.clock.time.return_value = NOW

    def check(self, lines, replies, status, *args, local=True):
        self.calls.clear()
        self.clock.reset_mock()
        self.server.replies = list(replies)
        self.path.write_text(lines, encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        offline = patch.object(watch.urllib.request, 'build_opener', side_effect=AssertionError('accepted invalid list'))
        with redirect_stdout(out), redirect_stderr(err), (offline if status == 2 else nullcontext()):
            code = watch.main([str(self.path), *args], local=local)
        self.assertEqual(code, status, out.getvalue() + err.getvalue())
        if status == 2:
            self.assertFalse(self.calls)
            self.assertIn('BAD', err.getvalue())
            return err.getvalue()
        self.assertEqual(err.getvalue(), '')
        return out.getvalue().splitlines()

    def bad(self, line, reply, why):
        result = self.check(line, [reply], 1)
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0].startswith('BAD '))
        self.assertIn(why, result[0])
        # The program may give up before the server has written down the last question.
        end = time.monotonic() + 30
        while len(self.calls) < 3 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.clock.sleep.call_args_list, [call(3), call(3)])

    def test_all_five_in_order_at_the_age_limits(self):
        lines = ['# links', '', self.page, self.file, self.video, self.state]
        replies = [b'<h1>As You Were</h1>', FILE, {'title': 'A film'}, {'at_utc': stamp(60)},
                   {'workflow_runs': [run(12000), run(10800), run(13000)]}]
        out = self.check('\n'.join(lines), replies, 0, '--extra', self.run_line)
        self.assertEqual([s.split()[:2] for s in out], [['good', k] for k in 'page file video state run'.split()])
        self.assertTrue(all(': ' in s for s in out))
        self.assertEqual(len(self.calls), 5)
        self.clock.sleep.assert_not_called()
        video, runs = (urlsplit(self.calls[i][0]) for i in (2, 4))
        self.assertEqual(video.path, '/oembed')
        self.assertEqual(parse_qs(video.query), {'url': [VIDEO], 'format': ['json']})
        self.assertEqual(runs.path, '/watch.yml/runs')
        self.assertEqual(parse_qs(runs.query)['event'], ['schedule'])
        self.assertEqual([auth for _, auth in self.calls], [None] * 5)

    def test_job_header_only_on_the_first_api_request(self):
        self.env.getenv.return_value = 'dummy'
        replies = [(302, b'', {'Location': self.base + '/next'}), {'workflow_runs': [run(1)]}, b'As You Were']
        self.check(self.run_line + '\n' + self.page, replies, 0)
        self.env.getenv.assert_called_once_with('GITHUB_TOKEN')
        self.assertEqual([auth for _, auth in self.calls], ['Bearer dummy', None, None])

    def test_wrong_content_and_incomplete_file(self):
        self.bad(self.page, b'Please sign in or prove you are human', 'missing text')
        self.bad(self.file, FILE[:-1] + b'x', 'wrong SHA-256')
        self.bad(self.file, (200, FILE, {'Content-Length': str(len(FILE) + 1)}), 'incomplete')
        for title in (None, '   ', 1):
            self.bad(self.video, {'title': title}, 'title')
        self.bad(self.state, {'at_utc': stamp(61)}, 'too old')
        self.bad(self.state, {'at_utc': stamp(-1)}, 'future')
        self.bad(self.state, {'at_utc': stamp(1)[:-1]}, 'offset')
        self.bad(self.state, {}, 'missing time')
        self.bad(self.run_line, {'workflow_runs': [run(1, 'workflow_dispatch'), run(10801)]}, 'too old')
        self.bad(self.run_line, {'workflow_runs': []}, 'no scheduled run')
        self.bad(self.run_line, {}, 'workflow_runs')
        for line in (self.video, self.state, self.run_line):
            self.bad(line, [], 'JSON object')
            self.bad(line, b'<html>login</html>', 'Expecting value')

    def test_each_service_can_be_slow_or_give_no_answer(self):
        for line in (self.page, self.file, self.video, self.state, self.run_line):
            with self.subTest(line=line):
                with patch.object(watch, 'WAIT_S', 0.3):
                    self.bad(line, 'slow', 'timed out')
                self.bad(line, None, 'no answer')
                self.bad(line, (404, b'', {}), 'HTTP 404')
                self.bad(line, (206, b'', {}), 'HTTP 206')

    def test_last_reason_and_later_success_do_not_hide_a_fault(self):
        replies = [None, b'other', (503, b'', {}), None, b'other', b'As You Were']
        out = self.check(self.page + '\n' + self.page, replies, 1)
        self.assertEqual(len(out), 2)
        self.assertTrue(out[0].startswith('BAD ') and out[0].endswith('HTTP 503'))
        self.assertTrue(out[1].startswith('good ') and 'found' in out[1])
        self.assertEqual(len(self.calls), 6)

    def test_plant_adds_one_failure(self):
        with patch.object(watch, 'PLANT', f'page {self.base}/missing missing'):
            out = self.check(self.page, [b'As You Were', (404, b'', {})], 1, '--plant')
        self.assertEqual([s.split()[0] for s in out], ['good', 'BAD'])
        self.assertEqual([p for p, _ in self.calls], ['/'] + ['/missing'] * 3)

    def test_refuse_bad_lists_before_asking(self):
        for line in ('', ' \n# only a comment'):
            self.check(line, [], 2, '--extra', self.page)
        for line in ('wrong https://example.org x', 'page https://a', 'page https:///path x',
                     'page https://user@host/ x', 'page https://a:0 x', 'page https://bad:port x',
                     'page https://a\\b x', 'file https://a abc', 'file https://a ' + 'z' * 64,
                     'video http://localhost/watch', 'video https://a extra', 'state https://a -1',
                     'state https://a 0', 'run a.yml 1.2', 'run ../a.yml 1', 'run a 3'):
            with self.subTest(line=line):
                self.assertIn('line 2', self.check(self.page + '\n' + line, [], 2))
        self.check(self.page, [], 2, local=False)
        self.bad(self.page, (302, b'', {'Location': 'http://localhost/'}), 'HTTPS')


class Public(unittest.TestCase):
    def test_public_destinations_and_list(self):
        self.assertEqual(watch.API, 'https://api.github.com/repos/StephenSook/as-you-were/actions/workflows')
        self.assertEqual(watch.OEMBED, 'https://www.youtube.com/oembed')
        self.assertEqual(urlsplit(watch.PLANT.split()[1]).hostname, 'alarm.invalid')
        self.assertEqual(watch.LIST.read_text().splitlines()[:2],
                         ['page https://github.com/StephenSook/as-you-were As You Were',
                          'page https://stephensook.github.io/as-you-were/ As You Were'])


if __name__ == '__main__':
    unittest.main()
