// SPDX-License-Identifier: Apache-2.0
// Does odd.c see a register that came back wrong? This runs it on KVM as virtax's monitor starts a kernel, without a crash.
// It stops the machine while it holds its registers, changes one of them behind its back, lets it go on, and it has to name
// this one and no other. So it goes through all that the machine says it holds. A stop with nothing changed has to be right.
//
//   try <odd> <seed> [odd-calls|odd-listed]     ends with 0 when each of them was named, and prints what this processor does not have
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/kvm.h>
#include <signal.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;

enum { MEMORY = 64 << 20, MOST = 160, LONG = 200 };

static int machine, processor;
static struct kvm_run *run;
static u8 *memory;
static volatile sig_atomic_t stop;

__attribute__((noreturn, format(printf, 1, 2))) static void fail(const char *format, ...) {
  va_list values;
  va_start(values, format);
  fputs("try: ", stderr);
  vfprintf(stderr, format, values);
  fputc('\n', stderr);
  exit(2);
}

static int ask(int file, unsigned long what, void *with, const char *name) {
  int said = ioctl(file, what, with);
  if (said < 0) fail("%s: %s", name, strerror(errno));
  return said;
}
#define ASK(file, what, with) ask(file, what, (void *)(with), #what)

static void ring(int signal) {
  (void)signal;
  stop = 1;
  run->immediate_exit = 1;
}

static void load(const char *path) {
  int file = open(path, O_RDONLY);
  static u8 all[1 << 20];
  ssize_t bytes = file < 0 ? -1 : read(file, all, sizeof all);
  Elf64_Ehdr *head = (void *)all;
  if (bytes < (ssize_t)sizeof *head || memcmp(all, ELFMAG, SELFMAG)) fail("%s is no ELF", path);
  Elf64_Phdr *part = (void *)(all + head->e_phoff);
  for (int i = 0; i < head->e_phnum; i++) {
    if (part[i].p_type != PT_LOAD) continue;
    if (part[i].p_offset + part[i].p_filesz > (u64)bytes || part[i].p_paddr + part[i].p_memsz > MEMORY) fail("%s does not fit", path);
    memcpy(memory + part[i].p_paddr, all + part[i].p_offset, part[i].p_filesz);
  }
  // What virtax's monitor leaves in the low memory: tables of descriptors and pages, the page for a kernel, its line.
  u64 *gdt = (void *)(memory + 0x500), *pages = (void *)(memory + 0x9000);
  gdt[1] = 0x00af9b000000ffff, gdt[2] = 0x00cf93000000ffff, gdt[3] = 0x008f8b000000ffff;
  pages[0] = 0xa003;
  *(u64 *)(memory + 0xa000) = 0xb003;
  for (u64 i = 0; i < 512; i++) ((u64 *)(memory + 0xb000))[i] = i << 21 | 0x83;
  *(u32 *)(memory + 0x7228) = 0x20000;
  struct kvm_sregs system;
  ASK(processor, KVM_GET_SREGS, &system);
  struct kvm_segment code = {.limit = ~0u, .selector = 8, .type = 11, .present = 1, .s = 1, .l = 1, .g = 1}, data = code, task = code;
  data.selector = 16, data.type = 3, data.l = 0, data.db = 1;
  task.selector = 24, task.type = 11, task.s = 0, task.l = 0;
  system.cs = code, system.tr = task;
  system.ds = system.es = system.fs = system.gs = system.ss = data;
  system.gdt.base = 0x500, system.gdt.limit = 31, system.idt.base = 0x520, system.idt.limit = 7;
  system.cr0 |= 0x80000001, system.cr3 = 0x9000, system.cr4 |= 0x20, system.efer |= 0x500;
  ASK(processor, KVM_SET_SREGS, &system);
  struct kvm_regs registers = {.rflags = 2, .rip = head->e_entry, .rsp = 0x8ff0, .rbp = 0x8ff0, .rsi = 0x7000};
  ASK(processor, KVM_SET_REGS, &registers);
}

static void begin(const char *path, const char *line) {
  int kvm = open("/dev/kvm", O_RDWR | O_CLOEXEC);
  if (kvm < 0) fail("/dev/kvm: %s", strerror(errno));
  machine = ASK(kvm, KVM_CREATE_VM, 0);
  memory = mmap(0, MEMORY, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (memory == MAP_FAILED) fail("no memory");
  ASK(machine, KVM_CREATE_IRQCHIP, 0);
  struct kvm_userspace_memory_region region = {.memory_size = MEMORY, .userspace_addr = (u64)memory};
  ASK(machine, KVM_SET_USER_MEMORY_REGION, &region);
  processor = ASK(machine, KVM_CREATE_VCPU, 0);
  run = mmap(0, ASK(kvm, KVM_GET_VCPU_MMAP_SIZE, 0), PROT_READ | PROT_WRITE, MAP_SHARED, processor, 0);
  if (run == MAP_FAILED) fail("no page of the processor");
  struct kvm_cpuid2 *offered = calloc(1, sizeof *offered + 256 * sizeof *offered->entries);
  offered->nent = 256;
  ASK(kvm, KVM_GET_SUPPORTED_CPUID, offered);
  ASK(processor, KVM_SET_CPUID2, offered);
  load(path);
  strcpy((char *)memory + 0x20000, line);
}

// Runs until the machine has said a line, or the clock rang: then it says nothing.
static const char *next(void) {
  static char line[512];
  static unsigned used;
  static int whole;
  if (whole) whole = used = 0;
  for (;;) {
    if (ioctl(processor, KVM_RUN, 0) < 0) {
      if (errno != EINTR) fail("KVM_RUN: %s", strerror(errno));
      run->immediate_exit = 0;
      if (stop) return 0;
      continue;
    }
    if (run->exit_reason != KVM_EXIT_IO) {
      struct kvm_regs registers;
      ASK(processor, KVM_GET_REGS, &registers);
      fail("the machine ended: exit %u at %llx after: %.*s", run->exit_reason, registers.rip, used, line);
    }
    if (run->io.port != 0x3f8 || run->io.direction != KVM_EXIT_IO_OUT) continue;
    char letter = *((char *)run + run->io.data_offset);
    if (letter != '\n' && used < sizeof line - 1) {
      line[used++] = letter;
      continue;
    }
    line[used] = 0;
    whole = 1;
    if (!strncmp(line, "odd: FAULT", 10)) fail("%s", line);
    return line;
  }
}

static u64 spins[4];
static int calls;

// Stops the machine while it holds its registers.
static void stop_it(void) {
  for (int tries = 0; tries < 2000; tries++) {
    struct itimerval soon = {.it_value.tv_usec = 3000 + 791 * (tries % 11)};
    struct kvm_regs registers;
    stop = 0;
    setitimer(ITIMER_REAL, &soon, 0);
    while (next()) {}
    ASK(processor, KVM_GET_REGS, &registers);
    if (registers.rip >= spins[2 * calls] && registers.rip < spins[2 * calls + 1]) return;
  }
  fail("the machine never holds its registers");
}

// What a name stands for, and how it is changed from outside.

enum from { MODEL, GENERAL, SYSTEM, DEBUG, VECTOR, CONTROL, LOCAL_APIC };
static const struct way { const char *name; enum from from; u32 at; u64 flip; } ways[] = {
#define REGISTER(name) {#name, GENERAL, offsetof(struct kvm_regs, name), 1ull << 33}
  REGISTER(rax), REGISTER(rbx), REGISTER(rdx), REGISTER(rsi), REGISTER(rdi), REGISTER(rbp), REGISTER(rsp), REGISTER(r8),
  REGISTER(r9), REGISTER(r10), REGISTER(r11), REGISTER(r12), REGISTER(r13), REGISTER(r14), REGISTER(r15),
  {"flags", GENERAL, offsetof(struct kvm_regs, rflags), 1 << 18},
#define OF_SYSTEM(name, field, flip) {name, SYSTEM, offsetof(struct kvm_sregs, field), flip}
  OF_SYSTEM("CR0", cr0, 1 << 16), OF_SYSTEM("CR2", cr2, 1 << 20), OF_SYSTEM("CR3", cr3, 1 << 3), OF_SYSTEM("CR4", cr4, 1 << 2),
  OF_SYSTEM("CR8", cr8, 1 << 3), OF_SYSTEM("EFER", efer, 1), OF_SYSTEM("ds", ds.selector, 1), OF_SYSTEM("es", es.selector, 1),
  OF_SYSTEM("fs", fs.selector, 1), OF_SYSTEM("gs", gs.selector, 1), OF_SYSTEM("ldtr", ldt.selector, 64),
  OF_SYSTEM("ldt", ldt.base, 8), OF_SYSTEM("tr", tr.selector, 64), OF_SYSTEM("gdt-limit", gdt.limit, 1 << 9),
  OF_SYSTEM("idt-limit", idt.limit, 1 << 12), OF_SYSTEM("FS_BASE", fs.base, 1 << 12), OF_SYSTEM("GS_BASE", gs.base, 1 << 12),
#define OF_DEBUG(name, field, flip) {name, DEBUG, offsetof(struct kvm_debugregs, field), flip}
  OF_DEBUG("DR0", db[0], 1 << 12), OF_DEBUG("DR1", db[1], 1 << 12), OF_DEBUG("DR2", db[2], 1 << 12), OF_DEBUG("DR3", db[3], 1 << 12),
  OF_DEBUG("DR6", dr6, 1 << 14), OF_DEBUG("DR7", dr7, 1 << 9),
  {"XCR0", CONTROL, 0, 1 << 9},
  // The number of the part of XSAVE, and a place in it. The mark for `x87` is in its status word.
  {"x87", VECTOR, 0, 2}, {"MXCSR", VECTOR, 0, 24}, {"st", VECTOR, 0, 32 + 5 * 16 + 3}, {"xmm", VECTOR, 1, 160 + 11 * 16 + 7},
  {"ymm", VECTOR, 2, 9 * 16 + 1}, {"k", VECTOR, 5, 6 * 8 + 5}, {"zmm-high", VECTOR, 6, 3 * 32 + 30},
  {"zmm16-31", VECTOR, 7, 15 * 64 + 63}, {"PKRU", VECTOR, 9, 2},
  {"X2APIC_LVT_THERMAL", LOCAL_APIC, 0x330, 1 << 3}, {"X2APIC_LVT_COUNTERS", LOCAL_APIC, 0x340, 1 << 3},
  {"X2APIC_LVT_ERROR", LOCAL_APIC, 0x370, 1 << 3}, {"X2APIC_DIVIDE", LOCAL_APIC, 0x3e0, 1},
  {"TSC_AUX", MODEL, 0xc0000103, 1 << 9}, {"STAR", MODEL, 0xc0000081, 1ull << 50}, {"LSTAR", MODEL, 0xc0000082, 1 << 9},
  {"CSTAR", MODEL, 0xc0000083, 1 << 9}, {"SFMASK", MODEL, 0xc0000084, 1 << 9}, {"KERNEL_GS_BASE", MODEL, 0xc0000102, 1 << 9},
  {"SYSENTER_CS", MODEL, 0x174, 1 << 9}, {"SYSENTER_ESP", MODEL, 0x175, 1 << 9}, {"SYSENTER_EIP", MODEL, 0x176, 1 << 9},
  {"PAT", MODEL, 0x277, 1ull << 56}, {"SPEC_CTRL", MODEL, 0x48, 0}, {"VIRT_SPEC_CTRL", MODEL, 0xc001011f, 4},
  {"XSS", MODEL, 0xda0, 0}, {"U_CET", MODEL, 0x6a0, 0}, {"S_CET", MODEL, 0x6a2, 0}, {"PL0_SSP", MODEL, 0x6a4, 1 << 9},
  {"PL1_SSP", MODEL, 0x6a5, 1 << 9}, {"PL2_SSP", MODEL, 0x6a6, 1 << 9}, {"PL3_SSP", MODEL, 0x6a7, 1 << 9},
  {"ISST", MODEL, 0x6a8, 1 << 9}, {"HWCR", MODEL, 0xc0010015, 0}, {"TSC_RATIO", MODEL, 0xc0000104, 0},
  {"PERF_CTL0", MODEL, 0xc0010200, 0}, {"PERF_CTR0", MODEL, 0xc0010201, 1 << 9}, {"PERF_CTL5", MODEL, 0xc001020a, 0},
  {"PERF_CTR5", MODEL, 0xc001020b, 1 << 9}, {"TSC_ADJUST", MODEL, 0x3b, 1 << 9}, {"MISC_ENABLE", MODEL, 0x1a0, 0},
  {"MISC_FEATURES", MODEL, 0x140, 1}, {"POLL_CONTROL", MODEL, 0x4b564d05, 1}, {"DEBUGCTL", MODEL, 0x1d9, 1},
  {"BRANCH_FROM", MODEL, 0x1db, 1 << 9}, {"BRANCH_TO", MODEL, 0x1dc, 1 << 9}, {"EXCEPTION_FROM", MODEL, 0x1dd, 1 << 9},
  {"EXCEPTION_TO", MODEL, 0x1de, 1 << 9},
};

static u64 model(u32 index, const u64 *set) {
  struct { struct kvm_msrs head; struct kvm_msr_entry one; } with = {.head.nmsrs = 1, .one.index = index};
  if (set) with.one.data = *set;
  if (ioctl(processor, set ? KVM_SET_MSRS : KVM_GET_MSRS, &with) != 1) fail("KVM does not %s register %x", set ? "set" : "give", index);
  return with.one.data;
}

// Says whether it could be changed at this moment. `bits` are those that the machine found the register to have.
static int change(const struct way *way, u64 bits) {
  u64 flip = way->flip ? way->flip : bits & -bits, value;
  struct kvm_regs general;
  struct kvm_sregs system;
  struct kvm_debugregs debug;
  struct kvm_xcrs control;
  struct kvm_lapic_state local;
  static struct kvm_xsave vectors;
  u32 part[4] = {0};
  switch (way->from) {
    case GENERAL:
      ASK(processor, KVM_GET_REGS, &general);
      *(u64 *)((u8 *)&general + way->at) ^= flip;
      ASK(processor, KVM_SET_REGS, &general);
      return 1;
    case SYSTEM:
      ASK(processor, KVM_GET_SREGS, &system);
      // Fields of two bytes and of eight: the change fits into the first two for the former.
      if (flip < 1 << 16 && way->at + 2 <= sizeof system) {
        uint16_t *field = (void *)((u8 *)&system + way->at);
        *field ^= flip;
      } else {
        *(u64 *)((u8 *)&system + way->at) ^= flip;
      }
      ASK(processor, KVM_SET_SREGS, &system);
      return 1;
    case DEBUG:
      ASK(processor, KVM_GET_DEBUGREGS, &debug);
      *(u64 *)((u8 *)&debug + way->at) ^= flip;
      ASK(processor, KVM_SET_DEBUGREGS, &debug);
      return 1;
    case CONTROL:
      ASK(processor, KVM_GET_XCRS, &control);
      control.xcrs[0].value ^= control.xcrs[0].value & 0xe0 ? 0xe0 : flip;
      ASK(processor, KVM_SET_XCRS, &control);
      return 1;
    case VECTOR:
      if (way->at > 1) __asm__ volatile("cpuid" : "=a"(part[0]), "=b"(part[1]), "=c"(part[2]), "=d"(part[3]) : "a"(0xd), "c"(way->at));
      ASK(processor, KVM_GET_XSAVE, &vectors);
      ((u8 *)&vectors)[part[1] + way->flip] ^= 0x10;
      ASK(processor, KVM_SET_XSAVE, &vectors);
      return 1;
    case LOCAL_APIC:
      ASK(processor, KVM_GET_LAPIC, &local);
      *(u32 *)(local.regs + way->at) ^= flip;
      ASK(processor, KVM_SET_LAPIC, &local);
      return 1;
    default:
      // While it asks for the last branches they change by themselves, and it does not compare them.
      if (way->at > 0x1d9 && way->at <= 0x1de && model(0x1d9, 0)) return 0;
      // And when it is told to ask for them, they change too: so it is only told to ask no more.
      if (way->at == 0x1d9 && !model(0x1d9, 0)) return 0;
      value = model(way->at, 0) ^ flip;
      model(way->at, &value);
      return 1;
  }
}

static struct held { char name[32]; u64 bits; } held[MOST];

int main(int count, char **words) {
  if (count < 3) fail("try <odd> <seed> [odd-calls|odd-listed]");
  char line[LONG];
  snprintf(line, sizeof line, "console=ttyS0 odd=%s %s", words[2], count > 3 ? words[3] : "");
  calls = count > 3 && !strcmp(words[3], "odd-calls");
  int listed = count > 3 && !strcmp(words[3], "odd-listed");
  sigaction(SIGALRM, &(struct sigaction){.sa_handler = ring}, 0);
  begin(words[1], line);
  // virtax's monitor writes MISC_ENABLE before the first entry, and only then does KVM let a machine write it bit by bit.
  model(0x1a0, &(u64){1});
  int holds = 0, wrong = 0, seen = 0;
  for (const char *said; (said = next());) {
    puts(said);
    if (holds < MOST && sscanf(said, "odd: holds %31s bits=%lx", held[holds].name, &held[holds].bits) >= 1) holds++;
    sscanf(said, "odd: spins %lx %lx %lx %lx", spins, spins + 1, spins + 2, spins + 3);
    if (!strncmp(said, "odd: turn=1 ", 12)) break;
    if (!strncmp(said, "odd: WRONG", 10)) wrong++;
  }
  if (wrong || !holds || !spins[3]) fail("the machine is not right before anything was changed");
  // Nothing is changed, and it stands still for a second.
  stop_it();
  nanosleep(&(struct timespec){.tv_sec = 1}, 0);
  const char *said = next();
  u64 turn, cycles, all;
  if (sscanf(said, "odd: STOOD turn=%lu cycles=%lu held=%lu", &turn, &cycles, &all) != 3 || (int)all < holds - 4) fail("a stop with nothing changed: %s", said);
  puts(said);
  for (int i = 0; i < holds; i++) {
    const struct way *way = ways, *end = ways + sizeof ways / sizeof *ways;
    while (way < end && strcmp(way->name, held[i].name)) way++;
    if (way == end) fail("no way to change %s", held[i].name);
    int tries = 0;
    do {
      if (++tries > 200) fail("%s could never be changed", way->name);
      stop_it();
    } while (!change(way, held[i].bits));
    char got[LONG] = "", name[32];
    int named = 0;
    while (strncmp(said = next(), "odd: turn=", 10)) {
      if (sscanf(said, "odd: WRONG turn=%lu %31s", &turn, name) != 2) continue;
      named += !strcmp(name, way->name) ? 1 : 1000;
      snprintf(got + strlen(got), sizeof got - strlen(got), " %s", name);
    }
    printf("try: %s %s, named:%s\n", named == 1 ? "SEEN" : "MISSED", way->name, *got ? got : " nothing");
    seen += named == 1;
  }
  // And it is right again afterwards.
  for (int turns = 0; turns < 1; turns++) {
    do said = next();
    while (said && strncmp(said, "odd: WRONG", 10) && !strstr(said, " right="));
    puts(said);
    if (strstr(said, "WRONG")) fail("it is not right again");
  }
  // One that leaves the last branches alone names none of them, and has never made the processor note any.
  for (u32 index = 0x1d9; listed && index <= 0x1de; index += index == 0x1d9 ? 2 : 1)
    if (model(index, 0)) fail("register %x has a value, and the machine was to leave it alone", index);
  for (int i = 0; listed && i < holds; i++)
    if (!strcmp(held[i].name, "DEBUGCTL") || strstr(held[i].name, "BRANCH_") || strstr(held[i].name, "EXCEPTION_")) fail("it holds %s", held[i].name);
  printf("try: %d of %d changes were named, each alone\n", seen, holds);
  return seen != holds;
}
