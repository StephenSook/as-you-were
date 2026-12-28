import io
import os
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from textwrap import dedent
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
FLOW = (ROOT / '.github/workflows/watch.yml').read_text(encoding='utf-8')


class Workflow(unittest.TestCase):
    def window(self, when, event='schedule'):
        # Run the inline date check with a fixed clock and a fresh step output file.
        code = dedent(FLOW.split('run: |\n', 1)[1].split('      - uses:', 1)[0])

        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return datetime.fromisoformat(when).astimezone(tz)

        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            output = Path(folder) / 'step'
            log = io.StringIO()
            env = {'GITHUB_EVENT_NAME': event, 'GITHUB_OUTPUT': str(output)}
            with patch('datetime.datetime', Clock), patch.object(os, 'environ', env), redirect_stdout(log):
                exec(code, {})
            return (output.read_text().strip() if output.exists() else '', log.getvalue())

    def test_only_manual_checks_before_start(self):
        early = '2026-12-26T23:59:59Z'
        self.assertEqual(self.window(early)[0], '')
        self.assertEqual(self.window(early, 'workflow_dispatch')[0], 'active=yes')
        self.assertEqual(self.window('2026-12-27T00:00:00Z')[0], 'active=yes')

    def test_both_triggers_retire_before_checkout(self):
        for event in ('schedule', 'workflow_dispatch'):
            self.assertEqual(self.window('2027-01-09T11:59:59Z', event)[0], 'active=yes')
            for when in ('2027-01-09T12:00:00Z', '2027-01-10T00:00:00Z'):
                output, log = self.window(when, event)
                self.assertEqual(output, '')
                self.assertIn('ended', log)
        steps = FLOW.split('\n      - ')[1:]
        self.assertEqual(len(steps), 3)
        self.assertIn('id: window', steps[0])
        for step in steps[1:]:
            self.assertIn("if: steps.window.outputs.active == 'yes'", step)

    def test_schedule_access_and_plant(self):
        # One time an hour, and not at its start, where GitHub drops the most.
        time, = re.findall(r"cron: '([^']+)'", FLOW)
        minute, *rest = time.split()
        self.assertRegex(minute, r'^\d+$')
        self.assertEqual(rest, ['*'] * 4)
        self.assertIn(int(minute), range(10, 55))
        self.assertEqual(int(minute) % 2, 1)
        self.assertIn('workflow_dispatch:\n    inputs:\n      plant:', FLOW)
        self.assertIn('type: boolean\n        default: false', FLOW)
        self.assertIn('group: watch\n  cancel-in-progress: false', FLOW)
        self.assertIn('permissions:\n  contents: read\n  actions: read', FLOW)
        self.assertNotRegex(FLOW, r': write|write-all|continue-on-error')
        self.assertEqual(re.findall(r'uses: (\S+)', FLOW), ['actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1'])
        self.assertIn('persist-credentials: false', FLOW)
        self.assertIn('GITHUB_TOKEN: ${{ github.token }}', FLOW)
        self.assertIn("run: python3 tests/ci/watch.py ${{ inputs.plant && '--plant' || '' }}", FLOW)


if __name__ == '__main__':
    unittest.main()
