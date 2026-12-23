// SPDX-License-Identifier: GPL-2.0-only
/*
 * Runs in the second Linux in the place of what goes on with the machines, so
 * it runs only when that is allowed. It looks for anybody else who writes:
 *  - the marked pages of kept memory and of the dead Linux are as they were;
 *  - over some seconds no page of the dead Linux or of kept memory changes,
 *    and no marked page of this Linux' own.
 * The dead Linux writes no more and this one leaves its memory alone, so
 * whatever changes there was written by somebody else.
 *
 * /look.how can have it stay for some time after that, or have the server's own
 * system start.
 *
 * Its lines on the console are read by tests/rounds/still.sh.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

#include "plant.h"

typedef unsigned long long word;
#define PAGE 4096UL
#define WORDS (PAGE / sizeof(word))
#define MOST 64

static struct {
	unsigned long at, pages;
	const volatile word *map;
	word *sums;
} part[MOST];
static int parts, memory;

static const volatile word *map(unsigned long at, unsigned long size)
{
	void *place = mmap(NULL, size, PROT_READ, MAP_SHARED, memory, at);

	if (place == MAP_FAILED) {
		printf("look: FAILED memory at %#lx: %s\n", at, strerror(errno));
		exit(1);
	}
	return place;
}

static int whole(const volatile word *page, word seed, unsigned long number)
{
	for (unsigned long at = 0; at < WORDS; at++)
		if (page[at] != plant_word(seed, number, at))
			return 0;
	return 1;
}

static word sum(const volatile word *page)
{
	word sum = 0;

	for (unsigned long at = 0; at < WORDS; at++)
		sum = (sum << 7 | sum >> 57) ^ page[at] * 0x9e3779b97f4a7c15ULL;
	return sum;
}

static void put(const char *path, const char *text)
{
	int file = open(path, O_WRONLY | O_CLOEXEC);

	if (file < 0 || write(file, text, strlen(text)) < 0)
		printf("look: FAILED %s: %s\n", path, strerror(errno));
	if (file >= 0)
		close(file);
}

/*
 * Has the server's own system start: every card is found anew, because its
 * leave to use the bus is gone, and the root file system is mounted at /real.
 * The cards of one driver may be left as they are.
 */
static int real(const char *device, const char *leave)
{
	char at[32], driver[32], path[96], line[128];
	FILE *cards = fopen("/raise/cards", "r");

	while (cards && fgets(line, sizeof(line), cards))
		if (sscanf(line, "%31s %*s %31s", at, driver) == 2 && strcmp(driver, leave)) {
			snprintf(path, sizeof(path), "/sys/bus/pci/devices/%s/remove", at);
			put(path, "1");
		}
	put("/sys/bus/pci/rescan", "1");
	for (int wait = 0; access(device, F_OK) && wait < 100; wait++)
		usleep(100000);
	mkdir("/real", 0755);
	if (mount(device, "/real", "ext4", 0, NULL)) {
		printf("look: FAILED %s: %s\n", device, strerror(errno));
		return 1;
	}
	return 0;
}

int main(void)
{
	unsigned long at, size, pages = 0, changed = 0, first = 0, kept = 0, old = 0, own = 0;
	const volatile struct plant_head *head = NULL;
	const volatile word *lists, *marks;
	FILE *places = fopen("/look.places", "r");
	char kind[8];
	word *mine, beats;
	char device[64] = "", leave[32] = "";
	int stay = 0;
	FILE *how = fopen("/look.how", "r");

	setvbuf(stdout, NULL, _IOLBF, 0);
	printf("look: the machines would go on now\n");
	while (how && fscanf(how, "%7s", kind) == 1)
		if (!strcmp(kind, "stay")    ? fscanf(how, "%d", &stay) != 1
		    : !strcmp(kind, "leave") ? fscanf(how, "%31s", leave) != 1
					     : fscanf(how, "%63s", device) != 1)
			return 1;
	memory = open("/dev/mem", O_RDONLY | O_CLOEXEC);
	while (places && parts < MOST && fscanf(places, "%7s %lx %lx", kind, &at, &size) == 3) {
		if (!strcmp(kind, "plant")) {
			head = (const volatile void *)map(at, PLANT_SIZE);
			continue;
		}
		part[parts].at = at;
		part[parts].pages = size / PAGE;
		part[parts].map = map(at, size);
		part[parts].sums = malloc(size / PAGE * sizeof(word));
		pages += size / PAGE;
		parts++;
	}
	if (!parts || !head || head->magic != PLANT_MAGIC) {
		printf("look: FAILED nothing to look at\n");
		return 1;
	}

	lists = (const volatile word *)head + WORDS;
	marks = lists + WORDS * PLANT_LISTS;
	mine = mmap(NULL, PLANT_PAGES * PAGE, PROT_READ | PROT_WRITE,
		    MAP_PRIVATE | MAP_ANONYMOUS | MAP_LOCKED | MAP_POPULATE, -1, 0);
	if (mine == MAP_FAILED) {
		printf("look: FAILED no memory of my own: %s\n", strerror(errno));
		return 1;
	}
	for (unsigned long number = 0; number < PLANT_PAGES; number++) {
		kept += whole(marks + WORDS * number, head->seed, number);
		old += whole(map(lists[number], PAGE), head->seed, PLANT_PAGES + number);
		for (at = 0; at < WORDS; at++)
			mine[WORDS * number + at] = plant_word(head->seed, 2 * PLANT_PAGES + number, at);
	}
	printf("look: marked pages whole: kept %lu, of the dead Linux %lu\n", kept, old);

	beats = head->beats;
	for (int number = 0; number < parts; number++)
		for (unsigned long page = 0; page < part[number].pages; page++)
			part[number].sums[page] = sum(part[number].map + WORDS * page);
	sleep(3);
	for (int number = 0; number < parts; number++)
		for (unsigned long page = 0; page < part[number].pages; page++)
			if (part[number].sums[page] != sum(part[number].map + WORDS * page) && !changed++)
				first = part[number].at + page * PAGE;
	for (unsigned long number = 0; number < PLANT_PAGES; number++)
		own += whole(mine + WORDS * number, head->seed, 2 * PLANT_PAGES + number);
	printf("look: %lu of %lu pages changed, first %#lx; own marked pages whole %lu; a deaf processor counted %llu\n",
	       changed, pages, first, own, head->beats - beats);
	for (int now = 10; now <= stay; now += 10) {
		sleep(10);
		printf("look: still here after %d s\n", now);
	}
	return *device ? real(device, leave) : 0;
}
