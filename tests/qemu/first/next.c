// SPDX-License-Identifier: Apache-2.0
/*
 * Stands for the program that goes on with the machines, and then for the
 * server's own system. For tests/qemu/first.sh. With /why it ends badly and says
 * why, with /killed something else ends it, and without both it never ends.
 * Asked for the machines that run it says what is in /living. Without that file
 * it cannot say it, and then somebody listens where the monitor of web-1 would,
 * who takes no more callers with /deaf.
 * With /blind there is no folder that shows it.
 */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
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

static void listens(int deaf)
{
	struct sockaddr_un at = { AF_UNIX, "/run/virtax/vmm/raised-web-1.sock" };
	int monitor = socket(AF_UNIX, SOCK_STREAM, 0);

	must(bind(monitor, (struct sockaddr *)&at, sizeof(at)) || listen(monitor, deaf ? 0 : 8), at.sun_path);
	/* Until the line of callers is full. */
	while (deaf && !connect(socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK, 0), (struct sockaddr *)&at, sizeof(at)))
		;
	must(deaf && errno != EAGAIN, "a full line");
	/* It outlives this program. */
	if (!fork())
		for (;;)
			pause();
}

int main(int count, char **words)
{
	static const char *const folders[] = { "/keep", "/run/raise", "/run/virtax", "/run/virtax/vmm", "/real",
					       NULL };
	static const char *const inside[] = { "/real/sbin", "/real/dev", "/real/proc", "/real/sys", "/real/run",
					      "/real/keep", NULL };
	char number[16];
	FILE *left;

	if (count == 2 && !strcmp(words[1], "living"))
		return !copy("/living", "/proc/self/fd/1");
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
	if (!access("/blind", F_OK))
		must(rmdir("/run/virtax/vmm") || !copy("/blind", "/run/virtax/vmm"), "/run/virtax/vmm");
	else if (access("/living", F_OK))
		listens(!access("/deaf", F_OK));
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
