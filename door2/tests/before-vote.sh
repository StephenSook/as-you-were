#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
sys=$(mktemp -d)
pci="$sys/bus/pci/devices/port"
mkdir -p "$sys/module" "$pci/iommu_group"
printf 'identity\n' > "$pci/iommu_group/type"
printf '\000\000\000\000\004\000' > "$pci/config"
check() { bash before-vote.sh "$sys" port; }
refused() {
    if check; then echo "accepted $1"; exit 1; fi
}
check
for module in ice irdma; do
    mkdir "$sys/module/$module"
    refused "$module"
    rmdir "$sys/module/$module"
done
ln -s "$sys/module/ice" "$pci/driver"
refused "a bound driver"
unlink "$pci/driver"
printf '\000\000\000\000\000\000' > "$pci/config"
refused "bus mastering disabled"
printf '\000\000\000\000\004\000' > "$pci/config"
printf 'DMA-FQ\n' > "$pci/iommu_group/type"
refused "translated group"
printf 'identity\n' > "$pci/iommu_group/type"
check
unlink "$pci/config"
refused "missing PCI state"
unlink "$pci/iommu_group/type"
rmdir "$pci/iommu_group" "$pci" "$sys/bus/pci/devices" "$sys/bus/pci" "$sys/bus" "$sys/module" "$sys"
echo "before vote controls passed"
