"""What anchors.py says of small repositories with a dead link, and which names it gives to headings."""
import contextlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('anchors', Path(__file__).with_name('anchors.py'))
anchors = importlib.util.module_from_spec(spec)
spec.loader.exec_module(anchors)

GOOD = """# The page

[one](#two-words) [two](docs/OTHER.md#a-b--c-with-code) [three](docs/#read-me) <a href="#by-hand">four</a> [five](https://github.com/StephenSook/as-you-were/blob/main/docs/OTHER.md#twice-1)

[six](docs/OTHER.md) [seven](docs/) ![eight](docs/a%20b.svg) <img src="docs/a%20b.svg"> [nine](https://example.org/gone)

## Two words
<a id="by-hand"></a>
"""
OTHER = """# A `B` & [C](x.md), with **code**

## Twice

```sh
# Not a heading
```

## Twice
"""


class Anchors(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.root = Path(folder.name)
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True)
        for name, text in (('README.md', GOOD), ('docs/OTHER.md', OTHER), ('docs/README.md', '# Read me\n'), ('docs/x.md', 'C\n'), ('docs/a b.svg', '<svg/>\n'), ('virtax/README.md', '[dead](#nowhere)\n')):
            self.file(name, text)

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')

    def say(self, floor=5, least=5):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = anchors.main([str(self.root)], floor, least)
        return code, out.getvalue()

    def test_links_that_lead_to_a_heading(self):
        self.assertEqual(self.say(), (0, 'anchors: 5 links to a heading and 5 to a file in 4 files, 0 faults\n'))

    def test_a_dead_one_is_named_with_its_line(self):
        for old, new, said in (
                ('#two-words)', '#two-word)', 'README.md:3: README.md has no heading #two-word'),
                ('#a-b--c-with-code', '#a-b-c-with-code', 'README.md:3: docs/OTHER.md has no heading #a-b-c-with-code'),
                ('docs/#read-me', 'docs/#readme', 'README.md:3: docs/README.md has no heading #readme'),
                ('"#by-hand"', '"#by-foot"', 'README.md:3: README.md has no heading #by-foot'),
                ('#twice-1', '#twice-2', 'README.md:3: docs/OTHER.md has no heading #twice-2'),
                ('docs/OTHER.md#a', 'docs/GONE.md#a', 'README.md:3: there is no docs/GONE.md for #a-b--c-with-code')):
            with self.subTest(new=new):
                self.assertEqual(GOOD.count(old), 1)
                self.file('README.md', GOOD.replace(old, new))
                self.assertEqual(self.say(), (1, f'{said}\nanchors: 5 links to a heading and 5 to a file in 4 files, 1 faults\n'))

    def test_a_link_to_a_file_that_is_not_there_is_named_with_its_line(self):
        for old, new, said in (
                ('[six](docs/OTHER.md)', '[six](docs/GONE.md)', 'README.md:5: there is no docs/GONE.md'),
                ('[seven](docs/)', '[seven](papers/)', 'README.md:5: there is no papers'),
                ('![eight](docs/a%20b.svg)', '![eight](docs/a.svg)', 'README.md:5: there is no docs/a.svg'),
                ('src="docs/a%20b.svg"', 'src="docs/b.svg"', 'README.md:5: there is no docs/b.svg')):
            with self.subTest(new=new):
                self.assertEqual(GOOD.count(old), 1)
                self.file('README.md', GOOD.replace(old, new))
                self.assertEqual(self.say(), (1, f'{said}\nanchors: 5 links to a heading and 5 to a file in 4 files, 1 faults\n'))

    def test_a_heading_that_changes_makes_its_links_dead(self):
        self.file('docs/OTHER.md', OTHER.replace('## Twice\n\n```', '## Once\n\n```'))
        self.assertEqual(self.say()[0], 1)

    def test_what_is_in_code_or_in_a_comment_is_no_link_and_no_heading(self):
        self.file('README.md', GOOD + '\n`[a](#dead)` <!-- [b](#dead) -->\n\n```\n[c](#dead)\n```\n')
        self.assertEqual(self.say()[0], 0)
        self.assertNotIn('not-a-heading', anchors.places(OTHER))

    def test_too_few_links_are_a_fault(self):
        code, said = self.say(6)
        self.assertEqual(code, 1)
        self.assertIn('only 5 links to a heading seen, and there were 6', said)
        code, said = self.say(least=6)
        self.assertEqual(code, 1)
        self.assertIn('only 5 links to a file seen, and there were 6', said)

    def test_the_names_are_those_of_github(self):
        # Read out of GitHub's own pages of this repository on 28 December 2026.
        for heading, name in (('Where `raise status` says yes and should say no', 'where-raise-status-says-yes-and-should-say-no'),
                              ("The dead Linux' memory, and the clocks", 'the-dead-linux-memory-and-the-clocks'),
                              ('Builds, `/keep` and the start of the server', 'builds-keep-and-the-start-of-the-server'),
                              ('What `./try forget` leaves', 'what-try-forget-leaves'),
                              ('The release, de53afe1b208', 'the-release-de53afe1b208'),
                              ('Three servers crash at once <!-- why -->', 'three-servers-crash-at-once-')):
            self.assertEqual(anchors.places(f'## {heading}\n'), {name})


if __name__ == '__main__':
    unittest.main()
