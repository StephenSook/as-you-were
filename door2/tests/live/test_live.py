# SPDX-License-Identifier: Apache-2.0
import unittest
from live import evidence


class Trial(unittest.TestCase):
    def test_release(self):
        a, b = bytes([1])*32, bytes([2])*32
        events = [("save", 1, a), ("open", 1), ("answer", 1), ("save", 2, b),
                  ("open", 2), ("answer", 2), ("recovered", 2, b), ("refused",)]
        evidence(events)
        for wrong in [events[1:], events[:1]+events[2:],
                      events[:3]+[("answer", 1)]+events[3:],
                      events[:5]+[("answer", 3)]+events[6:],
                      events[:-2]+[("recovered", 2, a), ("refused",)],
                      events+[("answer", 3)], events[:-1]]:
            with self.assertRaises(ValueError, msg=wrong):
                evidence(wrong)


if __name__ == "__main__":
    unittest.main()
