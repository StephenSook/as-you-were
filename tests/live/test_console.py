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

    def test_a_line_with_another_end_than_the_known_ones_is_not_shown(self):
        for line in ("[ 1.0] Kernel panic - not syncing: no root at server-a", "[ 1.0] Kernel panic - not syncing: VFS: Unable to mount root fs on addr:192.0.2.7", "[ 1.0] Kernel panic - not syncing: 192-0-2-7",
                     "[ 1.0] Kernel panic - not syncing: db_1.example.org", "[ 1.0] Kernel panic - not syncing: sysrq triggered crash on server-a", "[ 1.0] Kernel panic - not syncing: ",
                     "raise-first: all 12 processors of the dead Linux stopped, on server-a", "raise-first: all 12 processors of the dead Linux stopped", made.SHOWN[2] + " x",
                     "raise-first: it went on in a second Linux with server-a", made.SHOWN[5] + "; server-a did not go on: it is torn"):
            self.assertEqual(console.shown(line), [], line)

    def test_the_ends_that_were_seen_on_a_real_server_are_shown(self):
        for end in ("sysrq triggered crash", "Fatal exception", "Hard LOCKUP", "NMI: Not continuing"):
            self.assertEqual(len(console.shown(f"[ 1.0] Kernel panic - not syncing: {end}")), 1, end)

    def test_the_look_at_the_private_words_gets_all_but_the_servers_own_name_in_its_prompt(self):
        said = ["[ 1.0] Kernel panic - not syncing: no root at server-a", "server-a login: root", "Ubuntu server-a LTS server-a ttyS1", "Ubuntu 24.04.5 LTS server-a ttyS1 x", "Ubuntu 24.04.5 LTS server-b ttyS1",
                "server-b login:", "[    0.000000] Command line: BOOT_IMAGE=/boot/x", "Hostname set to <server-a>."]
        text = "\r\n".join([*said, "Ubuntu 24.04.5 LTS server-a ttyS1", "server-a login: "])
        self.assertEqual(console.unasked(text, "server-a".__eq__).split("\n"), [*said, "Ubuntu 24.04.5 LTS  ttyS1", " login:"])


if __name__ == "__main__":
    unittest.main()
