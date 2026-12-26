# SPDX-License-Identifier: Apache-2.0
"""What mixed.py calls wrong, each with a row that is right but for that."""
import copy

import pytest

from mixed import MIB, wrong

GIB = 1 << 30


def ours(free):
    return dict(total=3 * GIB, in_use=3 * GIB - free, given=0, overcommit=1, linux=2300 * MIB, linux_free=1200 * MIB,
                region_left=free)


def plain(free):
    return dict(total=8 * GIB, in_use=8 * GIB - free, given=0, overcommit=2, linux=8 * GIB, linux_free=free, region_left=None)


ROW = dict(empty={"worker-2": ours(3 * GIB - 8 * MIB), "worker-3": plain(7 * GIB)},
           full={"worker-2": ours(2 * GIB), "worker-3": plain(5 * GIB)},
           machines={"worker-2": 6, "worker-3": 30}, silent=0, apart={"1": 0, "2": 0, "3": 0})


def changed(*path, to):
    row = copy.deepcopy(ROW)
    at = row
    for step in path[:-1]:
        at = at[step]
    at[path[-1]] = to
    return row


def test_a_row_that_is_right_has_nothing_wrong():
    assert wrong(ROW) == []


@pytest.mark.parametrize("row, words", [
    (changed("silent", to=2), "2 machines do not answer"),
    (changed("apart", "3", to=1), "applies the changes in another way"),
    (changed("empty", "worker-3", "total", to=3 * GIB), "is a plain server and is shown as something else"),
    (changed("empty", "worker-3", "overcommit", to=1), "is a plain server and is shown as something else"),
    (changed("empty", "worker-2", "total", to=2300 * MIB), "its memory is not shown as its region"),
    (changed("full", "worker-2", "total", to=2 * GIB), "its memory is not shown as its region"),
    (changed("empty", "worker-2", "overcommit", to=2), "its region is not promised once"),
    (changed("machines", "worker-2", to=7), "got more machines than its region has room for"),
    (changed("machines", "worker-2", to=5), "has room for one more machine and did not get it"),
    (changed("machines", "worker-3", to=34), "virtax had room to the end"),
])
def test_each_thing_that_is_wrong_is_said(row, words):
    assert any(words in one for one in wrong(row))


def test_a_server_whose_own_linux_is_nearly_full_may_get_fewer_machines():
    row = changed("machines", "worker-2", to=4)
    row["full"]["worker-2"]["linux_free"] = 400 * MIB
    assert wrong(row) == []
