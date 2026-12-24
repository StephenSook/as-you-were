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

MARK = "as-you-were"  # what server.sh writes on its bridges
FOR_TESTS = ipaddress.ip_network("198.18.0.0/15")


def ways():
    """All addresses of this computer and all ways from it, as (network, interface, is it a bridge of ours, words for a person)."""
    def ask(*words):  # with all details, or it leaves the alias out
        said = subprocess.run(["ip", "-4", "-details", "-json", *words], check=True, capture_output=True, text=True).stdout
        return [x for x in json.loads(said or "[]") if x]

    found, bridges = [], set()
    for card in ask("address"):
        if card.get("ifalias") == MARK:
            bridges.add(card["ifname"])
        for at in card.get("addr_info", []):
            for one in {at["local"], at.get("address", at["local"])}:  # the second is the other end of a tunnel
                found.append((ipaddress.ip_interface(f"{one}/{at['prefixlen']}").network, card["ifname"], card["ifname"] in bridges,
                              f"{card['ifname']} has the address {one}/{at['prefixlen']}"))
    # All tables: a VPN likes to have its own.
    for way in ask("route", "show", "table", "all"):
        if way["dst"] != "default":
            network = ipaddress.ip_network(way["dst"], strict=False)
            # A wider one is taken for the way to the internet: a VPN likes to cut it into pieces, two halves or many. What is
            # behind such a piece is not seen here.
            if network.prefixlen >= 8:
                found.append((network, way.get("dev", ""), way.get("dev") in bridges, f"{way['dst']} is reached through {way.get('dev', 'several ways')}"))
    return found


def taken(network, all_ways, ours=""):
    wanted = ipaddress.ip_network(network)
    for at, card, is_ours, words in all_ways:
        if ours and card == ours:
            continue
        if at.overlaps(wanted):
            return words
        # VPN and proxy programs give names made up addresses out of this whole range, and show only one of them here.
        if wanted.subnet_of(FOR_TESTS) and at.overlaps(FOR_TESTS) and not is_ours:
            return f"{words}, so somebody else uses {FOR_TESTS}"
    return None


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    who = taken(sys.argv[1], ways(), *sys.argv[2:])
    if who:
        print(who)
        sys.exit(1)
