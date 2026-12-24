#!/usr/bin/env bash
# The round of port.sh, judged by the connections that the machine itself opened to the outside. See there.
WAYS=out exec bash "$(dirname "${BASH_SOURCE[0]}")/port.sh" "$@"
