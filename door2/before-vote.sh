#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
# Read only. The second kernel must also prevent automatic driver binding.
refuse() {
    echo "not protected by the second door ($1)" >&2
    exit 1
}
sys=$1
pci="$sys/bus/pci/devices/$2"
[[ -d "$sys/module" && -d "$pci" ]] || refuse "missing card state"
for path in "$sys/module/ice" "$sys/module/irdma" "$pci/driver"; do
    [[ ! -e "$path" && ! -L "$path" ]] || refuse "$path present before the vote"
done
read -r type < "$pci/iommu_group/type" || refuse "unknown IOMMU group"
[[ "$type" == identity ]] || refuse "translated IOMMU group"
command_byte=$(od -An -tu1 -j4 -N1 "$pci/config") || refuse "missing PCI command"
[[ "$command_byte" =~ ^[[:space:]]*[0-9]+$ ]] || refuse "short PCI command"
((command_byte & 4)) || refuse "bus mastering disabled"
