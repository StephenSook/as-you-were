/* SPDX-FileCopyrightText: 2026 Stephen Sookra
 * SPDX-License-Identifier: Apache-2.0
 */
/* Run inside the guest. The measured interval ends when fsync returns. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static uint64_t now(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC_RAW, &ts))
        exit(2);
    return (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

int main(int argc, char **argv)
{
    unsigned char block[4096];
    char *end;
    if (argc != 2)
        return 2;
    errno = 0;
    long n = strtol(argv[1], &end, 10);
    if (*end || errno || n < 1 || n > 100000)
        return 2;
    uint64_t *samples = calloc(n, sizeof(*samples));
    if (!samples)
        return 2;
    int fd = open("bench.write", O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
    if (fd < 0)
        return 2;
    uint64_t start = now();
    for (long i = 0; i < n; i++) {
        memset(block, i & 255, sizeof(block));
        uint64_t before = now();
        if (write(fd, block, sizeof(block)) != sizeof(block) || fsync(fd))
            return 3;
        samples[i] = now() - before;
    }
    uint64_t elapsed = now() - start;
    if (close(fd))
        return 3;
    printf("%" PRIu64 "\n", elapsed);
    for (long i = 0; i < n; i++)
        printf("%" PRIu64 "\n", samples[i]);
    free(samples);
    return fflush(stdout) != 0;
}
