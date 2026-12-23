"""Validation only. This module cannot dispatch a crash."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat


@dataclass(frozen=True)
class Target:
    run: str
    name: str
    identity: str
    role: str
    console: str
    card_required: bool


def valid(name, value):
    if (not isinstance(value, str) or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value)
            or not value.strip("0") or value.lower() in {"unknown", "caller", "pool"}):
        raise ValueError(name)


def unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate field")
    return data


def require_target(run: str, target: str, *, probe=None) -> Target:
    valid("run", run)
    valid("target", target)
    path = Path(os.environ.get("AYW_ALLOWLIST", ""))
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("AYW_ALLOWLIST")
    parent = path.parent.stat()
    if parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) != 0o700:
        raise ValueError("private allowlist folder")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
        st = os.fstat(f.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_nlink != 1
                or stat.S_IMODE(st.st_mode) != 0o600):
            raise ValueError("private allowlist")
        rows = json.load(f, object_pairs_hook=unique)
    if not isinstance(rows, list) or any(type(r) is not dict or
            set(r) != set(Target.__annotations__) for r in rows):
        raise ValueError("allowlist fields")
    matches = [Target(**r) for r in rows if (r["run"], r["name"]) == (run, target)]
    if len(matches) != 1 or matches[0].role != "server":
        raise ValueError("target not uniquely approved for this run")
    item = matches[0]
    valid("identity", item.identity)
    valid("console", item.console)
    if type(item.card_required) is not bool or probe is None:
        raise ValueError("card_required or missing outside probe")
    # Only the name: a probe that knew the approved row could repeat it instead of looking.
    observed = probe(item.name)
    expected = dict(identity=item.identity, console=item.console, outside=True,
                    watchdog=True, crash_kernel=True, kdump=False)
    if item.card_required:
        expected["card"] = True
    if not isinstance(observed, dict) or observed.keys() != expected.keys() | {"pinned_bytes"}:
        raise ValueError("probe fields")
    for key, want in expected.items():
        if type(observed[key]) is not type(want) or observed[key] != want:
            raise ValueError(key)
    if type(observed["pinned_bytes"]) is not int or observed["pinned_bytes"] <= 0:
        raise ValueError("pinned_bytes")
    return item
