"""Finish the journal of a run that was killed: remove what it made on its server, and nothing else."""
import argparse
import os
from pathlib import Path

from run import locked_server
from virtax import Rig, SERVER, session


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--server", type=int, required=True)
    args = p.parse_args(args)
    # A session that is not there would be made new and be empty.
    if not (Path(".lab/sessions") / args.run / "journal").is_file():
        p.error("this folder has no journal of that run")
    rig = Rig(args.server, os.getenv("AYW_SERVER", SERVER))
    try:
        with locked_server(rig), session(args.run) as owner:
            owner.provider = rig
    except RuntimeError as exc:
        print(exc)
        return 1
    print("nothing is left of", args.run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
