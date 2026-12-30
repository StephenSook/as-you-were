# SPDX-License-Identifier: Apache-2.0
"""Was each round of a series searched for the keys of its server, and does none hold one? commit_loop.py searches the files of every
round, also of one that breaks off, and writes what came out into the round (SCAN). Only "checked" lets anybody else see them."""
import hashlib
import json

SCAN = "key-scan.json"
# These series were played before the loop did that, on 26 and 27 December 2026. Each is named by the SHA-256 of times.json of its first
# round, so no other series passes for one of them. results/commit/README.md says what their files were searched for afterwards.
BEFORE = frozenset({
    "f49b61111f548b8f62e6d93c0f2776ced540a04e14b19f6229b4e8274220e312",  # ours
    "c2858f84d7a6148376b75559a92ef9a8b33134b051bb724793249bf704d62c8d",  # plain
    "df9d463cc24f0bd482478d511c903b74a988936dca97b34372e780ce2bc69920",  # try-ours
    "a93b2b191daa80569d63118a357ee869898ddc44553d1ab25e2804cec91acc2b",  # try-ours-2
    "44870b01f72aea415881bca588cfc9d10abe5931d59bd02ba1c9b68853cc318d",  # early
    "1deace06b13893ee990cfa314ab848e4e3e0bb318202bea8b678aa892cfb2160",  # try-plain
    "27e182df1baabdb757e5caa931329e4281f3309a4d252aef5ca0be1b5c1a6db5",  # try-ours-3
    "f4338bd18eb16f58ec9cb34010ed2807b6b552c43fd2953e89e3c587761f0ec2",  # early-2
    "119827447f9bba577afbf37add78af0b4bec9ad03f5599b09450ba7ba52fd454",  # try-plain-2
    "faa0fd21d34c52c96d5c87723f3490852b895892ca6c1e1d965b18fb6a1d46ae",  # uncounted-ours
    "649ab16ef8c7a68173b8c3a83083227e4374701eff6e3dc176b27f23edca927a",  # uncounted-plain
})


def said_of(folder):
    """What the search said of this round. No file, or one that says nothing, is as bad as a key."""
    try:
        return str(json.loads((folder / SCAN).read_text())["key_scan"])
    except (OSError, ValueError, KeyError, TypeError):
        return "nothing"


def searched(series):
    """Refuses a series with a round that was not searched or holds a key, whatever else came out of that round."""
    first = series / "1/times.json"
    if first.is_file() and hashlib.sha256(first.read_bytes()).hexdigest() in BEFORE:
        return
    for folder in sorted(path for path in series.iterdir() if path.is_dir()):
        if (said := said_of(folder)) != "checked":
            raise ValueError(f"round {folder.name}: the search for keys of its server says {said}. Keep this folder private")
