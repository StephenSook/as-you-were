"""What theirs.py says of a small repository in which one test is changed, one is gone and one is ours."""
import contextlib
import importlib.util
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('theirs', Path(__file__).with_name('theirs.py'))
theirs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(theirs)

SAME = '#[test]\nfn stays() {\n    assert!(true);\n}\n'
OLD = ('mod tests {\n    #[tokio::test(flavor = "multi_thread")]\n    // Why.\n    async fn is_changed() {\n'
       '        assert_eq!(1, 1);\n    }\n}\n')


class Theirs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git('init', '-q')
        self.file('virtax/worker/net/src/lib.rs', SAME + OLD)
        self.file('virtax/cli/src/main.rs', '// fn no_test() {}\nfn helper() {}\n')
        self.first = self.commit()
        self.file('docs/VIRTAX-IMPORT.md', f'Import commit: `{self.first}`, as published\n')

    def git(self, *words):
        run = ['git', '-C', str(self.root), '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'core.hooksPath=/dev/null', *words]
        return subprocess.run(run, check=True, capture_output=True, text=True).stdout.strip()

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'x')
        return self.git('rev-parse', 'HEAD')

    def say(self):
        self.commit()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            return theirs.main([], self.root), out.getvalue()

    def test_a_test_that_only_moved_is_unchanged(self):
        self.file('virtax/worker/net/src/lib.rs', OLD)
        self.file('virtax/worker/net/src/more.rs', '    ' + SAME.replace('\n', '\n    '))
        self.assertEqual(self.say(), (0, '\ntheirs: 2 Rust tests of virtax, 2 unchanged, 0 changed, 0 gone; 2 in our tree\n'))

    def test_a_changed_one_is_named_and_ours_is_counted_apart(self):
        self.file('virtax/worker/net/src/lib.rs', SAME + OLD.replace('1, 1', '2, 2') + SAME.replace('stays', 'ours'))
        code, said = self.say()
        self.assertEqual(code, 0)
        self.assertIn('changed: virtax/worker/net/src/lib.rs::is_changed\n', said)
        self.assertIn('1 unchanged, 1 changed, 0 gone; 3 in our tree', said)

    def test_one_that_is_gone_ends_with_1_also_when_another_crate_has_the_name(self):
        self.file('virtax/worker/net/src/lib.rs', OLD)
        self.file('virtax/cli/src/main.rs', SAME)
        code, said = self.say()
        self.assertEqual(code, 1)
        self.assertIn('gone: virtax/worker/net/src/lib.rs::stays\n', said)

    def test_a_shallow_clone_is_told_what_it_lacks(self):
        self.commit()
        with tempfile.TemporaryDirectory() as folder:
            clone = Path(folder) / 'clone'
            self.git('clone', '-q', '--depth', '1', self.root.as_uri(), str(clone))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(theirs.main([], clone), 2)
            self.assertEqual(out.getvalue(), 'theirs: this needs the full history: git fetch --unshallow\n')
            subprocess.run(['git', '-C', str(clone), 'fetch', '-q', '--unshallow'], check=True)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(theirs.main([], clone), 0)
            self.assertIn('theirs: 2 Rust tests of virtax, 2 unchanged', out.getvalue())

    def test_a_commit_that_is_nowhere_is_named(self):
        self.commit()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(theirs.main(['0' * 40], self.root), 2)
        self.assertEqual(out.getvalue(), f"theirs: there is no commit {'0' * 40} here\n")



class Page(unittest.TestCase):
    """The table of docs/TESTS.md of the tests that fail now and then: whose each one is, and that its line is one of that test's file."""

    def test_the_tests_that_fail_now_and_then_are_whose_the_page_says(self):
        page = (theirs.ROOT / 'docs/TESTS.md').read_text(encoding='utf-8')
        section = page.split("\n## Tests that fail now and then on GitHub's runners\n")[1].split('\n## ')[0]
        first = theirs.re.search(r'^Import commit: `([0-9a-f]{40})`', (theirs.ROOT / 'docs/VIRTAX-IMPORT.md').read_text(encoding='utf-8'), theirs.re.M)[1]
        self.assertIn(f'commit `{first[:9]}`', section)
        old, now = theirs.every(theirs.ROOT, first), theirs.every(theirs.ROOT, 'HEAD')
        rows = theirs.re.findall(r"^\| `(\w+)`, \[([\w/.]+):(\d+)\]\(\.\./([^)#]+)#L(\d+)\) \| (virtax's own|Mine)\b.* \|$", section, theirs.re.M)
        self.assertEqual(len(rows), 10)
        for name, shown, line, path, link, whose in rows:
            self.assertTrue(path.endswith(shown) and line == link, path)
            lines = (theirs.ROOT / path).read_text(encoding='utf-8').splitlines()
            self.assertRegex(lines[int(line) - 1], r'assert|unwrap\(\)|pytest\.raises\(', path)
            if path.startswith('virtax/'):
                where = theirs.crate(path), name
                self.assertEqual({text for _, text in old.get(where, [])} == {text for _, text in now[where]}, whose == "virtax's own", name)
            else:
                self.assertTrue(whose == 'Mine' and any(f'{word} {name}(' in one for one in lines for word in ('fn', 'def')), name)
        # The two that the page says run alone are in the list that CI runs one at a time.
        alone = [line.split('\t')[-1].split('::')[-1] for line in (theirs.ROOT / 'tests/ci/alone.txt').read_text(encoding='utf-8').splitlines() if not line.startswith('#')]
        self.assertIn('The first and the fifth run alone since commit', section)
        self.assertIn('The tenth runs alone since commit', section)
        self.assertEqual([number for number, row in enumerate(rows, 1) if row[0] in alone], [1, 5, 10])


if __name__ == '__main__':
    unittest.main()
