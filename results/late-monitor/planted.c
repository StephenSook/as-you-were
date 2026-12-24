// SPDX-License-Identifier: Apache-2.0
// Planted by a test: in the second Linux, a monitor listens at its socket 200 ms after the socket's name is there.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

static int holds(const char *path, const char *word)
{
	char text[4096] = "";
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return 0;
	if (read(fd, text, sizeof(text) - 1) < 0)
		text[0] = 0;
	close(fd);
	return strstr(text, word) != NULL;
}

int listen(int fd, int backlog)
{
	int domain = 0;
	socklen_t size = sizeof(domain);
	if (!getsockopt(fd, SOL_SOCKET, SO_DOMAIN, &domain, &size) && domain == AF_UNIX &&
	    holds("/proc/self/cmdline", "virtax-vmm") && holds("/proc/cmdline", "elfcorehdr"))
		usleep(200000);
	return ((int (*)(int, int))dlsym(RTLD_NEXT, "listen"))(fd, backlog);
}
