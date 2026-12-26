import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import served  # noqa: E402

PAGES = {'index.html': b'first', '404.html': b'not here', 'evidence/index.html': b'proof', 'data/one.json': b'{}'}
BASE = 'https://example.org/page/'


class Served(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for name, body in PAGES.items():
            (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_bytes(body)
        self.want = served.listed(self.folder)
        self.asked = []
        self.site = {'': b'first', 'evidence/': b'proof', 'data/one.json': b'{}', '404.html': b'not here'}

    def get(self, url):
        self.asked.append(url)
        self.assertTrue(url.startswith(BASE), url)
        body = self.site.get(url[len(BASE):])
        return (200, body) if body is not None else (404, b'not here')

    def test_a_page_as_it_was_built_has_no_fault(self):
        self.assertEqual(served.faults(BASE, self.want, self.get), [])
        self.assertIn(BASE, self.asked)
        self.assertIn(BASE + 'evidence/', self.asked)
        self.assertIn(BASE + served.GONE, self.asked)

    def test_the_address_may_end_without_a_slash(self):
        self.assertEqual(served.faults(BASE.rstrip('/'), self.want, self.get), [])

    def test_an_old_version_is_a_fault(self):
        self.site['evidence/'] = b'proof of yesterday'
        self.assertEqual(served.faults(BASE, self.want, self.get), ['evidence/index.html: other bytes than were built'])

    def test_a_file_that_is_missing_is_a_fault(self):
        del self.site['data/one.json']
        self.assertEqual(served.faults(BASE, self.want, self.get), ['data/one.json: 404'])

    def test_a_page_that_is_not_there_must_not_answer_200(self):
        self.site[served.GONE] = b'first'
        self.assertEqual(served.faults(BASE, self.want, self.get), ['a page that is not there: 200 instead of 404'])

    def test_another_404_page_is_a_fault(self):
        plain = self.get
        found = served.faults(BASE, self.want, lambda url: (404, b'theirs') if url.endswith(served.GONE) else plain(url))
        self.assertEqual(found, ['a page that is not there: another page than our 404.html'])

    def test_no_answer_is_a_fault_and_not_a_crash(self):
        def dead(url):
            raise OSError('refused')
        found = served.faults(BASE, self.want, dead)
        self.assertEqual(len(found), len(PAGES) + 1)

    def test_the_list_has_each_file_and_its_sum(self):
        out = subprocess.run([sys.executable, served.__file__, 'list', str(self.folder), '/page/'], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(len(out.stdout.splitlines()), len(PAGES))
        self.assertIn(hashlib.sha256(b'proof').hexdigest() + '  evidence/index.html', out.stdout.splitlines())

    def test_a_link_out_of_the_folder_of_the_site_stops_it(self):
        page = self.folder / '404.html'
        page.write_text('<a href="/page/">x</a><script src="/page/a.js"></script><a href="//else.org/">y</a>', encoding='utf-8')
        self.assertEqual(served.outside(self.folder, '/page/'), [])
        page.write_text('<a href="/">x</a>', encoding='utf-8')
        self.assertEqual(served.outside(self.folder, '/page/'), ['404.html names /, outside /page/'])
        out = subprocess.run([sys.executable, served.__file__, 'list', str(self.folder), '/page/'], capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout), (1, ''))

    def test_an_empty_folder_and_a_list_without_a_first_page_are_refused(self):
        with tempfile.TemporaryDirectory() as empty:
            out = subprocess.run([sys.executable, served.__file__, 'list', empty, '/page/'], capture_output=True, text=True)
            self.assertEqual((out.returncode, out.stdout), (1, ''))
            some = Path(empty) / 'list.txt'
            some.write_text('00  evidence/index.html\n', encoding='utf-8')
            out = subprocess.run([sys.executable, served.__file__, 'ask', BASE, str(some)], capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn('no index.html', out.stderr)


if __name__ == '__main__':
    unittest.main()
