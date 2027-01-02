"""A small front page, and what happens when a stranger follows it. At the end the real pages."""
import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('stranger', Path(__file__).with_name('stranger.py'))
stranger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stranger)
Type = stranger.Type


class Stranger(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.page = Path(folder.name) / 'README.md'
        self.work = self.page.parent / 'empty'

    def say(self, page, rules, *options):
        self.page.write_text(page, encoding='utf-8')
        args = ['--page', str(self.page), *options]
        if '--list' not in options:
            args.extend(['--type', str(self.work)])
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            return stranger.main(args, rules), out.getvalue()

    def test_what_to_type_and_what_to_leave_alone(self):
        page = """See `file.py`, `vx`, `raise` and `kvm_exit`.
Run [`./try check`](more), then `python3 count.py`.
```text
`git hidden`
```
```sh
# a comment

cd here
echo "two  spaces"
```
See `raise status`, `vx ssh` and `curl example.org`.
Again, `./try check`.
<!-- Ignore `git hidden` here. -->
<!--
`curl hidden`
-->
"""
        rules = {name: Type(5) for name in ('./try check', 'python3 count.py', 'cd here', 'echo "two  spaces"')}
        rules.update({'raise status': 'server', 'vx ssh': 'machine', 'curl example.org': 'network'})
        self.assertEqual(self.say(page, rules, '--list'), (0, (
            'README.md line 2\t./try check\ttyped\nREADME.md line 2\tpython3 count.py\ttyped\n'
            'README.md line 9\tcd here\ttyped\n'
            'README.md line 10\techo "two  spaces"\ttyped\nREADME.md line 12\traise status\tserver\n'
            'README.md line 12\tvx ssh\tmachine\nREADME.md line 12\tcurl example.org\tnetwork\n'
            'README.md line 13\t./try check\tthe same as README.md line 2\n')))

    def test_no_unknown_command_even_after_a_good_one(self):
        for command in ('git status', 'python count.py', './try next', 'python3 count.py --new'):
            with self.subTest(command=command):
                page = f'```sh\necho first\n```\nRun `{command}`.\n'
                code, said = self.say(page, {'echo first': Type(5)})
                self.assertEqual(code, 1)
                self.assertIn(f'line 4: no rule for {command}', said)
                self.assertFalse(self.work.exists())

    def test_unlisted_shell_line(self):
        code, said = self.say('```sh\necho ok\nfalse\n```', {'echo ok': Type(5)}, '--list')
        self.assertEqual(code, 1)
        self.assertIn('line 3: no rule for false', said)

    def test_a_continuation_is_one_command(self):
        command = 'echo one \\\n  two'
        page = f'```sh\n{command}\n```'
        self.assertEqual(self.say(page, {command: Type(5)}, '--list'), (0, f'README.md line 2\t{command}\ttyped\n'))

    def test_old_rules_fail_too(self):
        for rule in (Type(5), 'needs a server'):
            code, said = self.say('Run `git status`.', {'git status': Type(5), 'gone': rule}, '--list')
            self.assertEqual(code, 1)
            self.assertIn('on none of these pages: gone', said)

    def test_no_commands(self):
        self.assertEqual(self.say('See `README.md`.', {}, '--list'), (1, 'stranger: no commands on README.md\n'))

    def test_nothing_left_to_type(self):
        code, said = self.say('Run `./try`.', {'./try': Type(5, '', 'KVM')}, '--no-kvm')
        self.assertEqual(code, 1)
        self.assertIn('nothing to type', said)

    def test_one_shell_and_a_yes_where_the_question_comes(self):
        first = 'mkdir sub && cd sub && word=done'
        ask = 'test -t 0 && printf "Shall I? [Y/n] " && read -r reply && test "$reply" = yes'
        last = 'echo "$word" > result'
        page = f'```sh\n{first}\n{ask}\n{last}\n```'
        code, said = self.say(page, {first: Type(5), ask: Type(5, 'Shall I?'), last: Type(5)})
        self.assertEqual(code, 0, said)
        self.assertEqual((self.work / 'sub/result').read_text(), 'done\n')
        self.assertIn(f'README.md line 3: {ask}\nREADME.md line 3: exit 0', said)

    def test_a_question_that_the_list_does_not_name_gets_no_answer(self):
        ask = 'printf "Delete all? " && read -r reply && echo "$reply" > result'
        code, said = self.say(f'```sh\n{ask}\n```', {ask: Type(1, 'Shall I?')})
        self.assertEqual(code, 1)
        self.assertIn('line 2: timed out after 1s\nDelete all?', said)
        self.assertFalse((self.work / 'result').exists())

    def test_the_question_of_try_is_the_one_in_the_list(self):
        source = (Path(stranger.__file__).parents[1] / 'qemu/try.py').read_text(encoding='utf-8')
        self.assertEqual(source.count(' input('), 1)
        self.assertIn(f'input("{stranger.REPAIR} ")', source)

    def test_a_command_that_has_to_end_with_one_is_red_when_it_ends_well(self):
        page = '```sh\n(exit 1)\n```'
        for ends, wanted in ((1, 0), (0, 1), (2, 1)):
            code, said = self.say(page, {'(exit 1)': Type(5, code=ends)})
            self.assertEqual((code, said.splitlines()[1]), (wanted, 'README.md line 2: exit 1'))

    def test_failure_stops_at_the_first_and_shows_its_last_forty_lines(self):
        first = 'echo previous'
        fail = 'for i in ' + ' '.join(map(str, range(45))) + '; do echo "$i" >&2; done; (exit 7)'
        last = 'echo later > later'
        page = f'```sh\n{first}\n{fail}\n{last}\n```'
        code, said = self.say(page, {name: Type(5) for name in (first, fail, last)})
        self.assertEqual(code, 1)
        self.assertEqual(said.splitlines(), [
            f'README.md line 2: {first}', 'README.md line 2: exit 0', f'README.md line 3: {fail}', 'README.md line 3: exit 7',
            *map(str, range(5, 45))])
        self.assertFalse((self.work / 'later').exists())

    def test_timeout(self):
        slow = 'echo waiting && sleep 4 && echo late > late'
        code, said = self.say(f'```sh\n{slow}\n```', {slow: Type(1)})
        self.assertEqual(code, 1)
        self.assertIn('line 2: timed out after 1s\nwaiting\n', said)
        self.assertFalse((self.work / 'late').exists())

    def test_laptop_still_checks_the_whole_page(self):
        page = '```sh\nfalse\necho yes > result\n```'
        rules = {'false': Type(5, '', 'needs KVM'), 'echo yes > result': Type(5)}
        code, said = self.say(page, rules, '--no-kvm')
        self.assertEqual(code, 0, said)
        self.assertIn('line 2: false (needs KVM)', said)
        self.assertEqual((self.work / 'result').read_text(), 'yes\n')

    def test_each_clone_line_is_typed_by_a_new_reader(self):
        # A shell function stands in for git. Neither run leaves the folder.
        fake = 'git() { mkdir as-you-were && echo "$@" > calls; }'
        one, two = stranger.CLONE + ' && cd as-you-were', stranger.CLONE + ' && echo two > result'
        page = f'```sh\n{fake}\n{one}\npwd > where\n{two}\n```'
        rules = {name: Type(5) for name in (fake, one, 'pwd > where', two)}
        commit = 'a' * 40
        code, said = self.say(page, rules)
        self.assertEqual(code, 0, said)
        self.assertNotIn('BEFORE RELEASE', said)
        self.assertEqual((self.work / '1/calls').read_text(), stranger.CLONE[4:] + '\n')
        self.assertTrue((self.work / '1/as-you-were/where').read_text().endswith('/1/as-you-were\n'))
        self.assertEqual((self.work / '2/result').read_text(), 'two\n')

        fake = 'git() { echo "$@" >> calls; }'
        page, rules = f'```sh\n{fake}\n{two}\n```', {fake: Type(5), two: Type(5)}
        self.work = self.page.parent / 'second'
        code, said = self.say(page, rules, '--from', 'local copy', commit)
        self.assertEqual(code, 0, said)
        self.assertIn(f'BEFORE RELEASE: CLONE FROM local copy AT {commit}', said)
        self.assertEqual((self.work / '1/calls').read_text(),
                         f'clone --no-checkout -- local copy as-you-were\n-C as-you-were checkout --detach {commit}\n')
        self.assertEqual((self.work / '1/result').read_text(), 'two\n')

    def test_from_needs_a_commit(self):
        page = f'```sh\n{stranger.START}\n```'
        code, said = self.say(page, {stranger.START: Type(5)}, '--list', '--from', 'local', 'main')
        self.assertEqual(code, 1)
        self.assertIn('full commit id', said)

    def behind(self, front, more, rules, *options):
        """The same for a front page and a page docs/MORE.md."""
        other = self.page.parent / 'docs/MORE.md'
        other.parent.mkdir(exist_ok=True)
        self.page.write_text(front, encoding='utf-8')
        other.write_text(more, encoding='utf-8')
        args = ['--page', str(self.page), str(other), *(options or ('--type', str(self.work)))]
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            return stranger.main(args, rules), out.getvalue()

    def test_a_page_behind_the_front_page(self):
        front = 'See [more](docs/MORE.md#there).\n```sh\necho one > one\n```'
        more = '```sh\necho two > two\necho one > one\n```'
        rules = {'echo one > one': Type(5), 'echo two > two': Type(5)}
        self.assertEqual(self.behind(front, more, rules, '--list'), (0, (
            'README.md line 3\techo one > one\ttyped\ndocs/MORE.md line 2\techo two > two\ttyped\n'
            'docs/MORE.md line 3\techo one > one\tthe same as README.md line 3\n')))
        code, said = self.behind(front, more, rules)
        self.assertEqual(code, 0, said)
        self.assertEqual((self.work / 'two').read_text(), 'two\n')
        self.assertEqual(said.count('exit 0'), 2)

    def test_a_page_that_no_link_leads_to(self):
        rules = {'echo one': Type(5), 'echo two': Type(5)}
        for front in ('docs/MORE.md', '[more](docs/MORE.md.old)', '<!-- [more](docs/MORE.md) -->',
                      '<!--\n[more](docs/MORE.md)\n-->', '```text\n[more](docs/MORE.md)\n```'):
            with self.subTest(front=front):
                code, said = self.behind(front + '\n```sh\necho one\n```', '```sh\necho two\n```', rules, '--list')
                self.assertEqual((code, said), (1, 'stranger: docs/MORE.md: no link of README.md leads there\n'))

    def test_an_unknown_command_behind_the_front_page(self):
        front, more = '[more](docs/MORE.md)\n```sh\necho one\n```', '```sh\necho two\n```'
        code, said = self.behind(front, more, {'echo one': Type(5)}, '--list')
        self.assertEqual((code, said), (1, 'stranger: docs/MORE.md line 2: no rule for echo two\n'))

    def test_what_needs_our_files_waits_for_the_line_that_brings_them(self):
        linux, any_computer = stranger.CLONE + ' && echo linux', stranger.CLONE + ' && echo any'
        front = f'Run `python3 count.py` in a clone. [more](docs/MORE.md)\n```sh\necho first\n{linux}\n```'
        more = f'```sh\n{any_computer}\n```'
        rules = {linux: Type(5, '', 'KVM'), any_computer: Type(5), 'python3 count.py': Type(5), 'echo first': Type(5)}
        for options, order in (((), ['echo first', linux, 'python3 count.py', any_computer]),
                               (('--no-kvm',), ['echo first', any_computer, 'python3 count.py'])):
            code, said = self.behind(front, more, rules, '--list', *options)
            self.assertEqual(code, 0, said)
            self.assertEqual([row.split('\t')[1] for row in said.splitlines() if row.endswith('\ttyped')], order)

    def real(self, *options, change=None):
        """The plan for the real pages, or for copies of them after a change of one."""
        root = Path(stranger.__file__).resolve().parents[2]
        texts = {name: (root / name).read_text(encoding='utf-8') for name in stranger.PAGES}
        if change:
            name, old, new = change
            self.assertIn(old, texts[name])
            texts[name] = texts[name].replace(old, new)
        for name, text in texts.items():
            (self.page.parent / name).parent.mkdir(exist_ok=True)
            (self.page.parent / name).write_text(text, encoding='utf-8')
        pages = ['--page', *(str(self.page.parent / name) for name in texts)] if change else []
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            return stranger.main([*pages, '--list', *options]), out.getvalue()

    def test_the_real_pages(self):
        hundred, count, theirs = 'python3 results/rented-4/count.py', 'python3 tests/second-count/count.py --table', 'python3 tests/ci/theirs.py'
        waits, before = 'python3 tests/rounds/row_waits.py results/rented-7/row', 'python3 tests/hundred/count.py results/rented-8/row'
        trial, ways = 'python3 tests/hundred/rounds.py results/rented-11', 'python3 results/rented-12/counted.py'
        fuller, third = 'python3 results/rented-11/counted.py', 'python3 tests/hundred/rounds.py results/rented-13'
        planted = [('README.md', command) for command in (
            'cp -r results/rented-11/round-9 /tmp/planted', 'xzcat /tmp/planted/asks.txt.xz | sed 1000d > /tmp/planted/asks.txt',
            'python3 tests/hundred/count.py results/rented-11/round-9', 'python3 tests/hundred/count.py /tmp/planted')]
        counted = [('README.md', command) for command in (
            'cp -r results/rented-11/round-9 /tmp/third && for f in /tmp/third/*.xz; do xz -dk "$f"; done',
            'python3 tests/hundred-count/count.py /tmp/third')]
        for options, typed in (((), [
                ('README.md', stranger.START), ('README.md', fuller), ('README.md', trial), ('README.md', ways), ('README.md', third), *counted, *planted, ('docs/NUMBERS.md', waits), ('docs/NUMBERS.md', './try plain'),
                ('docs/NUMBERS.md', './try forget'), ('docs/NUMBERS.md', before), ('docs/NUMBERS.md', hundred), ('docs/NUMBERS.md', count),
                ('docs/TESTS.md', stranger.CHECK), ('docs/TESTS.md', theirs)]), (
                ('--no-kvm',), [('docs/TESTS.md', stranger.CHECK), ('README.md', fuller), ('README.md', trial), ('README.md', ways), ('README.md', third), *counted, *planted, ('docs/NUMBERS.md', waits), ('docs/NUMBERS.md', before), ('docs/NUMBERS.md', hundred),
                                ('docs/NUMBERS.md', count), ('docs/TESTS.md', theirs)])):
            code, said = self.real(*options)
            self.assertEqual(code, 0, said)
            rows = [row.split('\t') for row in said.splitlines()]
            self.assertEqual([(place.split()[0], command) for place, command, how in rows if how == 'typed'], typed)

    def test_a_command_gone_from_a_real_page_is_seen(self):
        for name, command in (('docs/TESTS.md', stranger.CHECK), ('docs/NUMBERS.md', './try plain')):
            code, said = self.real(change=(name, command, 'gone'))
            self.assertEqual(code, 1, said)
            self.assertIn(f'on none of these pages: {command}\n', said)

    def test_a_real_page_without_its_link_is_seen(self):
        for name in stranger.PAGES[1:]:
            code, said = self.real(change=('README.md', f']({name}', '](docs/ELSEWHERE.md'))
            self.assertEqual((code, said), (1, f'stranger: {name}: no link of README.md leads there\n'))


if __name__ == '__main__':
    unittest.main()
