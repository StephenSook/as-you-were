#!/usr/bin/env python3
"""free.py <network> [<interface>]   whether nobody on this computer has these addresses, or a way to them; says who has

A test server gets addresses of its own. If they are also those of this computer's router, or of something behind a VPN,
a bridge of ours that has them would cut this computer off from there. What belongs to <interface> does not count.
Exit code: 0 free, 1 not.
"""
import ipaddress
import json
import subprocess
import sys


def ways():
    """All addresses of this computer and all ways from it, as (network, interface, words for a person)."""
    def ask(*words):
        said = subprocess.run(["ip", "-4", "-json", *words], check=True, capture_output=True, text=True).stdout
        return [x for x in json.loads(said or "[]") if x]

    found = []
    for card in ask("address"):
        for at in card.get("addr_info", []):
            for one in {at["local"], at.get("address", at["local"])}:  # the second is the other end of a tunnel
                found.append((ipaddress.ip_interface(f"{one}/{at['prefixlen']}").network, card["ifname"],
                              f"{card['ifname']} has the address {one}/{at['prefixlen']}"))
    # All tables: a VPN likes to have its own.
    for way in ask("route", "show", "table", "all"):
        if way["dst"] != "default":
            network = ipaddress.ip_network(way["dst"], strict=False)
            # Such a wide one is the way to the whole internet, cut into halves or less. It says nothing about these addresses.
            if network.prefixlen >= 8:
                found.append((network, way.get("dev", ""), f"{way['dst']} is reached through {way.get('dev', 'several ways')}"))
    return found


def taken(network, all_ways, ours=""):
    wanted = ipaddress.ip_network(network)
    return next((words for at, card, words in all_ways if at.overlaps(wanted) and (not ours or card != ours)), None)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    who = taken(sys.argv[1], ways(), *sys.argv[2:])
    if who:
        print(who)
        sys.exit(1)
