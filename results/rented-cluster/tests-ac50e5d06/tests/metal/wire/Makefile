# SPDX-License-Identifier: GPL-2.0-only
obj-m := wire.o

KERNEL ?= /lib/modules/$(shell uname -r)/build

all:
	$(MAKE) -C $(KERNEL) M=$(CURDIR) modules

clean:
	$(MAKE) -C $(KERNEL) M=$(CURDIR) clean
