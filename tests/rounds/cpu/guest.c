// SPDX-License-Identifier: Apache-2.0
// The one program of the machine in tests/rounds/cpu.sh, run by its kernel straight from the machine's assets.
// On every processor a program and a timer of their own count up, and the disk, the console and one connection each
// have a number of their own. Every number lies in one page of memory: so it can be read out of a machine that stands
// still, and whatever is said later with a larger number was made after that moment.
//
//   root <port> <busy: 0 or 1>     the far end calls this port
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <immintrin.h>
#include <linux/hw_breakpoint.h>
#include <linux/perf_event.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/timerfd.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef _Atomic u64 count;

enum { PAGE = 4096, MOST = 32, BLOCK = 4096, BLOCKS = 4096 };

static u64 mix(u64 x) {
  x = (x ^ x >> 30) * 0xbf58476d1ce4e5b9ull;
  x = (x ^ x >> 27) * 0x94d049bb133111ebull;
  return x ^ x >> 31;
}

// Read by numbers.rs, which knows this order.
static struct {
  u64 mark[2], name, processors;
  count sent, got, lines, disk;
  count work[MOST], tick[MOST], holds[MOST];
} *shown;
// The processor time of the program of each processor.
static clockid_t used_by[MOST];

static count bad_registers, bad_rights, bad_traps, bad_blocks, bad_words, bad_alarms, late[MOST];
// Traps that are no hit of a watched word. The kernel counts those itself, and sends no signal for them.
static count odd;
// The alarm that rang latest after it was due: both by the machine's own time.
static count alarms, due, rang;
static int processors, busy, far, disk;

static u64 clock_ns(clockid_t which) {
  struct timespec t;
  clock_gettime(which, &t);
  return t.tv_sec * 1000000000ull + t.tv_nsec;
}

static void nap(u64 ns) { nanosleep(&(struct timespec){ns / 1000000000, ns % 1000000000}, 0); }

static struct termios raw;

static void say(const char *line, int bytes) {
  for (ssize_t done; bytes > 0; line += done, bytes -= done)
    if ((done = write(1, line, bytes)) <= 0) return;
}

__attribute__((format(printf, 1, 2))) static int tell(const char *format, ...) {
  char line[256] = "guest: ";
  va_list values;
  va_start(values, format);
  int bytes = 7 + vsnprintf(line + 7, sizeof line - 8, format, values);
  va_end(values);
  if (bytes > (int)sizeof line - 2) bytes = sizeof line - 2;
  line[bytes] = '\n';
  say(line, bytes + 1);
  return bytes;
}

// The registers: all of them get values that only this processor has at this turn, stay loaded for a while, and are
// looked at again. A server that crashes meanwhile stops the processor with them in it.

struct registers { _Alignas(64) u64 vector[32][8], mask[8], general[8]; };

#define IN(n) "vmovdqu64 " #n "*64(%[in]), %%zmm" #n "\n"
#define OUT(n) "vmovdqu64 %%zmm" #n ", " #n "*64(%[out])\n"
#define IN_HALF(n) "vmovdqu " #n "*64(%[in]), %%ymm" #n "\n"
#define OUT_HALF(n) "vmovdqu %%ymm" #n ", " #n "*64(%[out])\n"
#define MASK_IN(n) "kmovq 2048+" #n "*8(%[in]), %%k" #n "\n"
#define MASK_OUT(n) "kmovq %%k" #n ", 2048+" #n "*8(%[out])\n"
#define EIGHT(x) x(0) x(1) x(2) x(3) x(4) x(5) x(6) x(7)
#define SIXTEEN(x) EIGHT(x) x(8) x(9) x(10) x(11) x(12) x(13) x(14) x(15)
#define ALL(x) SIXTEEN(x) x(16) x(17) x(18) x(19) x(20) x(21) x(22) x(23) x(24) x(25) x(26) x(27) x(28) x(29) x(30) x(31)
#define SPIN \
  "mov 2112(%[in]), %%r8\nmov 2120(%[in]), %%r9\nmov 2128(%[in]), %%r10\nmov 2136(%[in]), %%r11\n" \
  "mov 2144(%[in]), %%r12\nmov 2152(%[in]), %%r13\nmov 2160(%[in]), %%r14\nmov 2168(%[in]), %%r15\n" \
  "1: test $0xffff, %[spins]\njnz 2f\nmovq $1, (%[watched])\n2: dec %[spins]\njnz 1b\n" \
  "mov %%r8, 2112(%[out])\nmov %%r9, 2120(%[out])\nmov %%r10, 2128(%[out])\nmov %%r11, 2136(%[out])\n" \
  "mov %%r12, 2144(%[out])\nmov %%r13, 2152(%[out])\nmov %%r14, 2160(%[out])\nmov %%r15, 2168(%[out])\n"
#define CLOBBERED "memory", "cc", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15", "xmm0", "xmm1", "xmm2", "xmm3", \
  "xmm4", "xmm5", "xmm6", "xmm7", "xmm8", "xmm9", "xmm10", "xmm11", "xmm12", "xmm13", "xmm14", "xmm15"

__attribute__((target("avx512f,avx512bw"))) static void hold_wide(const struct registers *in, struct registers *out, u64 *watched, u64 spins) {
  __asm__ volatile(ALL(IN) EIGHT(MASK_IN) SPIN ALL(OUT) EIGHT(MASK_OUT) : [spins] "+c"(spins) : [in] "a"(in), [out] "d"(out), [watched] "D"(watched)
    : CLOBBERED, "k1", "k2", "k3", "k4", "k5", "k6", "k7", "xmm16", "xmm17", "xmm18", "xmm19", "xmm20", "xmm21", "xmm22",
      "xmm23", "xmm24", "xmm25", "xmm26", "xmm27", "xmm28", "xmm29", "xmm30", "xmm31");
}

__attribute__((target("avx2"))) static void hold_half(const struct registers *in, struct registers *out, u64 *watched, u64 spins) {
  __asm__ volatile(SIXTEEN(IN_HALF) SPIN SIXTEEN(OUT_HALF) : [spins] "+c"(spins) : [in] "a"(in), [out] "d"(out), [watched] "D"(watched) : CLOBBERED);
}

// The program's own rights to pages with a key (PKRU). Pages without one, which is all of ours, are never locked.
static int has_rights(void) {
  u32 a = 7, b, c = 0, d;
  __asm__ volatile("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d));
  return c >> 4 & 1;
}
static void put_rights(u32 rights) { __asm__ volatile("wrpkru" : : "a"(rights), "c"(0), "d"(0)); }
static u32 rights(void) {
  u32 a, d;
  __asm__ volatile("rdpkru" : "=a"(a), "=d"(d) : "c"(0));
  return a;
}

// The processor's debug registers: it traps at each write to this word, and the kernel counts.
static int watch(u64 *word) {
  struct perf_event_attr what = {.type = PERF_TYPE_BREAKPOINT, .size = sizeof what, .bp_type = HW_BREAKPOINT_W,
    .bp_addr = (u64)word, .bp_len = HW_BREAKPOINT_LEN_8, .exclude_kernel = 1, .exclude_hv = 1};
  return syscall(SYS_perf_event_open, &what, 0, -1, -1, 0);
}

static void trapped_by_nobody(int signal, siginfo_t *what, void *place) {
  (void)signal;
  if (odd++ < 20)
    tell("TRAP %llu that nobody asked for: code %d at %llx on processor %d", (unsigned long long)odd, what->si_code,
      (unsigned long long)((ucontext_t *)place)->uc_mcontext.gregs[REG_RIP], sched_getcpu());
}

static void *worker(void *number) {
  int at = (int)(intptr_t)number;
  static struct registers all[MOST][2];
  static _Alignas(64) u64 watched[MOST][8];
  struct registers *in = &all[at][0], *out = &all[at][1];
  int wide = __builtin_cpu_supports("avx512f") && __builtin_cpu_supports("avx512bw"), locks = has_rights();
  int traps = getenv("unwatched") ? -1 : watch(watched[at]);
  u64 spins = busy ? 6000000 : 1500000, trapped = 0, was = 0;
  if (traps < 0 && !getenv("unwatched")) tell("NOT WATCHED processor %d errno %d", at, errno);
  if (at == 0) tell("registers: %s, %s", wide ? "zmm and masks" : "ymm", locks ? "rights" : "no rights");
  // How results are rounded is a setting that each program has for itself.
  _mm_setcsr(_MM_MASK_MASK | (at & 3) << 13);
  for (u64 turn = 1;; turn++) {
    u64 *words = (u64 *)in, *back = (u64 *)out;
    memset(in, 0, sizeof *in);
    for (int i = 0; i < 32; i++)
      for (int j = 0; j < (wide ? 8 : i < 16 ? 4 : 0); j++) in->vector[i][j] = mix(turn << 20 ^ at << 12 ^ i << 4 ^ j);
    for (int i = 0; i < 8; i++) in->mask[i] = wide ? mix(turn ^ i) : 0, in->general[i] = mix(turn << 8 ^ i ^ at << 4);
    memset(out, 0, sizeof *out);
    u32 locked = mix(turn ^ at << 20) & ~3u;
    if (locks) put_rights(locked);
    shown->holds[at] = 1;
    (wide ? hold_wide : hold_half)(in, out, watched[at], spins);
    shown->holds[at] = 0;
    u32 found = locks ? rights() : locked;
    if (locks) put_rights(0x55555554);
    int wrong = (_mm_getcsr() & _MM_ROUND_MASK) != (unsigned)(at & 3) << 13;
    for (unsigned i = 0; i < sizeof *in / 8; i++) wrong += words[i] != back[i];
    if (wrong) {
      bad_registers += wrong;
      tell("REGISTERS of processor %d turn %llu: %d wrong", at, (unsigned long long)turn, wrong);
    }
    if (found != locked) {
      bad_rights++;
      tell("RIGHTS of processor %d turn %llu: %x and not %x", at, (unsigned long long)turn, found, locked);
    }
    trapped += spins >> 16;
    if (traps >= 0 && read(traps, &was, 8) == 8 && was != trapped) {
      bad_traps++;
      tell("WATCH of processor %d turn %llu: trapped %llu times of %llu", at, (unsigned long long)turn,
        (unsigned long long)was, (unsigned long long)trapped);
      trapped = was;
    }
    if (sched_getcpu() != at) tell("PLACE: the program of processor %d ran on %d", at, sched_getcpu());
    shown->work[at]++;
    if (!busy) nap(10000000);
  }
  return number;
}

// It is asleep on its own processor, which nothing but that processor's own timer ends (timer_migration is 0).
static void *ticker(void *number) {
  int at = (int)(intptr_t)number;
  struct timespec next;
  clock_gettime(CLOCK_MONOTONIC, &next);
  for (;;) {
    if ((next.tv_nsec += 5000000) >= 1000000000) next.tv_sec++, next.tv_nsec -= 1000000000;
    clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next, 0);
    u64 was = clock_ns(CLOCK_MONOTONIC) - (next.tv_sec * 1000000000ull + next.tv_nsec);
    if (was > late[at]) late[at] = was;
    shown->tick[at]++;
  }
  return number;
}

// Alarms, each set for once, 40 ms apart. The last one is due in more than half a second, so there are some to come at a crash
// of the server, also when this program has waited long for a processor.
static void *alarms_of_one(void *unused) {
  enum { AHEAD = 16, APART = 40000000 };
  int clocks[AHEAD];
  u64 at[AHEAD], last = 0;
  for (int i = 0; i < AHEAD; i++) clocks[i] = -1;
  for (u64 turn = 0;; turn++) {
    int i = turn % AHEAD, failed = 0;
    if (clocks[i] < 0) {
      clocks[i] = timerfd_create(CLOCK_MONOTONIC, TFD_NONBLOCK);
    } else {
      u64 times = 0, more = 0;
      failed |= poll(&(struct pollfd){.fd = clocks[i], .events = POLLIN}, 1, 10000) != 1;
      u64 now = clock_ns(CLOCK_MONOTONIC);
      failed |= read(clocks[i], &times, 8) != 8;
      nap(1000000);
      failed |= read(clocks[i], &more, 8) != -1;
      if (failed || times != 1 || now < at[i]) {
        bad_alarms++;
        tell("ALARM %llu: rang %llu times and %llu more, %lld ns after it was due", (unsigned long long)alarms,
          (unsigned long long)times, (unsigned long long)more, (long long)(now - at[i]));
      }
      if (now - at[i] > rang - due) {
        due = at[i];
        rang = now;
      }
      alarms++;
    }
    u64 soon = clock_ns(CLOCK_MONOTONIC);
    last = at[i] = (last > soon ? last : soon) + APART;
    struct itimerspec once = {.it_value = {last / 1000000000, last % 1000000000}};
    if (timerfd_settime(clocks[i], TFD_TIMER_ABSTIME, &once, 0)) {
      bad_alarms++;
      tell("ALARM %llu: not set, errno %d", (unsigned long long)alarms, errno);
    }
  }
  return unused;
}

// The disk: each block is written with a number, made lasting, and read back.
static void *writer(void *unused) {
  u64 *block = aligned_alloc(PAGE, BLOCK);
  for (u64 turn = 1;; turn++) {
    off_t place = (off_t)(turn % BLOCKS) * BLOCK;
    for (int i = 0; i < BLOCK / 8; i++) block[i] = mix(turn << 16 ^ i);
    int failed = pwrite(disk, block, BLOCK, place) != BLOCK || fdatasync(disk);
    memset(block, 0xee, BLOCK);
    failed = failed || pread(disk, block, BLOCK, place) != BLOCK;
    int wrong = 0;
    for (int i = 0; i < BLOCK / 8; i++) wrong += block[i] != mix(turn << 16 ^ i);
    if (failed || wrong) {
      bad_blocks++;
      tell("DISK turn %llu: %d words wrong, errno %d", (unsigned long long)turn, wrong, failed ? errno : 0);
    }
    shown->disk++;
    if (!busy) nap(10000000);
  }
  return unused;
}

// The far end answers each line with its number and the time it has there.
static void *listener(void *unused) {
  FILE *from = fdopen(dup(far), "r");
  char line[256];
  while (fgets(line, sizeof line, from)) {
    u64 number = strtoull(line, 0, 10);
    if (number != shown->got + 1) {
      bad_words++;
      tell("NET wanted %llu got %llu", (unsigned long long)shown->got + 1, (unsigned long long)number);
    }
    shown->got = number;
  }
  bad_words++;
  tell("NET the connection ended, errno %d", errno);
  return unused;
}

static pthread_t go(void *(*program)(void *), int at) {
  pthread_t thread;
  pthread_attr_t how;
  pthread_attr_init(&how);
  if (at >= 0) {
    cpu_set_t only;
    CPU_ZERO(&only);
    CPU_SET(at, &only);
    pthread_attr_setaffinity_np(&how, sizeof only, &only);
  }
  if (pthread_create(&thread, &how, program, (void *)(intptr_t)at)) tell("NO THREAD errno %d", errno);
  return thread;
}

static int text(const char *path, char *into, int room) {
  int file = open(path, O_RDONLY), all = 0;
  for (ssize_t got; file >= 0 && all < room - 1 && (got = read(file, into + all, room - 1 - all)) > 0;) all += got;
  if (file >= 0) close(file);
  into[all] = 0;
  return all;
}

// How often each processor's own timer struck, as the kernel counts it.
static int struck(char *out, int room) {
  static char all[65536];
  text("/proc/interrupts", all, sizeof all);
  char *line = strstr(all, "LOC:");
  int bytes = 0;
  if (line) line += 4;
  for (int i = 0; i < processors; i++) {
    u64 value = line ? strtoull(line, &line, 10) : 0;
    bytes += snprintf(out + bytes, room - bytes, "%s%llu", i ? "," : " struck=", (unsigned long long)value);
  }
  return bytes;
}

// The processor time of all of this as /proc says it, in the kernel's own unit of 10 ms.
static u64 charged(void) {
  static char all[4096];
  text("/proc/self/stat", all, sizeof all);
  char *word = strrchr(all, ')');
  for (int i = 2; word && i < 14; i++) word = strchr(word + 1, ' ');
  if (!word) return 0;
  u64 user = strtoull(word, &word, 10);
  return user + strtoull(word, 0, 10);
}

static int row(char *out, int room, const char *name, count *values, u64 by) {
  int bytes = 0;
  for (int i = 0; i < processors; i++)
    bytes += snprintf(out + bytes, room - bytes, "%s%s%llu", i ? "," : name, i ? "" : "=", (unsigned long long)(values[i] / by));
  return bytes;
}

static int status(char *out, int room) {
  char clock[32];
  int length = text("/sys/devices/system/clocksource/clocksource0/current_clocksource", clock, sizeof clock);
  if (length) clock[length - 1] = 0;
#define N(value) (unsigned long long)(value)
  int bytes = snprintf(out, room, "me=%llx clock=%s used=%llu stat=%llu disk=%llu got=%llu bad_registers=%llu bad_rights=%llu bad_traps=%llu bad_blocks=%llu bad_words=%llu bad_alarms=%llu alarms=%llu due=%llu rang=%llu odd=%llu ",
    N(shown->name), clock, N(clock_ns(CLOCK_PROCESS_CPUTIME_ID) / 1000), N(charged()), N(shown->disk), N(shown->got), N(bad_registers),
    N(bad_rights), N(bad_traps), N(bad_blocks), N(bad_words), N(bad_alarms), N(alarms), N(due), N(rang), N(odd));
  // Only on this branch: what this end of the connection waits for, and how often it has sent it again.
  struct tcp_info wire = {0};
  getsockopt(far, IPPROTO_TCP, TCP_INFO, &wire, &(socklen_t){sizeof wire});
  bytes += snprintf(out + bytes, room - bytes, "unacked=%u backoff=%u resent=%u rto_us=%u heard_ms=%u ", wire.tcpi_unacked, wire.tcpi_backoff,
    wire.tcpi_total_retrans, wire.tcpi_rto, wire.tcpi_last_ack_recv);
  bytes += row(out + bytes, room - bytes, "work", shown->work, 1);
  bytes += row(out + bytes, room - bytes, " tick", shown->tick, 1);
  bytes += row(out + bytes, room - bytes, " late", late, 1000);
  count ran[MOST];
  for (int i = 0; i < processors; i++) ran[i] = clock_ns(used_by[i]);
  bytes += row(out + bytes, room - bytes, " ran", ran, 1000);
  bytes += struck(out + bytes, room - bytes);
  // The three clocks one after the other, as late as possible.
  u64 date = clock_ns(CLOCK_REALTIME), up = clock_ns(CLOCK_MONOTONIC), own = clock_ns(CLOCK_MONOTONIC_RAW);
  return bytes + snprintf(out + bytes, room - bytes, " date=%llu up=%llu own=%llu\n", N(date), N(up), N(own));
}

static void console(void) {
  mount("dev", "/services", "devtmpfs", 0, 0);
  int port = open("/services/ttyS0", O_RDWR | O_NOCTTY);
  tcgetattr(port, &raw);
  cfmakeraw(&raw);
  raw.c_oflag |= OPOST | ONLCR;
  tcsetattr(port, TCSANOW, &raw);
  for (int i = 0; i < 3; i++) dup2(port, i);
}

static void set(const char *path, const char *value) {
  int file = open(path, O_WRONLY);
  if (file < 0 || write(file, value, strlen(value)) < 0) tell("NOT SET %s errno %d", path, errno);
  if (file >= 0) close(file);
}

int main(int argc, char **given) {
  if (argc != 3) return 2;
  console();
  if (mount("proc", "/proc", "proc", 0, 0) || mount("sys", "/sys", "sysfs", 0, 0)) tell("NO MOUNT errno %d", errno);
  set("/proc/sys/kernel/timer_migration", "0");
  sigaction(SIGTRAP, &(struct sigaction){.sa_sigaction = trapped_by_nobody, .sa_flags = SA_SIGINFO | SA_RESTART}, 0);
  busy = atoi(given[2]);
  processors = sysconf(_SC_NPROCESSORS_ONLN);
  if (processors > MOST) return 3;
  shown = mmap(0, PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_LOCKED, -1, 0);
  if (getrandom(&shown->name, sizeof shown->name, 0) != sizeof shown->name) return 3;
  shown->processors = processors;
  disk = open("/services/vda", O_RDWR | O_DIRECT);
  if (disk < 0) {
    tell("NO DISK errno %d", errno);
    return 4;
  }
  struct sockaddr_in here = {.sin_family = AF_INET, .sin_port = htons(atoi(given[1]))};
  int door = socket(AF_INET, SOCK_STREAM, 0), at_once = 1;
  if (bind(door, (void *)&here, sizeof here) || listen(door, 1)) tell("NO DOOR errno %d", errno);
  tell("waits for the far end");
  far = accept(door, 0, 0);
  if (far < 0) {
    tell("NO FAR END errno %d", errno);
    return 5;
  }
  setsockopt(far, IPPROTO_TCP, TCP_NODELAY, &at_once, sizeof at_once);
  // Worked out here, so that these two words are nowhere else in memory.
  shown->mark[0] = mix(0x6d61726b), shown->mark[1] = mix(0x6e756d62);
  for (int i = 0; i < processors; i++) {
    pthread_getcpuclockid(go(worker, i), &used_by[i]);
    go(ticker, i);
  }
  go(writer, -1), go(listener, -1), go(alarms_of_one, -1);
  static char line[4096];
  for (u64 turn = 0;; turn++, nap(20000000)) {
    int bytes = snprintf(line, sizeof line, "n=%llu ", (unsigned long long)shown->sent + 1);
    bytes += status(line + bytes, sizeof line - bytes);
    if (send(far, line, bytes, MSG_NOSIGNAL) != bytes) {
      bad_words++;
      tell("NET send errno %d", errno);
      sleep(1);
    }
    shown->sent++;
    if (turn % 10) continue;
    bytes = snprintf(line, sizeof line, "guest: line=%llu ", (unsigned long long)shown->lines + 1);
    bytes += status(line + bytes, sizeof line - bytes);
    say(line, bytes);
    shown->lines++;
  }
}
