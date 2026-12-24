# SPDX-License-Identifier: Apache-2.0
"""Who may reach the machines of worker.sh. A real server stands in the open internet, and virtax takes a public port off
the network card before the server's own filter sees the packet. So virtax itself has to let in the one who asks and no
other, as run.py and stock.py have it. Nothing here is a server: what worker.sh would ask of one is written down."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

HERE = Path(__file__).parent
CALLER, OTHER = "198.51.100.7", "198.51.100.8"
# The first is an address that the whole internet can reach, the second one of a network of its own.
OPEN, OWN = "1.1.1.1", "192.168.97.11"
SERVER = r"""#!/usr/bin/env bash
at=${FAKE:?} what=$1; shift 2 2> /dev/null || shift $#
case $what in
  show) cat "$at/show" ;;
  console) echo 0 ;;
  ssh) case $* in
      *'vx port '*) bash -c "$*" ;;
      *'python3 -I - make'*) cat > /dev/null; echo mch_a,mch_b,mch_c,mch_d ;;
      *'python3 -I -'* | *'cat >'*) cat > /dev/null; echo '{}' ;;
      *) echo ;;
    esac ;;
esac
"""
VX = r"""#!/usr/bin/env bash
echo "$*" >> "${FAKE:?}/ports"
[ "$2" != allocate ] || cat "$FAKE/port"
"""
# The caller of these rounds would ask a machine that is not there. That it was let to ask at all is what counts here.
PYTHON = r"""#!/usr/bin/env bash
case $* in *plain.py*) echo "$*" >> "${FAKE:?}/callers"; exit 9 ;; esac
exec "${REAL:?}" "$@"
"""
# Which tree the round is of is not asked here, and the tests also run where there is no repository.
GIT = "#!/usr/bin/env bash\ncase $* in *rev-parse*) echo 0123456789abcdef ;; esac\n"


def played(tmp_path, kind, address, said, caller=None):
    """The start of one round. Its exit code, what it had vx do with ports, whether it began to ask a machine, and its words."""
    at = tmp_path / "tests"
    for folder in "bin", "qemu":
        (at / folder).mkdir(parents=True)
    shutil.copytree(HERE, at / "rounds", ignore=lambda _, names: [name for name in names if not name.endswith((".sh", ".py"))])
    (at / "ports").touch()
    (at / "show").write_text(f"address={address}\n" + (f"listener_address={caller}\n" if caller else ""))
    (at / "port").write_text(json.dumps(dict(id="prt_1", address=address, port=30001, **{"from": []}) | said))
    for name, text in ("qemu/server.sh", SERVER), ("bin/python3", PYTHON), ("bin/git", GIT), ("bin/vx", VX):
        (at / name).write_text(text)
        (at / name).chmod(0o755)
    env = dict(os.environ, FAKE=str(at), REAL=sys.executable, PATH=f"{at / 'bin'}:{os.environ['PATH']}")
    run = subprocess.run(["bash", at / "rounds" / "worker.sh", kind, "1", tmp_path / "out", *(["build"] if kind == "run" else [])], env=env,
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    return run.returncode, (at / "ports").read_text().splitlines(), (at / "callers").exists(), run.stdout + run.stderr


KINDS = pytest.mark.parametrize("kind", ["restarts", "crash", "run"])
pytestmark = pytest.mark.skipif(os.name == "nt", reason="these rounds are ordered from a Linux")


@pytest.fixture(autouse=True)
def a_build(tmp_path):
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "virtax-worker").touch()


@KINDS
def test_on_a_real_server_only_the_caller_is_let_in(tmp_path, kind):
    _, ports, called, words = played(tmp_path, kind, OPEN, {"from": [CALLER + "/32"]}, CALLER)
    assert ports and all(f" --from {CALLER}/32 " in line for line in ports) and called, words


@KINDS
def test_a_virtual_server_has_a_network_of_its_own(tmp_path, kind):
    _, ports, called, words = played(tmp_path, kind, OWN, {})
    assert ports and not any("--from" in line for line in ports) and called, words


@KINDS
@pytest.mark.parametrize("said", [
    {},  # virtax lets everybody in all the same
    {"from": ["0.0.0.0/0"]},
    {"from": [CALLER + "/32", OTHER + "/32"]},
    {"from": [OTHER + "/32"]},
    {"from": [CALLER + "/32"], "address": OWN},  # not the address of the server
])
def test_a_port_that_is_not_as_ordered_is_given_back_and_nothing_is_asked(tmp_path, kind, said):
    code, ports, called, words = played(tmp_path, kind, OPEN, said, CALLER)
    assert code != 0 and not called and ports[-1] == "port release prt_1", words


@KINDS
@pytest.mark.parametrize("caller", [None, "0.0.0.0", "::", "server.example", "198.51.100.7 --from 0.0.0.0/0"])
def test_nobody_gets_a_port_of_an_open_server_while_it_is_not_known_who_asks(tmp_path, kind, caller):
    code, ports, called, words = played(tmp_path, kind, OPEN, {"from": [CALLER + "/32"]}, caller)
    assert code != 0 and not called and not ports, words
