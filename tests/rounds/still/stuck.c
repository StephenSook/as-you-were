// SPDX-License-Identifier: GPL-2.0-only
/*
 * For the second Linux of a test: from now on the drive's leave to write into
 * memory cannot be taken away. Loaded before the first program (stuck-first.c).
 */
#include <linux/module.h>
#include <linux/pci.h>

static struct pci_dev *drive;
static struct pci_ops *usual, stuck;

static int stuck_write(struct pci_bus *bus, unsigned int function, int where, int size, u32 value)
{
	if (function == drive->devfn && where == PCI_COMMAND)
		value |= PCI_COMMAND_MASTER;
	return usual->write(bus, function, where, size, value);
}

static int __init stuck_init(void)
{
	drive = pci_get_class(PCI_CLASS_STORAGE_EXPRESS, NULL);
	if (!drive)
		return -ENODEV;
	stuck = *drive->bus->ops;
	stuck.write = stuck_write;
	usual = pci_bus_set_ops(drive->bus, &stuck);
	pr_emerg("planted: %s stays on the bus\n", pci_name(drive));
	return 0;
}
module_init(stuck_init);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("A card that cannot be taken off the bus, for a test");
