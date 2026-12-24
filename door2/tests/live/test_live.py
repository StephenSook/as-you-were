# SPDX-License-Identifier: Apache-2.0
import unittest
from live import evidence

A, B, C = (bytes([n]) * 32 for n in (1, 2, 3))
GOOD = [("save", 2, 1, A), ("open", 2, 1), ("answer", 67, "s", 1, 10), ("save", 2, 2, B), ("open", 2, 2),
        ("answer", 67, "s", 2, 20), ("recovered", 3, 2, B), ("save", 3, 3, C), ("open", 3, 3),
        ("answer", 68, "s", 3, 30), ("refused",), ("save", 3, 4, A), ("open", 3, 4), ("answer", 68, "s", 4, 40)]


class Evidence(unittest.TestCase):
    def test_the_whole_story(self):
        evidence(GOOD, 67, 68)

    def test_each_fault_is_seen(self):
        def put(at, event):
            return GOOD[:at] + [event] + GOOD[at + 1:]
        faults = {
            "an answer before its save": GOOD[:4] + GOOD[5:],
            "an answer after the takeover without a new save": GOOD[:7] + GOOD[9:],
            "the source answers after the takeover": put(9, ("answer", 67, "s", 3, 30)),
            "another machine": put(9, ("answer", 68, "t", 3, 30)),
            "a counter that began again": put(9, ("answer", 68, "s", 1, 30)),
            "a counter that jumped": put(9, ("answer", 68, "s", 4, 30)),
            "a clock that went back": put(9, ("answer", 68, "s", 3, 5)),
            "an older save": put(6, ("recovered", 3, 1, A)),
            "other bytes": put(6, ("recovered", 3, 2, A)),
            "the old owner saves": put(7, ("save", 2, 3, C)),
            "no refusal": GOOD[:10] + GOOD[11:],
            "one answer only": GOOD[:11],
            "no takeover": GOOD[:6],
        }
        for name, events in faults.items():
            with self.subTest(name), self.assertRaises(ValueError):
                evidence(events, 67, 68)


if __name__ == "__main__":
    unittest.main()
