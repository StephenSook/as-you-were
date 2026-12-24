// SPDX-License-Identifier: Apache-2.0
// All that runs in the machine. It draws a number once, when it starts, and counts the questions it was asked since,
// all but "ready".
// Both are only in its memory, so an answer says whether it is the same machine and whether it went on.
#include <arpa/inet.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

enum { MOST = 8, LONGEST = 256 };

static unsigned long long start, count;

static int answer(char *out, int room, const char *question, int length) {
  struct timespec up;
  clock_gettime(CLOCK_MONOTONIC, &up);
  while (length && question[length - 1] == '\n') length--;
  if (length == 5 && !memcmp(question, "ready", 5)) return snprintf(out, room, "ready\n");
  return snprintf(out, room, "%.*s start=%016llx count=%llu up=%lld.%03ld\n", length, question, start, ++count,
                  (long long)up.tv_sec, up.tv_nsec / 1000000);
}

int main(int argc, char **given) {
  if (argc != 2) return 2;
  mount("dev", "/services", "devtmpfs", 0, 0);
  int port = open("/services/ttyS0", O_RDWR | O_NOCTTY);
  for (int i = 0; i < 3; i++) dup2(port, i);
  if (getrandom(&start, sizeof start, 0) != sizeof start) return 3;
  struct sockaddr_in here = {.sin_family = AF_INET, .sin_port = htons(atoi(given[1]))};
  struct pollfd on[2 + MOST];
  for (int i = 0; i < 2 + MOST; i++) on[i] = (struct pollfd){.fd = -1, .events = POLLIN};
  on[0].fd = socket(AF_INET, SOCK_DGRAM, 0);
  on[1].fd = socket(AF_INET, SOCK_STREAM, 0);
  if (bind(on[0].fd, (void *)&here, sizeof here) || bind(on[1].fd, (void *)&here, sizeof here) || listen(on[1].fd, 4))
    return 4;
  printf("guest: start=%016llx\n", start);
  fflush(stdout);
  char in[LONGEST], out[LONGEST + 128];
  for (;;) {
    if (poll(on, 2 + MOST, -1) < 0) return 5;
    if (on[0].revents) {
      struct sockaddr_in who;
      socklen_t size = sizeof who;
      ssize_t got = recvfrom(on[0].fd, in, sizeof in, 0, (void *)&who, &size);
      if (got > 0) sendto(on[0].fd, out, answer(out, sizeof out, in, got), 0, (void *)&who, size);
    }
    if (on[1].revents) {
      int new = accept(on[1].fd, 0, 0), i = 2;
      while (i < 2 + MOST && on[i].fd >= 0) i++;
      if (i < 2 + MOST) on[i].fd = new;
      else close(new);
    }
    for (int i = 2; i < 2 + MOST; i++) {
      if (on[i].fd < 0 || !on[i].revents) continue;
      // The caller sends one short line and waits for its answer.
      ssize_t got = read(on[i].fd, in, sizeof in);
      if (got > 0) {
        int length = answer(out, sizeof out, in, got);
        if (write(on[i].fd, out, length) == length) continue;
      }
      close(on[i].fd);
      on[i].fd = -1;
    }
  }
}
