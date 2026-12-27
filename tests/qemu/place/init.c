// SPDX-License-Identifier: Apache-2.0
// The only program of a start of tests/qemu/place/starts.sh: it says which memory there is, where Linux has put itself
// and what it has set aside for a second one, and ends the start.
#include <stdio.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <unistd.h>

static void show(const char *file, const char *word, const char *name)
{
	char line[256];
	FILE *f = fopen(file, "r");

	while (f && fgets(line, sizeof line, f))
		if (strstr(line, word))
			printf("START %s%s", name, line);
}

// Where this program itself was put for Linux to find.
static void files(void)
{
	static char log[1 << 20];
	int bytes = klogctl(3, log, sizeof log - 1);
	char *line = bytes > 0 ? strstr(log, "RAMDISK: ") : NULL;

	if (line)
		printf("START %.*s\n", (int)strcspn(line, "\n"), line);
}

int main(void)
{
	mkdir("/proc", 0755);
	mkdir("/sys", 0755);
	mount("proc", "/proc", "proc", 0, "");
	mount("sys", "/sys", "sysfs", 0, "");
	show("/sys/kernel/kexec_crash_size", "", "bytes ");
	show("/proc/iomem", "System RAM", "");
	show("/proc/iomem", "Kernel code", "");
	show("/proc/iomem", "Crash kernel", "");
	files();
	fflush(stdout);
	sleep(1);
	reboot(RB_AUTOBOOT);
	return 1;
}
