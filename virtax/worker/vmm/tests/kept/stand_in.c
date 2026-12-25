/*
 * Stands in for the host module's device in a test, inside the vmm's own
 * process: no module is there. VIRTAX_TRY_DEVICE names a file with the
 * number of processors it takes; without that file there is no device. As
 * the module does, it refuses a processor that is in KVM_RUN. Each answer is
 * a line in the file beside it.
 *
 * Plants a crash too: once there is the file VIRTAX_TRY_CRASH, the vmm is
 * killed before it takes away or renames the file or directory whose turn
 * stands there.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <unistd.h>

#define FILES 1024
#define KVM_RUN 0xae80
#define KEEP 0xc0107841

struct one {
	uint64_t machine;
	int32_t processor;
	uint32_t why;
};

static atomic_int device = -1;
static atomic_int taken;
static atomic_int runs[FILES];

int open64(const char *path, int flags, ...)
{
	va_list more;
	va_start(more, flags);
	mode_t mode = flags & (O_CREAT | O_TMPFILE) ? va_arg(more, mode_t) : 0;
	va_end(more);
	int ours = strcmp(path, "/dev/virtax-crash") == 0;
	int file = syscall(SYS_openat, AT_FDCWD, ours ? getenv("VIRTAX_TRY_DEVICE") : path, flags, mode);
	if (ours && file >= 0) {
		taken = 0;
		device = file;
	}
	return file;
}

static int keep(int file, struct one *one)
{
	char text[16] = "";
	char line[512];
	pread(file, text, sizeof(text) - 1, 0);
	if (taken >= atoi(text))
		one->why = 2;
	else if (runs[one->processor])
		one->why = 14;
	else
		taken++;
	snprintf(line, sizeof(line), "%s.answers", getenv("VIRTAX_TRY_DEVICE"));
	FILE *answers = fopen(line, "a");
	fprintf(answers, "%d %u\n", one->processor, one->why);
	fclose(answers);
	return 0;
}

int ioctl(int file, unsigned long request, ...)
{
	va_list more;
	va_start(more, request);
	void *argument = va_arg(more, void *);
	va_end(more);
	if ((unsigned int)request == KEEP && file == device)
		return keep(file, argument);
	int run = (unsigned int)request == KVM_RUN && file < FILES;
	if (run)
		runs[file] = 1;
	int answer = syscall(SYS_ioctl, file, request, argument);
	int error = errno;
	if (run)
		runs[file] = 0;
	errno = error;
	return answer;
}

static void ends(void)
{
	static atomic_int turn;
	const char *at = getenv("VIRTAX_TRY_CRASH");
	char text[16] = "";
	int file = at ? syscall(SYS_openat, AT_FDCWD, at, O_RDONLY) : -1;
	if (file < 0)
		return;
	read(file, text, sizeof(text) - 1);
	close(file);
	if (++turn == atoi(text))
		kill(getpid(), SIGKILL);
}

int unlink(const char *path)
{
	ends();
	return syscall(SYS_unlinkat, AT_FDCWD, path, 0);
}

int rename(const char *from, const char *to)
{
	ends();
	return syscall(SYS_renameat, AT_FDCWD, from, AT_FDCWD, to);
}

int rmdir(const char *path)
{
	ends();
	return syscall(SYS_unlinkat, AT_FDCWD, path, AT_REMOVEDIR);
}
