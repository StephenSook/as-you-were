// SPDX-License-Identifier: Apache-2.0
/*
 * For tests, inside a virtual server only (late.sh). Takes the place of raise-net in a second Linux and has the real one
 * in itself. It ends `put`, with all that this has started, in the moment in which AT is there, as if that Linux had been
 * interrupted then, and asks the real one for `put` once more. What the network is made of is written down before and
 * after that, so a second `put` that changes something is seen. All other words go to the real one alone.
 *
 * AT and REAL are given when it is built: the path to wait for, and the file with the real program.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <ftw.h>
#include <linux/bpf.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/ptrace.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

__asm__(".section .rodata\n"
	"real: .incbin \"" REAL "\"\n"
	"real_end: .byte 0\n"
	".text\n");
extern const char real[], real_end[];

static int program;

static void fail(const char *what)
{
	fprintf(stderr, "PLANTED nothing: %s: %s\n", what, strerror(errno));
	exit(3);
}

static void run_real(char **words)
{
	execveat(program, "", words, environ, AT_EMPTY_PATH);
	fail("the real program does not start");
}

static int is_there(void)
{
	return access(AT, F_OK) == 0;
}

/*
 * Only the calls that can make AT stop the program: a device comes with a message to the kernel, a pin with one command of
 * bpf, a file with one of the others. With a stop at more of them, such as those that put thousands of connections back,
 * raise-next ends it all before AT is there, because it takes too long.
 */
static void stop_at_makers(void)
{
#define AT_CALL(call, what) BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, call, 0, 1), BPF_STMT(BPF_RET | BPF_K, what)
#define MAKER(call) AT_CALL(call, SECCOMP_RET_TRACE)
	const unsigned int message = strncmp(AT, "/sys/class/net/", 15) ? SECCOMP_RET_ALLOW : SECCOMP_RET_TRACE;
	struct sock_filter which[] = {
		BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, nr)),
		AT_CALL(SYS_sendto, message), AT_CALL(SYS_sendmsg, message), AT_CALL(SYS_sendmmsg, message),
		MAKER(SYS_open), MAKER(SYS_openat), MAKER(SYS_creat), MAKER(SYS_mkdir), MAKER(SYS_mkdirat),
		MAKER(SYS_rename), MAKER(SYS_renameat), MAKER(SYS_renameat2),
		BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, SYS_bpf, 0, 2),
		BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(struct seccomp_data, args[0])),
		MAKER(BPF_OBJ_PIN),
		BPF_STMT(BPF_RET | BPF_K, SECCOMP_RET_ALLOW),
	};
	struct sock_fprog filter = { sizeof(which) / sizeof(*which), which };

	if (prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &filter))
		fail("the choice of calls");
}

/* 1 if it was ended at AT, 0 if it came to its end before. */
static int put_until_there(char **words)
{
	const long all = PTRACE_O_EXITKILL | PTRACE_O_TRACECLONE | PTRACE_O_TRACEFORK | PTRACE_O_TRACEVFORK |
			 PTRACE_O_TRACESECCOMP | PTRACE_O_TRACESYSGOOD;
	pid_t child = fork(), who;
	int status;

	if (child < 0)
		fail("fork");
	if (child == 0) {
		setpgid(0, 0);
		if (ptrace(PTRACE_TRACEME, 0, 0, 0) || raise(SIGSTOP))
			fail("ptrace");
		stop_at_makers();
		run_real(words);
	}
	if (waitpid(child, &status, 0) != child || !WIFSTOPPED(status))
		fail("the real program is not there");
	if (ptrace(PTRACE_SETOPTIONS, child, 0, all) || ptrace(PTRACE_CONT, child, 0, 0))
		fail("ptrace");
	/* Each thread and each program that it starts stops here before and after every such call. */
	while ((who = waitpid(-1, &status, __WALL)) > 0) {
		int signal, before;

		if (!WIFSTOPPED(status))
			continue;
		if (is_there()) {
			kill(-child, SIGKILL);
			while (waitpid(-1, &status, __WALL) > 0 || errno == EINTR)
				;
			return 1;
		}
		before = status >> 8 == (SIGTRAP | PTRACE_EVENT_SECCOMP << 8);
		signal = WSTOPSIG(status);
		if ((signal & ~0x80) == SIGTRAP || signal == SIGSTOP) /* 0x80 marks the stop after a call */
			signal = 0;
		/* One that has just been ended is told of by the next wait. */
		ptrace(before ? PTRACE_SYSCALL : PTRACE_CONT, who, 0, signal);
	}
	return 0;
}

static int run(char **words, int real_one)
{
	int status;
	pid_t child = fork();

	if (child < 0)
		fail("fork");
	if (child == 0) {
		if (real_one)
			run_real(words);
		execvp(words[0], words);
		_exit(127);
	}
	if (waitpid(child, &status, 0) != child)
		fail("wait");
	return WIFEXITED(status) ? WEXITSTATUS(status) : 128;
}

static int name(const char *path, const struct stat *of, int kind, struct FTW *at)
{
	(void)of, (void)kind, (void)at;
	puts(path);
	return 0;
}

static void write_down(const char *file)
{
	static char *of[][8] = {
		{ "ip", "-o", "link" },
		{ "ip", "-o", "address" },
		{ "ip", "route", "show", "table", "all" },
		{ "nft", "-s", "list", "ruleset" },
	};
	int out, before = dup(STDOUT_FILENO);
	size_t each;

	fflush(stdout);
	out = open(file, O_WRONLY | O_CREAT | O_TRUNC, 0600);
	if (out < 0 || before < 0 || dup2(out, STDOUT_FILENO) < 0)
		fail(file);
	for (each = 0; each < sizeof(of) / sizeof(*of); each++)
		if (run(of[each], 0))
			printf("%s %s cannot be asked\n", of[each][0], of[each][2]);
	fflush(stdout);
	nftw("/sys/fs/bpf", name, 16, FTW_PHYS);
	fflush(stdout);
	dup2(before, STDOUT_FILENO);
	close(before);
	close(out);
}

int main(int count, char **words)
{
	size_t left = real_end - real;
	const char *next = real;
	int ended;

	program = memfd_create("raise-net", MFD_CLOEXEC);
	while (left) {
		ssize_t written = write(program, next, left);

		if (written <= 0)
			fail("memory for the real program");
		next += written;
		left -= written;
	}
	if (count < 2 || strcmp(words[1], "put"))
		run_real(words);
	if (is_there()) {
		fprintf(stderr, "PLANTED nothing: %s was there before\n", AT);
		return 3;
	}
	ended = put_until_there(words);
	fprintf(stderr, "PLANTED%s: put %s %s was there\n", ended ? "" : " nothing", ended ? "was ended when" : "came to its end before",
		AT);
	write_down("/run/raise/unfinished-1");
	ended = run(words, 1);
	write_down("/run/raise/unfinished-2");
	return ended;
}
