// SPDX-License-Identifier: Apache-2.0
/*
 * Stands for the program that goes on with the machines, and then for the
 * server's own system. For tests/qemu/first.sh. With /why it ends badly and says
 * why, with /killed something else ends it, and without both it never ends.
 */
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <unistd.h>

static void must(int failed, const char *what)
{
	if (failed) {
		perror(what);
		exit(1);
	}
}

static int copy(const char *from, const char *to)
{
	static char bytes[4 << 20];
	int in = open(from, O_RDONLY), out;
	ssize_t size;

	if (in < 0)
		return 0;
	size = read(in, bytes, sizeof(bytes));
	out = open(to, O_WRONLY | O_CREAT, 0755);
	must(size < 0 || out < 0 || write(out, bytes, size) != size, to);
	close(out);
	return 1;
}

int main(void)
{
	static const char *const folders[] = { "/keep", "/run/raise", "/real", NULL };
	static const char *const inside[] = { "/real/sbin", "/real/dev", "/real/proc", "/real/sys", "/real/run",
					      "/real/keep", NULL };
	char number[16];
	FILE *left;

	if (getpid() == 1) {
		left = fopen("/run/next", "r");
		must(!left || !fgets(number, sizeof(number), left), "/run/next");
		printf("planted: the own system runs, and /next is %s\n", kill(atoi(number), 0) ? "gone" : "still there");
		fflush(stdout);
		reboot(RB_AUTOBOOT);
		return 1;
	}
	for (int i = 0; folders[i]; i++)
		must(mkdir(folders[i], 0755) && access(folders[i], F_OK), folders[i]);
	must(mount("tmpfs", "/real", "tmpfs", 0, ""), "/real");
	for (int i = 0; inside[i]; i++)
		must(mkdir(inside[i], 0755), inside[i]);
	must(!copy("/next", "/real/sbin/init"), "/next");
	copy("/steps", "/run/raise/steps.txt");
	left = fopen("/run/next", "w");
	must(!left, "/run/next");
	fprintf(left, "%d\n", getpid());
	fclose(left);
	if (copy("/why", "/run/raise/why"))
		return 1;
	if (!access("/killed", F_OK))
		raise(SIGKILL);
	printf("planted: this program does not end\n");
	fflush(stdout);
	for (;;)
		pause();
}
