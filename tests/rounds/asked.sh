#!/usr/bin/env bash
# The round of port.sh with one caller that asks one thing and is silent after the answer (asked.py). See there.
WAYS=asked exec bash "$(dirname "${BASH_SOURCE[0]}")/port.sh" "$@"
