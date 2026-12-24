// SPDX-License-Identifier: Apache-2.0
// Only on this branch: whether a watched word traps as often as it is written, and whether a trap comes that nobody
// asked for. It needs nothing of this project, so it says what a computer does by itself.   traps <seconds> <processors>
#define _GNU_SOURCE
#include <linux/hw_breakpoint.h>
#include <linux/perf_event.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

static _Atomic unsigned long long odd[8], seconds;
static void nobody(int signal, siginfo_t *what, void *place) {
  (void)signal, (void)place;
  odd[what->si_code & 7]++;
}
static void *one(void *number) {
  int at = (int)(intptr_t)number;
  static _Alignas(64) volatile uint64_t watched[64][8];
  cpu_set_t only;
  CPU_ZERO(&only);
  CPU_SET(at, &only);
  sched_setaffinity(0, sizeof only, &only);
  struct perf_event_attr what = {.type = PERF_TYPE_BREAKPOINT, .size = sizeof what, .bp_type = HW_BREAKPOINT_W,
    .bp_addr = (uint64_t)watched[at], .bp_len = HW_BREAKPOINT_LEN_8, .exclude_kernel = 1, .exclude_hv = 1};
  int traps = syscall(SYS_perf_event_open, &what, 0, -1, -1, 0);
  if (traps < 0) return perror("perf_event_open"), number;
  unsigned long long written = 0, seen = 0;
  for (time_t end = time(0) + seconds; time(0) < end;) {
    for (int i = 0; i < 20; i++, written++) {
      for (volatile int spin = 0; spin < 20000; spin++) {}
      watched[at][0] = i;
    }
    nanosleep(&(struct timespec){.tv_nsec = 1000000}, 0);
  }
  if (read(traps, &seen, 8) != 8) perror("read");
  printf("processor %d: written %llu times, trapped %llu times\n", at, written, seen);
  return 0;
}
int main(int argc, char **given) {
  if (argc != 3) return 2;
  seconds = atoi(given[1]);
  pthread_t all[64];
  int count = atoi(given[2]);
  if (count > 64) return 2;
  sigaction(SIGTRAP, &(struct sigaction){.sa_sigaction = nobody, .sa_flags = SA_SIGINFO | SA_RESTART}, 0);
  for (int i = 0; i < count; i++) pthread_create(&all[i], 0, one, (void *)(intptr_t)i);
  for (int i = 0; i < count; i++) pthread_join(all[i], 0);
  printf("signals that nobody asked for: without a reason %llu, a step %llu, a watched word %llu, others %llu\n",
    odd[1], odd[2], odd[4], odd[0] + odd[3] + odd[5] + odd[6] + odd[7]);
}
