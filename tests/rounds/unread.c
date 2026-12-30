// SPDX-License-Identifier: Apache-2.0
/*
 * Stands in front of the program that goes on with the machines, for
 * tests/rounds/unread.sh. It marks the record of the crash as not finished, as
 * it is when the kernel dies while it writes, and says so. Then it starts the
 * real program with the same words.
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define ROOM "/run/raise/room"
#define REAL "/next.real"
/* raise/state/src/record.rs: where the record is, and its state behind the magic and the version */
#define RECORD (128 << 10)
#define STATE (RECORD + 12)

static const char *spoil(void)
{
	const uint32_t whole = 3, not_finished = 2;
	uint32_t state = 0;
	char magic[8];
	int room = open(ROOM, O_RDWR);

	if (room < 0 || pread(room, magic, sizeof(magic), RECORD) != sizeof(magic) ||
	    pread(room, &state, sizeof(state), STATE) != sizeof(state))
		return "there is no record";
	if (memcmp(magic, "VXCRASH1", sizeof(magic)) || state != whole)
		return "the record is not a whole one";
	if (pwrite(room, &not_finished, sizeof(not_finished), STATE) != sizeof(not_finished))
		return "the record cannot be written";
	close(room);
	return "the record of the crash is marked as not finished";
}

int main(int argc, char **argv)
{
	const char *name = strrchr(argv[0], '/');

	name = name ? name + 1 : argv[0];
	if (argc == 1 && !strcmp(name, "next")) {
		FILE *console = fopen("/dev/console", "w");

		if (console) {
			fprintf(console, "\nplanted: %s\n", spoil());
			fclose(console);
		}
	}
	execv(REAL, argv);
	perror(REAL);
	return 1;
}
