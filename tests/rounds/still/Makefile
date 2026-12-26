# SPDX-License-Identifier: GPL-2.0-only
obj-m := plant.o give.o memory.o halt.o stuck.o channel.o hang.o
KERNELDIR ?= /lib/modules/$(shell uname -r)/build

all:
	$(MAKE) -C $(KERNELDIR) M=$(CURDIR) modules
