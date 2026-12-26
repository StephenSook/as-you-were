# SPDX-License-Identifier: GPL-2.0-only
obj-m := guilty.o
KERNELDIR ?= /lib/modules/$(shell uname -r)/build

all:
	$(MAKE) -C $(KERNELDIR) M=$(CURDIR) modules
