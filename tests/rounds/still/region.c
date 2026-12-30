// SPDX-License-Identifier: GPL-2.0-only
/*
 * A region of kept memory as virtax's module gives it to a machine: made and
 * filled before the crash, found and read again by the second Linux. Its layer
 * has the boot id of the Linux that made it in its name, so that what an older
 * one left there cannot stand in for it. Its bytes are others in each Linux too:
 * a restart leaves this memory as it is, and the same pages may be given out
 * again.
 *
 * The requests are those of virtax/worker/kernel/zig/abi.zig.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "plant.h"
#include "region.h"

#define CONTROL "/dev/virtax-control"
#define PAGE 4096
#define PAGES 64
#define OWN "still-"

typedef unsigned long long word;
typedef char name[64];

struct create {
	word size;
	unsigned int depth, failure;
	name over[64], own, missing;
	struct {
		name region;
		word size;
		unsigned int depth, reserved;
		struct {
			name layer;
			unsigned int is, reserved;
		} chain[64];
	} made;
};

struct write {
	name region;
	word from, size, buffer, written;
	unsigned int failure, reserved;
};

struct read {
	name region;
	word from, size, buffer, zeros, capacity, count;
	unsigned int failure, reserved;
};

struct listed {
	name region, own, memory;
	word size, held, away;
	unsigned int taken, mapped;
};

struct regions {
	word entries, capacity, from, count, total;
};

#define CREATE _IOWR('x', 2, struct create)
#define READ _IOWR('x', 14, struct read)
#define WRITE _IOWR('x', 15, struct write)
#define REGIONS _IOWR('x', 16, struct regions)

static word pages[PAGES][PAGE / sizeof(word)];

/* The first word of the boot id in the name of a region's own layer. */
static word seed(const char *own)
{
	return strncmp(own, OWN, strlen(OWN)) ? 0 : strtoull(own + strlen(OWN), NULL, 16);
}

static int control(void)
{
	int file = open(CONTROL, O_RDWR | O_CLOEXEC);

	if (file < 0)
		printf("region: FAILED %s: %s\n", CONTROL, strerror(errno));
	return file;
}

int region_make(void)
{
	static struct create create = { .size = sizeof(pages) };
	struct write write = { .size = sizeof(pages), .buffer = (word)(unsigned long)pages };
	FILE *boot = fopen("/proc/sys/kernel/random/boot_id", "r");
	int file = control();
	char id[40];

	if (file < 0 || !boot || fscanf(boot, "%39s", id) != 1)
		return 1;
	snprintf(create.own, sizeof(create.own), OWN "%s", id);
	if (ioctl(file, CREATE, &create) || create.failure) {
		printf("region: FAILED to make one: %s, %u\n", strerror(errno), create.failure);
		return 1;
	}
	for (int page = 0; page < PAGES; page++)
		for (int at = 0; at < PAGE / (int)sizeof(word); at++)
			pages[page][at] = plant_word(seed(create.own), page, at);
	memcpy(write.region, create.made.region, sizeof(name));
	if (ioctl(file, WRITE, &write) || write.failure || write.written != sizeof(pages)) {
		printf("region: FAILED to fill it: %s, %u\n", strerror(errno), write.failure);
		return 1;
	}
	printf("region: made with %d pages\n", PAGES);
	return 0;
}

/* Where in its page the 16 bytes are that a later Linux may write zeros over ("zeros" in server.sh). */
#define INTO 0x120

/* What of a page is not as it was: how many bytes, how many of them not in that place, and how many zeros are there now. */
static void others(word seed, int page)
{
	const unsigned char *now = (const unsigned char *)pages[page];
	int count = 0, elsewhere = 0, zeros = 0;

	for (int at = 0; at < PAGE; at++) {
		word was = plant_word(seed, page, at / (int)sizeof(word));
		int there = at >= INTO && at < INTO + 16;

		zeros += there && !now[at];
		if (now[at] == ((const unsigned char *)&was)[at % (int)sizeof(word)])
			continue;
		count++;
		elsewhere += !there;
	}
	printf("look: its page %d: %d bytes, others %d, elsewhere %d, zeros from %#x on %d\n", page, PAGE, count, elsewhere,
	       INTO, zeros);
}

void region_look(int before)
{
	static struct listed list[8];
	static word zeros[2 * PAGES];
	struct regions regions = { .entries = (word)(unsigned long)list, .capacity = 8 };
	char text[128], wanted[80] = "";
	FILE *line = fopen("/proc/cmdline", "r");
	int file = control(), mine = 0, whole = 0, older = 0;

	while (line && fscanf(line, "%127s", text) == 1)
		if (!strncmp(text, "raise.boot=", 11))
			snprintf(wanted, sizeof(wanted), OWN "%.64s", text + 11);
	if (file < 0)
		return;
	if (ioctl(file, REGIONS, &regions)) {
		printf("look: FAILED the list of regions: %s\n", strerror(errno));
		return;
	}
	for (word number = 0; number < regions.count && number < 8; number++) {
		struct read read = { .size = sizeof(pages), .buffer = (word)(unsigned long)pages,
				     .zeros = (word)(unsigned long)zeros, .capacity = PAGES };
		int before = whole, is_mine = !strncmp(list[number].own, wanted, sizeof(name));

		mine += is_mine;
		memcpy(read.region, list[number].region, sizeof(name));
		if (ioctl(file, READ, &read) || read.failure) {
			printf("look: FAILED to read the region: %s, %u\n", strerror(errno), read.failure);
			continue;
		}
		for (int page = 0; page < PAGES; page++) {
			int at = 0;

			while (at < PAGE / (int)sizeof(word) && pages[page][at] == plant_word(seed(list[number].own), page, at))
				at++;
			whole += at == PAGE / (int)sizeof(word);
			if (at < PAGE / (int)sizeof(word) && is_mine)
				others(seed(list[number].own), page);
		}
		if (!is_mine) {
			older += whole - before == PAGES;
			whole = before;
		}
	}
	if (before && !mine)
		printf("look: %d of %llu regions of kept memory of an older start have all their %d pages as they were\n",
		       older, regions.total, PAGES);
	else if (mine == 1)
		printf("look: the region of kept memory is there again, with %d of %d pages as they were, and %d of %llu older ones\n",
		       whole, PAGES, older, regions.total - 1);
	else
		printf("look: FAILED %d of the %llu regions of kept memory are of this crash\n", mine, regions.total);
}
