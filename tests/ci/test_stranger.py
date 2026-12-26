"""A small front page, and what happens when a stranger follows it."""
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
            '2\t./try check\ttyped\n2\tpython3 count.py\ttyped\n9\tcd here\ttyped\n'
            '10\techo "two  spaces"\ttyped\n12\traise status\tserver\n12\tvx ssh\tmachine\n'
            '12\tcurl example.org\tnetwork\n13\t./try check\ttyped\n')))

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
        self.assertEqual(self.say(page, {command: Type(5)}, '--list'), (0, f'2\t{command}\ttyped\n'))

    def test_old_rules_fail_too(self):
        for rule in (Type(5), 'needs a server'):
            code, said = self.say('Run `git status`.', {'git status': Type(5), 'gone': rule}, '--list')
            self.assertEqual(code, 1)
            self.assertIn('no longer on the page: gone', said)

    def test_no_commands(self):
        self.assertEqual(self.say('See `README.md`.', {}, '--list'), (1, 'stranger: no commands on the page\n'))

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
        self.assertIn(f'line 3: {ask}\nline 3: exit 0', said)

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

    def test_failure_stops_at_the_first_and_shows_its_last_forty_lines(self):
        first = 'echo previous'
        fail = 'for i in ' + ' '.join(map(str, range(45))) + '; do echo "$i" >&2; done; (exit 7)'
        last = 'echo later > later'
        page = f'```sh\n{first}\n{fail}\n{last}\n```'
        code, said = self.say(page, {name: Type(5) for name in (first, fail, last)})
        self.assertEqual(code, 1)
        self.assertEqual(said.splitlines(), [
            f'line 2: {first}', 'line 2: exit 0', f'line 3: {fail}', 'line 3: exit 7',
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

    def test_front_page(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(stranger.main(['--list']), 0)
        rows = [row.split('\t') for row in out.getvalue().splitlines()]
        self.assertEqual([command for _, command, how in rows if how == 'typed'], [
            stranger.CHECK, 'python3 tests/second-count/count.py --table', 'python3 tests/ci/theirs.py',
            stranger.START, './try plain', './try forget'])
        # What needs our files stands behind the line that brings them.
        first = next(command for _, command, _ in rows if command.startswith(('./', 'python3', 'git')))
        self.assertTrue(first.startswith(stranger.CLONE), first)


if __name__ == '__main__':
    unittest.main()
