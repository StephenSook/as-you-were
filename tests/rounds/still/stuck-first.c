// SPDX-License-Identifier: GPL-2.0-only
/* For a test: loads stuck.ko in the second Linux, and is then the first program that would have started without it. */
#include <fcntl.h>
#include <stdio.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(void)
{
	int module = open("/stuck.ko", O_RDONLY);

	if (module < 0 || syscall(SYS_finit_module, module, "", 0))
		perror("stuck-first: /stuck.ko");
	close(module);
	execl("/raise-first", "/init", NULL);
	perror("stuck-first: /raise-first");
	return 1;
}
