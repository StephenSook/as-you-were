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
 * /look.how can have it stay for some time after that, or have every processor
 * work, or have the server's own system start, with two stand-ins for the
 * monitors of machines beside it.
 * /look.mark is the name of this image, for a round in which there are two.
 * With the word older the addresses of the dead Linux' marked pages are from a
 * start before that one. They are its own memory no more, and this Linux may run
 * there itself, so they are not looked at.
 *
 * Its lines on the console are read by tests/rounds/still.sh.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <linux/vhost.h>

#include "plant.h"
#include "region.h"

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

/*
 * What the crash path wrote is in a copy, because virtax's module writes over
 * the room itself when it loads. Both begin with the magic word and the number
 * of the watch over the stop, which the kernel's line has too.
 */
static void room(void)
{
	word there[2] = { 0 }, number = 0;
	unsigned long at = 0;
	struct stat about = { 0 };
	FILE *line = fopen("/proc/cmdline", "r");
	int copy = open("/run/raise/room", O_RDONLY | O_CLOEXEC);
	const volatile word *itself;
	char text[64];

	while (line && fscanf(line, "%63s", text) == 1)
		sscanf(text, "raise.still=%llx@%lx", &number, &at);
	if (copy < 0 || fstat(copy, &about) || read(copy, there, sizeof(there)) != sizeof(there) || !at) {
		printf("look: there is no copy of the crash path's room\n");
		return;
	}
	itself = map(at, PAGE);
	printf("look: the copy of the crash path's room has %lld bytes, mode %o, and the number of this crash: %d, the room itself: %d\n",
	       (long long)about.st_size, about.st_mode & 0777, there[1] == number, itself[1] == number);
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

static volatile sig_atomic_t signals, last;

static void count_signal(int number)
{
	last = number;
	signals++;
}

/* What the monitor of a machine opens by its name at any time. */
enum { OWN_FILE, OWN_SOCKET, KVM, TUN, KEPT, NAMES };

static int opens(const char *path, int how)
{
	int file = open(path, how | O_CLOEXEC);

	if (file >= 0)
		close(file);
	return file >= 0;
}

/* Every device that the programs of machines open by its name, and the one for network cards is asked to do something. */
static void devices(void)
{
	FILE *list = fopen("/look.devices", "r");
	char line[160], name[64], path[80];
	int opened = 0;

	while (list && fgets(line, sizeof(line), list)) {
		int file;

		if (*line == '#' || sscanf(line, "%63s", name) != 1)
			continue;
		snprintf(path, sizeof(path), "/dev/%s", name);
		file = open(path, O_RDWR | O_CLOEXEC);
		if (file < 0 || (!strcmp(name, "vhost-net") && ioctl(file, VHOST_SET_OWNER)))
			printf("look: FAILED %s: %s\n", path, strerror(errno));
		else
			opened++;
		if (file >= 0)
			close(file);
	}
	printf("look: %d devices of machines work\n", opened);
}

/* Where no memory is kept, what was planted lies somewhere in that of the dead Linux. */
static const volatile struct plant_head *find(void)
{
	for (int number = 0; number < parts; number++)
		for (unsigned long page = 0; page + PLANT_SIZE / PAGE <= part[number].pages; page++) {
			const volatile struct plant_head *head = (const volatile void *)(part[number].map + WORDS * page);

			/* The page behind it has addresses of pages, and the one after the lists is marked. */
			if (head->magic == PLANT_MAGIC &&
			    whole((const volatile word *)head + WORDS * (1 + PLANT_LISTS), head->seed, 0))
				return head;
		}
	return NULL;
}

/* The whole kernel line, where a word of the Linux before would show. */
static void own_line(void)
{
	FILE *file = fopen("/proc/cmdline", "r");
	char line[4096] = "";

	if (file && fgets(line, sizeof(line), file))
		printf("look: my line is %s", line);
}

static void own_image(void)
{
	FILE *file = fopen("/look.mark", "r");
	char name[32];

	if (file && fscanf(file, "%31s", name) == 1)
		printf("look: my image is %s\n", name);
}

static int reaches(int server, const struct sockaddr_un *name)
{
	int other = -1, client = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);

	if (!connect(client, (const struct sockaddr *)name, sizeof(*name)))
		other = accept(server, NULL, NULL);
	close(client);
	if (other >= 0)
		close(other);
	return other >= 0;
}

/*
 * Runs on beside the server's own system, as the monitor of a machine has to.
 * All the time it opens by name what a monitor does, and writes down how it is:
 * beats, how often each name could not be opened, signals, its own number. Only
 * the signal to end ends it.
 */
static void monitor(const char *name, const char *group)
{
	struct sockaddr_un socket_name = { .sun_family = AF_UNIX };
	unsigned long failed[NAMES] = { 0 };
	char path[96];
	int server;

	mkdir("/run/still", 0755);
	if (fork())
		return;
	setsid();
	for (int number = 1; number < NSIG; number++)
		if (number != SIGSEGV && number != SIGBUS)
			signal(number, count_signal);
	if (group) {
		snprintf(path, sizeof(path), "/sys/fs/cgroup/%s", group);
		mkdir("/sys/fs/cgroup/system.slice", 0755);
		mkdir(path, 0755);
		strcat(path, "/cgroup.procs");
		put(path, "0");
	}
	snprintf(path, sizeof(path), "/run/still/%s", name);
	snprintf(socket_name.sun_path, sizeof(socket_name.sun_path), "/run/still/%s.sock", name);
	server = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
	if (bind(server, (const struct sockaddr *)&socket_name, sizeof(socket_name)) || listen(server, 8))
		printf("look: FAILED %s: %s\n", socket_name.sun_path, strerror(errno));
	for (unsigned long beats = 1;; beats++) {
		int file = open(path, O_WRONLY | O_CREAT | O_CLOEXEC, 0644);

		failed[OWN_FILE] += file < 0;
		failed[OWN_SOCKET] += !reaches(server, &socket_name);
		failed[KVM] += !opens("/dev/kvm", O_RDWR);
		failed[TUN] += !opens("/dev/net/tun", O_RDWR);
		failed[KEPT] += !opens("/keep/raise/wakes.jsonl", O_RDONLY);
		if (file >= 0) {
			dprintf(file, "%010lu %010lu %010lu %010lu %010lu %010lu %010d %010d\n", beats, failed[OWN_FILE],
				failed[OWN_SOCKET], failed[KVM], failed[TUN], failed[KEPT], (int)signals, getpid());
			close(file);
		}
		if (last == SIGTERM) {
			printf("look: monitor %s ends by signal %d after %lu beats, not opened: file %lu socket %lu kvm %lu tun %lu kept %lu\n",
			       name, (int)last, beats, failed[OWN_FILE], failed[OWN_SOCKET], failed[KVM], failed[TUN],
			       failed[KEPT]);
			_exit(0);
		}
		usleep(5000);
	}
}

/*
 * Wakes every processor and has all of them work. A counter of the dead Linux
 * that still counts runs over in that time, and its interrupt ends this Linux
 * on a server that is set so.
 */
static void work(int seconds)
{
	int processors = sysconf(_SC_NPROCESSORS_CONF), worked = 0;
	time_t end;

	put("/proc/sys/kernel/unknown_nmi_panic", "1");
	for (int number = 0; number < processors; number++) {
		char path[64];
		int asleep;

		snprintf(path, sizeof(path), "/sys/devices/system/cpu/cpu%d/online", number);
		asleep = open(path, O_WRONLY | O_CLOEXEC);
		/* The one that is awake already takes no order to wake. */
		if (asleep >= 0 && write(asleep, "1", 1) < 0)
			printf("look: processor %d is awake or stays asleep: %s\n", number, strerror(errno));
		if (asleep >= 0)
			close(asleep);
	}
	end = time(NULL) + seconds;
	for (int number = 0; number < processors; number++)
		if (!fork()) {
			cpu_set_t here;

			CPU_ZERO(&here);
			CPU_SET(number, &here);
			if (sched_setaffinity(0, sizeof(here), &here))
				_exit(1);
			while (time(NULL) < end)
				;
			_exit(0);
		}
	for (int status; wait(&status) > 0;)
		worked += WIFEXITED(status) && !WEXITSTATUS(status);
	printf("look: %d processors worked for %d s\n", worked, seconds);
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

/* Ends badly, and writes down why, in more words than anybody has room for. */
static int says_why(void)
{
	FILE *why = fopen("/run/raise/why", "w");

	if (!why) {
		printf("look: FAILED /run/raise/why: %s\n", strerror(errno));
		return 0;
	}
	fprintf(why, "no machine goes on: web-1:\tits state is torn\nplanted: ");
	for (int letter = 0; letter < 100000; letter++)
		fputc('x', why);
	fclose(why);
	return 1;
}

int main(int count, char **words)
{
	unsigned long at, size, pages = 0, changed = 0, first = 0, kept = 0, old = 0, own = 0;
	const volatile struct plant_head *head = NULL;
	const volatile word *lists, *marks;
	FILE *places = fopen("/look.places", "r");
	char kind[8];
	word *mine, beats;
	char device[64] = "", leave[32] = "";
	int stay = 0, working = 0, monitors = 0, words_left = 0, older = 0;
	FILE *how = fopen("/look.how", "r");
	const char *keeps = getenv("RAISE_KEEPS");
	int machines = !keeps || strcmp(keeps, "connections");

	setvbuf(stdout, NULL, _IOLBF, 0);
	while (how && fscanf(how, "%7s", kind) == 1)
		if (!strcmp(kind, "monitor"))
			monitors = 1;
		else if (!strcmp(kind, "say"))
			words_left = 1;
		else if (!strcmp(kind, "older"))
			older = 1;
		else if (!strcmp(kind, "stay")    ? fscanf(how, "%d", &stay) != 1
		    : !strcmp(kind, "work")  ? fscanf(how, "%d", &working) != 1
		    : !strcmp(kind, "leave") ? fscanf(how, "%31s", leave) != 1
					     : fscanf(how, "%63s", device) != 1)
			return 1;
	if (count > 1 && !strcmp(words[1], "region"))
		return region_make();
	/* No machine runs here, and that is the whole answer. */
	if (count > 1 && !strcmp(words[1], "living"))
		return 0;
	/* As /mount it does nothing but that, for a server on which no machine goes on. */
	if (count && !strcmp(words[0], "/mount"))
		return real("/dev/vda1", "");
	printf("look: the %s would go on now\n", machines ? "machines" : "connections");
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
	if (!machines)
		head = find();
	if (!parts || !head || head->magic != PLANT_MAGIC) {
		printf("look: FAILED nothing to look at\n");
		return 1;
	}
	own_line();
	own_image();
	if (machines) {
		room();
		devices();
		region_look(older);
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
		if (!older)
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
	if (working)
		work(working);
	if (monitors) {
		monitor("placed", "system.slice/still-monitors.service");
		monitor("loose", NULL);
	}
	if (words_left)
		return says_why();
	return *device ? real(device, leave) : 0;
}
