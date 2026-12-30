# SPDX-License-Identifier: Apache-2.0
"""What the page may show of a console, and what it may not."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import console  # noqa: E402
import made  # noqa: E402


class Shown(unittest.TestCase):
    def test_of_a_real_crash_these_lines_come_in_their_order_and_no_others(self):
        self.assertEqual(console.shown("\r\n".join(made.CONSOLE)), made.SHOWN)

    def test_what_the_port_tears_does_not_matter(self):
        self.assertEqual(console.shown("\0" + made.SHOWN[1] + "\0\r\n"), [made.SHOWN[1]])

    def test_a_line_that_only_holds_a_shown_one_is_not_shown(self):
        for line in ("x " + made.SHOWN[0], made.SHOWN[0] + " x", "[ 1.0] ---[ end Kernel panic - not syncing: x ]---"):
            self.assertEqual(console.shown(line), [], line)

    def test_a_shown_line_with_an_address_is_left_out(self):
        addresses = ("192.0.2.7", "10.64.0.1", "v192.0.2.7:22", "02:ff:00:00:01:02", "02-ff-00-00-01-02", "02:FF:00:00:01:02", "2001:db8::7", "2001:DB8::7", "[2001:db8::7]:22", "::1", "fe80::1%eno1",
                     "::ffff:192.0.2.7", "2001:db8:0:0:0:0:0:7", "2001:db8::")
        for address in addresses:
            self.assertEqual(console.shown(f"[ 1.0] Kernel panic - not syncing: no root at {address}"), [], address)
        self.assertEqual(len(console.shown("[ 1.0] Kernel panic - not syncing: no root at 12:34:56, 1.2.3 and a:b")), 1)


if __name__ == "__main__":
    unittest.main()
