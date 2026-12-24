// SPDX-License-Identifier: Apache-2.0
// The one program of the machine in tests/rounds/monitor.sh, run by its kernel straight from the machine's assets.
// It works on its memory, its disk, a connection, its serial port and vsock at once, and knows at every moment what each
// of them has to hold. Whatever is lost, doubled or changed is counted and said; nothing is repaired.
//
//   root <address> <port> <disk threads> <pause between two requests, us> <from one reset of its disk to the next, ms, 0 for
//       none>                                                                 in the machine
//   root chain <steps>                                                        on the server: the chain worked out afresh
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/vm_sockets.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/io.h>
#include <sys/mount.h>
#include <sys/random.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/sysinfo.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef _Atomic u64 count;

enum { PAGE = 4096, WORDS = PAGE / 8, PAGES = 8192, SLOTS = 64, SLOT = 65536, MOST = 64, TYPED = 251, CALLS = 7410 };

static u64 mix(u64 x) {
  x = (x ^ x >> 30) * 0xbf58476d1ce4e5b9ull;
  x = (x ^ x >> 27) * 0x94d049bb133111ebull;
  return x ^ x >> 31;
}

static u64 now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec * 1000000000ull + t.tv_nsec;
}

#define SAY(format, ...) (printf("guest: " format "\n", ##__VA_ARGS__), fflush(stdout))

// Memory: each step reads a page picked by the chain so far, checks every word, mixes it in, and fills the page anew.

static u64 *memory, tag[PAGES], chain = 0x1234;
static count steps, bad_memory;
static pthread_mutex_t chain_lock = PTHREAD_MUTEX_INITIALIZER;

static void fill(u64 page) {
  for (int i = 0; i < WORDS; i++) memory[page * WORDS + i] = mix(tag[page] + i);
}

static u64 wrong_words(u64 page) {
  u64 wrong = 0;
  for (int i = 0; i < WORDS; i++) wrong += memory[page * WORDS + i] != mix(tag[page] + i);
  return wrong;
}

static void chain_begin(void) {
  memory = aligned_alloc(PAGE, (size_t)PAGES * PAGE);
  for (u64 page = 0; page < PAGES; page++) {
    tag[page] = page * 1000003;
    fill(page);
  }
}

static void chain_step(void) {
  u64 page = mix(chain) % PAGES, sum = 0;
  bad_memory += wrong_words(page);
  for (int i = 0; i < WORDS; i++) sum = mix(sum ^ memory[page * WORDS + i]);
  tag[page] = chain = mix(chain ^ sum);
  fill(page);
  steps++;
}

static void *chainer(void *unused) {
  for (;; usleep(500)) {
    pthread_mutex_lock(&chain_lock);
    for (int i = 0; i < 16; i++) chain_step();
    pthread_mutex_unlock(&chain_lock);
  }
  return unused;
}

// The disk: each thread has slots of its own and knows how often it wrote each. A block says thread, slot, turn and place.

static int disk, disks;
static unsigned pause_us;
static u64 turn[MOST][SLOTS];
static count since[MOST + 1], writes, reads, flushes, bad_blocks, disk_errors, longest;
static _Atomic int want_rest, resting;
static pthread_mutex_t rest_lock = PTHREAD_MUTEX_INITIALIZER;

static u32 length(int slot) { return (u32[]){4096, 16384, 65536, 8192}[slot & 3]; }
static off_t place(int thread, int slot) { return ((off_t)thread * SLOTS + slot) * SLOT; }
static u64 word(int thread, int slot, u64 turn, u32 i) {
  return turn ? mix((u64)thread << 56 ^ (u64)slot << 44 ^ turn << 16 ^ i) : 0;
}

static void begins(int thread) { since[thread] = now(); }

static void ends(int thread) {
  u64 took = now() - since[thread], most = longest;
  while (took > most && !atomic_compare_exchange_weak(&longest, &most, took)) {}
  since[thread] = 0;
}

static void rest(void) {
  if (!want_rest) return;
  resting++;
  while (want_rest) usleep(1000);
  resting--;
}

static void check_block(u64 *block, int thread, int slot, const char *when) {
  u32 bytes = length(slot), wrong = 0;
  memset(block, 0xee, bytes);
  ssize_t got = pread(disk, block, bytes, place(thread, slot));
  if (got != bytes) {
    disk_errors++;
    SAY("DISK read %s thread %d slot %d gave %zd errno %d", when, thread, slot, got, errno);
    return;
  }
  for (u32 i = 0; i < bytes / 8; i++) wrong += block[i] != word(thread, slot, turn[thread][slot], i);
  if (!wrong) return;
  bad_blocks++;
  SAY("DISK WRONG %s thread %d slot %d turn %llu: %u words", when, thread, slot, (unsigned long long)turn[thread][slot], wrong);
}

// A disk that the machine wrote to before it restarted itself: every slot is written anew, with turns it never had.
static void take_over(void) {
  u64 *block = aligned_alloc(PAGE, SLOT), used = 0, from = 0;
  for (int at = 0; at < disks * SLOTS; at++, used |= *block)
    if (pread(disk, block, PAGE, place(0, at)) != PAGE) {
      disk_errors++;
      SAY("DISK read of slot %d errno %d", at, errno);
    }
  if (used && getrandom(&from, 5, 0) != 5) SAY("NO RANDOM errno %d", errno);
  for (int at = 0; used && at < disks * SLOTS; at++) {
    int thread = at / SLOTS, slot = at % SLOTS;
    turn[thread][slot] = from | 1ull << 40;
    for (u32 i = 0; i < length(slot) / 8; i++) block[i] = word(thread, slot, turn[thread][slot], i);
    if (pwrite(disk, block, length(slot), place(thread, slot)) != length(slot)) {
      disk_errors++;
      SAY("DISK write of slot %d errno %d", at, errno);
    }
  }
  free(block);
}

static void *worker(void *number) {
  int thread = (int)(intptr_t)number;
  u64 pick = mix(thread * 7919 + now()), *block = aligned_alloc(PAGE, SLOT);
  for (;; pick = mix(pick + 1)) {
    int slot = pick % SLOTS;
    rest();
    begins(thread);
    if ((pick >> 20) % 100 < 60) {
      u32 bytes = length(slot);
      for (u32 i = 0; i < bytes / 8; i++) block[i] = word(thread, slot, turn[thread][slot] + 1, i);
      ssize_t put = pwrite(disk, block, bytes, place(thread, slot));
      if (put != bytes) {
        disk_errors++;
        SAY("DISK write thread %d slot %d gave %zd errno %d", thread, slot, put, errno);
      }
      turn[thread][slot]++;
      writes++;
    } else {
      check_block(block, thread, slot, "in passing");
      reads++;
    }
    ends(thread);
    if (pause_us) usleep(mix(pick + 7) % pause_us);
  }
  return number;
}

static void *flusher(void *unused) {
  for (;; usleep(5000)) {
    rest();
    begins(disks);
    if (fdatasync(disk)) {
      disk_errors++;
      SAY("DISK flush errno %d", errno);
    }
    flushes++;
    ends(disks);
  }
  return unused;
}

// Has every thread of the disk rest until `on_with_it`, and says how many do not.
static long all_rest(void) {
  pthread_mutex_lock(&rest_lock);
  want_rest = 1;
  for (u64 begun = now(); resting <= disks && now() - begun < 12000000000ull;) usleep(1000);
  return disks + 1 - resting;
}

static void on_with_it(void) {
  want_rest = 0;
  pthread_mutex_unlock(&rest_lock);
}

// The driver lets the disk go, which resets it, and takes it again: `off` in between.
static count resets, off;

static int tell_driver(const char *what, const char *device) {
  char path[64];
  snprintf(path, sizeof path, "/sys/bus/virtio/drivers/virtio_blk/%s", what);
  int file = open(path, O_WRONLY);
  int told = file >= 0 && write(file, device, strlen(device)) > 0;
  if (!told) SAY("DISK %s %s errno %d", what, device, errno);
  if (file >= 0) close(file);
  return told;
}

static void *resetter(void *every_ms) {
  char device[256] = "";
  if (readlink("/sys/block/vda/device", device, sizeof device - 1) < 0) return SAY("DISK has no driver, errno %d", errno), every_ms;
  char *name = strrchr(device, '/') + 1;
  for (;;) {
    usleep((intptr_t)every_ms * 1000);
    if (!all_rest()) {
      close(disk);
      if (tell_driver("unbind", name)) {
        off = 1;
        usleep((intptr_t)every_ms * 1000);
        tell_driver("bind", name);
      }
      while ((disk = open("/services/vda", O_RDWR | O_DIRECT)) < 0) usleep(1000);
      off = 0;
      resets++;
    }
    on_with_it();
  }
}

// The connection: frames both ways, each with its number and a sum over its body.

struct head { u64 number; u32 bytes, kind; u64 sum; };
enum { LOAD, CHECK, CHECKED, STATUS = 4, BODY = 8192 };

static int far;
static u64 sent_frames;
static count received, bad_frames, checks_wanted;
static pthread_mutex_t sending = PTHREAD_MUTEX_INITIALIZER;

static u64 sum(const unsigned char *body, u32 bytes, u64 salt) {
  u64 hash = mix(salt ^ bytes), eight;
  for (; bytes >= 8; body += 8, bytes -= 8) memcpy(&eight, body, 8), hash = mix(hash ^ eight);
  while (bytes--) hash = mix(hash ^ *body++);
  return hash;
}

static int whole(int out, void *at, size_t bytes) {
  for (char *next = at; bytes;) {
    ssize_t done = out ? send(far, next, bytes, MSG_NOSIGNAL) : recv(far, next, bytes, 0);
    if (done < 0 && errno == EINTR) continue;
    if (done <= 0) {
      bad_frames++;
      SAY("NET %s gave %zd errno %d", out ? "send" : "recv", done, errno);
      return 0;
    }
    next += done, bytes -= done;
  }
  return 1;
}

static int tell(u32 kind, const void *body, u32 bytes) {
  static unsigned char frame[sizeof(struct head) + BODY];
  pthread_mutex_lock(&sending);
  struct head head = {sent_frames++, bytes, kind, 0};
  head.sum = sum(body, bytes, head.number ^ kind);
  memcpy(frame, &head, sizeof head);
  memcpy(frame + sizeof head, body, bytes);
  int done = whole(1, frame, sizeof head + bytes);
  pthread_mutex_unlock(&sending);
  return done;
}

static void *sender(void *unused) {
  unsigned char body[BODY];
  for (u64 i = 0, pick = 99;; i++) {
    pick = mix(pick + i);
    u32 bytes = 16 + pick % 8000;
    memset(body, (int)pick, bytes);
    if (!tell(LOAD, body, bytes)) return unused;
    if (i % 16 == 15) usleep(500);
  }
}

static void *receiver(void *unused) {
  static unsigned char body[BODY];
  for (u64 wanted = 0;; received++) {
    struct head head;
    if (!whole(0, &head, sizeof head)) return unused;
    if (head.bytes > BODY || !whole(0, body, head.bytes)) {
      bad_frames++;
      SAY("NET a frame of %u bytes", head.bytes);
      return unused;
    }
    if (head.number != wanted || head.sum != sum(body, head.bytes, head.number ^ head.kind)) {
      bad_frames++;
      SAY("NET wanted %llu got %llu", (unsigned long long)wanted, (unsigned long long)head.number);
    }
    wanted = head.number + 1;
    if (head.kind == CHECK) checks_wanted++;
  }
}

// The serial port: what is typed counts up, so a byte that is lost or comes twice shows. Two bytes are no part of that:
// at one the machine restarts itself in order, at the other at once, as after a panic: no device is told.

enum { BREAKS = 254, RESTARTS = 255, KEYBOARD = 0x64, RESET = 0xfe };
static count typed, bad_typed;

static void *typist(void *unused) {
  unsigned char bytes[256];
  for (;;) {
    ssize_t got = read(0, bytes, sizeof bytes);
    for (ssize_t i = 0; i < got; i++) {
      if (bytes[i] == RESTARTS) reboot(RB_AUTOBOOT);
      if (bytes[i] == BREAKS) {
        if (ioperm(KEYBOARD, 1, 1)) SAY("RESET errno %d", errno);
        else outb(RESET, KEYBOARD);
      }
      if (bytes[i] != typed % TYPED) {
        bad_typed++;
        SAY("SERIAL byte %llu is %u", (unsigned long long)typed, bytes[i]);
      }
      typed++;
    }
    if (got <= 0) usleep(1000);
  }
  return unused;
}

// vsock: a caller is taken and listened to until it goes away.

static count calls, calls_ended;

static void *listener(void *unused) {
  struct sockaddr_vm here = {.svm_family = AF_VSOCK, .svm_port = CALLS, .svm_cid = VMADDR_CID_ANY};
  int door = socket(AF_VSOCK, SOCK_STREAM, 0), caller;
  char bytes[4096];
  if (door < 0 || bind(door, (void *)&here, sizeof here) || listen(door, 8)) return SAY("VSOCK errno %d", errno), unused;
  while ((caller = accept(door, 0, 0)) >= 0) {
    calls++;
    while (recv(caller, bytes, sizeof bytes, 0) > 0) {}
    calls_ended++;
    close(caller);
  }
  return unused;
}

// What the machine says of itself.

static count ticks;
static char me[17];

static void *ticker(void *unused) {
  for (;; ticks++) usleep(1000);
  return unused;
}

static int status(char *out, size_t room, long still, long checked) {
  u64 at = now(), oldest = 0;
  struct sysinfo system;
  cpu_set_t processors;
  for (int i = 0; i <= disks; i++) {
    u64 begun = since[i];
    if (begun && at > begun && at - begun > oldest) oldest = at - begun;
  }
  sysinfo(&system);
  sched_getaffinity(0, sizeof processors, &processors);
  pthread_mutex_lock(&chain_lock);
  u64 made = steps, sum = chain;
  pthread_mutex_unlock(&chain_lock);
#define N(value) (unsigned long long)(value)
  return snprintf(out, room, "me=%s at_us=%llu ticks=%llu writes=%llu reads=%llu flushes=%llu bad_blocks=%llu disk_errors=%llu "
    "oldest_us=%llu longest_us=%llu still=%ld checked=%ld steps=%llu chain=%llx bad_memory=%llu received=%llu bad_frames=%llu "
    "typed=%llu bad_typed=%llu calls=%llu calls_ended=%llu memory=%llu processors=%d resets=%llu off=%llu", me, N(at / 1000), N(ticks), N(writes),
    N(reads), N(flushes), N(bad_blocks), N(disk_errors), N(oldest / 1000), N(longest / 1000), still, checked, N(made), N(sum),
    N(bad_memory), N(received), N(bad_frames), N(typed), N(bad_typed), N(calls), N(calls_ended), N(system.totalram) * system.mem_unit,
    CPU_COUNT(&processors), N(resets), N(off));
}

// Asked by the far end: every thread of the disk rests, then every slot and all of the memory is read again.
static void *checker(void *unused) {
  u64 *block = aligned_alloc(PAGE, SLOT);
  char line[1024];
  for (u64 done = 0;; usleep(2000)) {
    if (checks_wanted <= done) continue;
    done++;
    long still = all_rest(), checked = 0;
    for (int thread = 0; !still && thread < disks; thread++)
      for (int slot = 0; slot < SLOTS; slot++, checked++) check_block(block, thread, slot, "at the check");
    pthread_mutex_lock(&chain_lock);
    for (u64 page = 0; page < PAGES; page++) bad_memory += wrong_words(page);
    pthread_mutex_unlock(&chain_lock);
    int bytes = status(line, sizeof line, still, checked);
    on_with_it();
    tell(CHECKED, line, bytes);
    SAY("%s", line);
  }
  return unused;
}

static void go(void *(*program)(void *), intptr_t argument) {
  pthread_t thread;
  pthread_attr_t small;
  pthread_attr_init(&small);
  pthread_attr_setstacksize(&small, 256 << 10);
  if (pthread_create(&thread, &small, program, (void *)argument)) SAY("NO THREAD errno %d", errno);
}

// Linux leaves it to a program to use a processor that came.
static void take_processors(void) {
  for (int i = 1; i < 8; i++) {
    char path[64], is = '1';
    snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/online", i);
    int file = open(path, O_RDWR);
    if (file < 0) continue;
    if (read(file, &is, 1) == 1 && is == '0' && pwrite(file, "1", 1, 0) != 1) SAY("PROCESSOR %d errno %d", i, errno);
    close(file);
  }
}

static void console(void) {
  struct termios raw;
  mount("dev", "/services", "devtmpfs", 0, 0);
  int port = open("/services/ttyS0", O_RDWR | O_NOCTTY);
  tcgetattr(port, &raw);
  cfmakeraw(&raw);
  raw.c_oflag |= OPOST | ONLCR;
  tcsetattr(port, TCSANOW, &raw);
  for (int i = 0; i < 3; i++) dup2(port, i);
}

int main(int count, char **given) {
  chain_begin();
  if (count == 3 && !strcmp(given[1], "chain")) {
    for (u64 wanted = strtoull(given[2], 0, 10); steps < wanted;) chain_step();
    return printf("%llx\n", (unsigned long long)chain), 0;
  }
  if (count != 6) return 2;
  console();
  u64 name;
  if (getrandom(&name, sizeof name, 0) == sizeof name) snprintf(me, sizeof me, "%016llx", (unsigned long long)name);
  disks = atoi(given[3]) < MOST ? atoi(given[3]) : MOST;
  pause_us = atoi(given[4]);
  disk = open("/services/vda", O_RDWR | O_DIRECT);
  if (disk < 0) return SAY("DISK open errno %d", errno), 3;
  take_over();
  struct sockaddr_in to = {.sin_family = AF_INET, .sin_port = htons(atoi(given[2]))};
  inet_pton(AF_INET, given[1], &to.sin_addr);
  int tries = 100, at_once = 1;
  far = socket(AF_INET, SOCK_STREAM, 0);
  while (connect(far, (void *)&to, sizeof to) && --tries) usleep(50000);
  if (!tries) return SAY("NET connect errno %d", errno), 4;
  setsockopt(far, IPPROTO_TCP, TCP_NODELAY, &at_once, sizeof at_once);
  SAY("up");
  go(ticker, 0), go(chainer, 0), go(receiver, 0), go(sender, 0), go(checker, 0), go(typist, 0), go(listener, 0), go(flusher, 0);
  for (int i = 0; i < disks; i++) go(worker, i);
  mount("sys", "/sys", "sysfs", 0, 0);
  if (atoi(given[5])) go(resetter, atoi(given[5]));
  char line[1024];
  for (int i = 0;; i++) {
    usleep(20000);
    take_processors();
    tell(STATUS, line, status(line, sizeof line, 0, 0));
    if (i % 50 == 49) SAY("%s", line);
  }
}
