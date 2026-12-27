// SPDX-License-Identifier: Apache-2.0
// A machine without a Linux, for the kinds of tests/rounds/cpu.sh with -odd in their name. Its one processor gives a value
// that no system uses to every register that it may write, holds all of them for a while, and compares each one by itself.
// A Linux cannot do that: with such values in LSTAR or CR8 it would end. virtax's monitor starts it as it starts a kernel.
//
//   odd=<seed>   on the kernel line: where the values of each turn come from
//   odd-calls    while it holds them it calls the monitor again and again, and otherwise it never leaves by itself
//   odd-listed   it leaves the last branches alone and never asks for them, as if this processor did not have them: for a KVM
//                that does not list them as part of a machine, which Linux 6.17 is, and from which nothing gives them back.
//                Built with LISTED it does so without the word: virtax's worker starts a machine with a line of its own
//
// On its console, besides the names of what it holds and of what this processor does not have:
//   odd: turn=<n> right=<turns> wrong=<registers>       now and then, and after each turn with something to say
//   odd: WRONG turn=<n> <register> was=<hex> is=<hex>   it came back changed
//   odd: STOOD turn=<n> cycles=<n> held=<registers>     it stood still for so long while it held them
//   odd: BETWEEN turn=<n> cycles=<n>                    the same while it did not hold all: such a turn says nothing
//   odd: FAULT ...                                      something trapped that must not
//   odd: again: <one of these, but for the first>       built with AGAIN, it says everything once more after each 64 turns:
//                                                       on an installed server nobody hears its console from the beginning
//
// odd/try.c runs it without a crash, changes one register at a time, and looks whether it is named.
#include <stdarg.h>
#include <stdint.h>

typedef uint64_t u64;
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;

enum { SERIAL = 0x3f8, ZERO_PAGE = 0x7000, PAGES = 0x9000, AREA = 4096, CODE = 8, DATA = 16, TASK = 24, TABLE = 40, MORE = 56 };
enum { CR0_TS = 1 << 3, CR4_OSXSAVE = 1 << 18, CR4_PCIDE = 1 << 17, CR4_PKE = 1 << 22 };
// So many cycles of the time counter does it hold them, and from so many on it stood still: a third of a second and more.
#define HELD 100000000ull
#define STOOD 1500000000ull

void *memset(void *to, int value, u64 bytes) {
  for (u8 *at = to; bytes--;) *at++ = value;
  return to;
}

void *memcpy(void *to, const void *from, u64 bytes) {
  for (u8 *at = to; bytes--;) *at++ = *(const u8 *)from, from = (const u8 *)from + 1;
  return to;
}

static u64 seed, drawn;

static u64 any(void) {
  u64 x = seed + ++drawn * 0x9e3779b97f4a7c15ull;
  x = (x ^ x >> 30) * 0xbf58476d1ce4e5b9ull;
  x = (x ^ x >> 27) * 0x94d049bb133111ebull;
  return x ^ x >> 31;
}

// An address that a processor takes for one. Nothing lies there.
static u64 address(void) { return (u64)((long long)(any() << 16) >> 16); }

static void out(u16 port, u8 value) { __asm__ volatile("outb %0, %1" : : "a"(value), "Nd"(port)); }

#ifndef AGAIN
#define AGAIN 0
#endif
static char kept[AGAIN ? 32768 : 1];
static u32 kept_to;
static int keeps;

static void put(char letter) {
  out(SERIAL, letter);
  if (AGAIN && keeps && kept_to < sizeof kept) kept[kept_to++] = letter;
}

static void number(u64 value, int base) {
  char digits[24];
  int count = 0;
  do digits[count++] = "0123456789abcdef"[value % base];
  while (value /= base);
  while (count) put(digits[--count]);
}

// %s a text, %d a number, %x one in hexadecimal digits. Both are 64 bits.
static void tell(const char *format, ...) {
  va_list values;
  va_start(values, format);
  for (const char *at = "odd: "; *at;) put(*at++);
  // How many turns there were is said again and again in any case.
  keeps = *format != 't';
  for (; *format; format++) {
    if (*format != '%') {
      put(*format);
      continue;
    }
    if (*++format == 's')
      for (const char *at = va_arg(values, const char *); *at;) put(*at++);
    else number(va_arg(values, u64), *format == 'x' ? 16 : 10);
  }
  va_end(values);
  put('\n');
  keeps = 0;
}

static void say_again(void) {
  for (u32 at = 0; at < kept_to; at++) {
    if (!at || kept[at - 1] == '\n')
      for (const char *word = "odd: again: "; *word;) put(*word++);
    put(kept[at]);
  }
  // With less room than words, whoever reads this must not take it for all of them.
  if (kept_to == sizeof kept) tell("again: FAULT there was no room for more");
}

static void leaf(u32 which, u32 part, u32 said[4]) {
  __asm__ volatile("cpuid" : "=a"(said[0]), "=b"(said[1]), "=c"(said[2]), "=d"(said[3]) : "a"(which), "c"(part));
}

static u64 cycles(void) {
  u32 low, high;
  __asm__ volatile("lfence\nrdtsc" : "=a"(low), "=d"(high));
  return (u64)high << 32 | low;
}

// What traps. Every register may have an odd value then, so each trap has a stack of its own.

struct frame { u64 general[15], vector, error, rip, cs, flags, rsp, ss; };

static volatile u64 refused, called;
static u64 turn;
extern const char odd_reads[], odd_writes[];

__attribute__((noreturn)) static void end(void) {
  for (;;) __asm__ volatile("cli\nhlt");
}

__attribute__((used)) void odd_trap(struct frame *at) {
  if (at->vector == 13 && (at->rip == (u64)odd_reads || at->rip == (u64)odd_writes)) {
    refused = 1;
    at->rip += 2;
    return;
  }
  if (at->vector == 3) {
    called++;
    return;
  }
  u64 where;
  __asm__ volatile("mov %%cr2, %0" : "=r"(where));
  tell("FAULT turn=%d vector=%d error=%x rip=%x cr2=%x", turn, at->vector, at->error, at->rip, where);
  end();
}

__asm__(
  ".macro odd_entry vector, error\n"
  ".balign 16\n"
  ".if \\error == 0\n push $0\n .endif\n"
  "push $\\vector\n jmp odd_common\n"
  ".endm\n"
  ".balign 16\n.globl odd_entries\nodd_entries:\n"
  ".irp v, 0,1,2,3,4,5,6,7\n odd_entry \\v, 0\n .endr\n odd_entry 8, 1\n odd_entry 9, 0\n"
  ".irp v, 10,11,12,13,14\n odd_entry \\v, 1\n .endr\n odd_entry 15, 0\n odd_entry 16, 0\n odd_entry 17, 1\n"
  ".irp v, 18,19,20\n odd_entry \\v, 0\n .endr\n odd_entry 21, 1\n"
  ".irp v, 22,23,24,25,26,27,28\n odd_entry \\v, 0\n .endr\n odd_entry 29, 1\n odd_entry 30, 1\n odd_entry 31, 0\n"
  "odd_common:\n"
  "push %r15\npush %r14\npush %r13\npush %r12\npush %r11\npush %r10\npush %r9\npush %r8\n"
  "push %rbp\npush %rdi\npush %rsi\npush %rdx\npush %rcx\npush %rbx\npush %rax\n"
  "cld\nmov %rsp, %rdi\nmov %rsp, %rbx\nand $-16, %rsp\ncall odd_trap\nmov %rbx, %rsp\n"
  "pop %rax\npop %rbx\npop %rcx\npop %rdx\npop %rsi\npop %rdi\npop %rbp\n"
  "pop %r8\npop %r9\npop %r10\npop %r11\npop %r12\npop %r13\npop %r14\npop %r15\n"
  "add $16, %rsp\niretq\n");
extern const char odd_entries[];

// Both say whether the processor has the register and takes the value.
__attribute__((noipa)) static int reads(u32 index, u64 *value) {
  u32 low = 0, high = 0;
  refused = 0;
  __asm__ volatile(".globl odd_reads\nodd_reads: rdmsr" : "+a"(low), "+d"(high) : "c"(index) : "memory");
  *value = (u64)high << 32 | low;
  return !refused;
}

__attribute__((noipa)) static int writes(u32 index, u64 value) {
  refused = 0;
  __asm__ volatile(".globl odd_writes\nodd_writes: wrmsr" : : "a"((u32)value), "d"((u32)(value >> 32)), "c"(index) : "memory");
  return !refused;
}

// The general registers and the flags. LOOP counts in RCX and changes no flag, so everything else is held. Its stack has an
// odd address too, and nothing may use it.

u64 odd_in[16], odd_out[16], odd_flags_in, odd_flags_out, odd_stack, odd_count;
void odd_hold(void), odd_hold_calling(void);
extern const char odd_from[], odd_to[], odd_calling_from[], odd_calling_to[];

#define EACH(x) x(rax, 0) x(rbx, 1) x(rdx, 2) x(rsi, 3) x(rdi, 4) x(rbp, 5) x(r8, 6) x(r9, 7) x(r10, 8) x(r11, 9) \
  x(r12, 10) x(r13, 11) x(r14, 12) x(r15, 13) x(rsp, 14)
#define TAKE(name, at) "mov odd_in+8*" #at "(%rip), %" #name "\n"
#define GIVE(name, at) "mov %" #name ", odd_out+8*" #at "(%rip)\n"
#define HOLD(name, before, body) \
  ".globl " name "\n" name ":\n" \
  "push %rbx\npush %rbp\npush %r12\npush %r13\npush %r14\npush %r15\npushfq\nmov %rsp, odd_stack(%rip)\n" \
  "push odd_flags_in(%rip)\npopfq\n" EACH(TAKE) "mov odd_count(%rip), %rcx\n" \
  ".globl odd_" before "from, odd_" before "to\nodd_" before "from:\n1: " body "loop 1b\nodd_" before "to:\n" \
  EACH(GIVE) "mov odd_stack(%rip), %rsp\npushfq\npop odd_flags_out(%rip)\npopfq\n" \
  "pop %r15\npop %r14\npop %r13\npop %r12\npop %rbp\npop %rbx\nret\n"
__asm__(HOLD("odd_hold", "", "") HOLD("odd_hold_calling", "calling_", "outb %al, $0x80\n"));

#define NAME(name, at) #name,
static const char *const general[] = {EACH(NAME)};
enum { GENERAL = 15 };

// The registers that WRMSR writes.

enum how { BITS, ADDRESS, ALIGNED, PAIRS, FILLED };
struct model {
  const char *name;
  u32 index;
  enum how how;
  u64 bits;  // those that it may have, as far as the processor takes them
  u64 more;  // what has to be there as well
  int there;
  u64 was;
};

// The last branch registers are filled by the processor itself, while DEBUGCTL asks for it.
static struct model models[] = {
  {"TSC_AUX", 0xc0000103, BITS, 0xffffffff},
  {"STAR", 0xc0000081, BITS, ~0ull},
  {"LSTAR", 0xc0000082, ADDRESS},
  {"CSTAR", 0xc0000083, ADDRESS},
  {"SFMASK", 0xc0000084, BITS, 0xffffffff},
  {"FS_BASE", 0xc0000100, ADDRESS},
  {"GS_BASE", 0xc0000101, ADDRESS},
  {"KERNEL_GS_BASE", 0xc0000102, ADDRESS},
  {"SYSENTER_CS", 0x174, BITS, 0xffff},
  {"SYSENTER_ESP", 0x175, BITS, 0xffffffff},
  {"SYSENTER_EIP", 0x176, BITS, 0xffffffff},
  {"PAT", 0x277, PAIRS},
  {"SPEC_CTRL", 0x48, BITS, 0x87},
  {"VIRT_SPEC_CTRL", 0xc001011f, BITS, 4},
  {"XSS", 0xda0, BITS, 0x1800},
  {"U_CET", 0x6a0, BITS, 3},
  {"S_CET", 0x6a2, BITS, 3},
  {"PL0_SSP", 0x6a4, ALIGNED},
  {"PL1_SSP", 0x6a5, ALIGNED},
  {"PL2_SSP", 0x6a6, ALIGNED},
  {"PL3_SSP", 0x6a7, ALIGNED},
  {"ISST", 0x6a8, ADDRESS},
  {"HWCR", 0xc0010015, BITS, 1 << 24 | 1 << 18},
  {"TSC_RATIO", 0xc0000104, BITS, 0xffffffffff},
  {"PERF_CTL0", 0xc0010200, BITS, 0xff8300ff},
  {"PERF_CTR0", 0xc0010201, BITS, 0xffffffffffff},
  {"PERF_CTL5", 0xc001020a, BITS, 0xff8300ff},
  {"PERF_CTR5", 0xc001020b, BITS, 0xffffffffffff},
  {"TSC_ADJUST", 0x3b, BITS, 0xffffff},
  {"MISC_ENABLE", 0x1a0, BITS, 0xfffbffff},
  {"MISC_FEATURES", 0x140, BITS, 1},
  {"POLL_CONTROL", 0x4b564d05, BITS, 1},
  {"X2APIC_LVT_THERMAL", 0x833, BITS, 0xff, 0x10000},
  {"X2APIC_LVT_COUNTERS", 0x834, BITS, 0xff, 0x10000},
  {"X2APIC_LVT_ERROR", 0x837, BITS, 0xff, 0x10000},
  {"X2APIC_DIVIDE", 0x83e, BITS, 0xb},
  {"DEBUGCTL", 0x1d9, BITS, 1},
  {"BRANCH_FROM", 0x1db, FILLED},
  {"BRANCH_TO", 0x1dc, FILLED},
  {"EXCEPTION_FROM", 0x1dd, FILLED},
  {"EXCEPTION_TO", 0x1de, FILLED},
};
enum { MODELS = sizeof models / sizeof *models };
#define DEBUGCTL 0x1d9

static u64 choose(const struct model *model) {
  u64 value = 0;
  switch (model->how) {
    case BITS: return (any() & model->bits) | model->more;
    case ADDRESS: return address();
    case ALIGNED: return address() & ~7ull;
    case PAIRS:
      // The kinds of memory that there are. The first is that of everything here and has to stay write-back.
      for (int i = 1; i < 8; i++) value |= (u64)(u8) "\0\1\4\5\6\7"[any() % 6] << 8 * i;
      return value | 6;
    default: return 0;
  }
}

#ifndef LISTED
#define LISTED 0
#endif
static int listed = LISTED;

static void look_for_models(void) {
  for (struct model *model = models; model < models + MODELS; model++) {
    u64 was, back;
    if (listed && (model->index == DEBUGCTL || model->how == FILLED)) continue;
    if (model->how == FILLED) {
      model->there = reads(DEBUGCTL, &was) && writes(DEBUGCTL, 1) && reads(DEBUGCTL, &back) && back == 1 && reads(model->index, &back);
      writes(DEBUGCTL, 0);
      continue;
    }
    if (!reads(model->index, &was)) continue;
    if (model->how == BITS) {
      u64 taken = 0;
      for (u64 bit = 1; bit; bit <<= 1)
        if (model->bits & bit && writes(model->index, bit | model->more) && reads(model->index, &back) && back & bit) taken |= bit;
      model->bits = taken;
      model->there = !!taken;
    } else {
      model->there = writes(model->index, choose(model)) && reads(model->index, &back) && back;
    }
    writes(model->index, was);
  }
}

// The vector registers and what else XSAVE writes, each part as one.

struct part { const char *name; u32 at, size; u64 bit; int there; };
static struct part parts[] = {
  {"x87", 0, 24, 1}, {"MXCSR", 24, 4, 2}, {"st", 32, 128, 1}, {"xmm", 160, 256, 2}, {"ymm", 0, 0, 1 << 2}, {"k", 0, 0, 1 << 5},
  {"zmm-high", 0, 0, 1 << 6}, {"zmm16-31", 0, 0, 1 << 7}, {"PKRU", 0, 4, 1 << 9},
};
enum { PARTS = sizeof parts / sizeof *parts };
static _Alignas(64) u8 area_in[AREA], area_was[AREA], area_is[AREA];
static u64 full;

static void xcr0(u64 value) { __asm__ volatile("xsetbv" : : "a"((u32)value), "d"((u32)(value >> 32)), "c"(0)); }
static u64 xcr0_is(void) {
  u32 low, high;
  __asm__ volatile("xgetbv" : "=a"(low), "=d"(high) : "c"(0));
  return (u64)high << 32 | low;
}
static void load(const u8 *from) { __asm__ volatile("xrstor64 (%0)" : : "r"(from), "a"((u32)full), "d"((u32)(full >> 32)) : "memory"); }
static void store(u8 *to) {
  memset(to, 0, AREA);
  __asm__ volatile("xsave64 (%0)" : : "r"(to), "a"((u32)full), "d"((u32)(full >> 32)) : "memory");
}

static void look_for_parts(void) {
  u32 said[4];
  leaf(0xd, 0, said);
  full = ((u64)said[3] << 32 | said[0]) & 0x2e7;
  for (struct part *part = parts; part < parts + PARTS; part++) {
    part->there = !!(full & part->bit);
    if (part->bit < 4 || !part->there) continue;
    leaf(0xd, __builtin_ctzll(part->bit), said);
    part->at = said[1];
    if (!part->size) part->size = said[0];
  }
}

static void draw_vectors(void) {
  memset(area_in, 0, AREA);
  for (const struct part *part = parts; part < parts + PARTS; part++)
    for (u32 i = 0; part->there && i < part->size; i++) area_in[part->at + i] = any();
  // The control word with its fixed bits, any status, and MXCSR with the bits that every processor has.
  *(u16 *)area_in = (any() & 0xf3f) | 0x40;
  area_in[5] = 0;
  area_in[26] = area_in[27] = 0;
  *(u64 *)(area_in + 8) = address();
  *(u64 *)(area_in + 16) = address();
  for (int i = 0; i < 8; i++) memset(area_in + 32 + 16 * i + 10, 0, 6);
  *(u64 *)(area_in + 512) = full;
}

// Tables of its own: odd selectors lead to descriptors that are there, and the local table has a segment by which it is known.

static _Alignas(16) u64 descriptors[32], local_table[64], gates[512];
static _Alignas(16) u8 stacks[2][8192];
static struct __attribute__((packed)) { u32 none; u64 rsp[3], zero, ist[7], zero2; u16 zero3, map; } task;
struct __attribute__((packed)) table { u16 limit; u64 base; };

static void system_segment(int at, void *base, u32 limit, u64 kind) {
  u64 where = (u64)base;
  descriptors[at / 8] = (limit & 0xffff) | (where & 0xffffff) << 16 | (kind | 0x80) << 40 | (u64)(limit >> 16) << 48 | (where >> 24 & 0xff) << 56;
  descriptors[at / 8 + 1] = where >> 32;
}

static void own_tables(void) {
  descriptors[CODE / 8] = 0x00af9b000000ffff;
  descriptors[DATA / 8] = 0x00cf93000000ffff;
  for (int i = MORE / 8; i < 32; i++) descriptors[i] = 0x00cff3000000ffff;
  system_segment(TASK, &task, sizeof task - 1, 9);
  system_segment(TABLE, local_table, sizeof local_table - 1, 2);
  for (int i = 0; i < 64; i++) local_table[i] = 0x0040930000000000 | (0x100 + i);
  task.map = sizeof task;
  for (int i = 0; i < 7; i++) task.ist[i] = (u64)stacks[1] + sizeof stacks[1];
  for (int i = 0; i < 32; i++) {
    u64 to = (u64)odd_entries + 16 * i;
    gates[2 * i] = (to & 0xffff) | (u64)CODE << 16 | 1ull << 32 | 0x8eull << 40 | (to >> 16 & 0xffff) << 48;
    gates[2 * i + 1] = to >> 32;
  }
  struct table all = {sizeof descriptors - 1, (u64)descriptors}, traps = {32 * 16 - 1, (u64)gates};
  __asm__ volatile("lgdt %0\nlidt %1" : : "m"(all), "m"(traps) : "memory");
  __asm__ volatile("mov %0, %%ds\nmov %0, %%es\nmov %0, %%ss\nmov %0, %%fs\nmov %0, %%gs\nltr %1\nlldt %2\n"
    "push %3\nlea 1f(%%rip), %%rax\npush %%rax\nlretq\n1:" : : "r"(DATA), "r"((u16)TASK), "r"((u16)TABLE), "r"((u64)CODE) : "rax", "memory");
}

// Every single register with its value of this turn, in the order in which they are named.

enum { CR0, CR2, CR3, CR4, CR8, XCR0, EFER, DR0, DR1, DR2, DR3, DR6, DR7, DS, ES, FS, GS, LDTR, LDT, TR, GDT_LIMIT, IDT_LIMIT, SINGLES };
static const char *const singles[] = {"CR0", "CR2", "CR3", "CR4", "CR8", "XCR0", "EFER", "DR0", "DR1", "DR2", "DR3", "DR6", "DR7", "ds",
  "es", "fs", "gs", "ldtr", "ldt", "tr", "gdt-limit", "idt-limit"};
static u64 single_was[SINGLES], single_is[SINGLES];

#define READ(what, into) __asm__ volatile("mov %%" what ", %0" : "=r"(into))
#define WRITE(what, value) __asm__ volatile("mov %0, %%" what : : "r"((u64)(value)) : "memory")

// CR0 is read with TS set, and XSAVE can only follow when it is off.
static void read_singles(u64 *into) {
  struct table all, traps;
  u32 limit = 0;
  u16 selector;
  READ("cr8", into[CR8]);
  READ("cr2", into[CR2]);
  READ("cr0", into[CR0]);
  READ("cr3", into[CR3]);
  READ("cr4", into[CR4]);
  READ("dr0", into[DR0]);
  READ("dr1", into[DR1]);
  READ("dr2", into[DR2]);
  READ("dr3", into[DR3]);
  READ("dr6", into[DR6]);
  READ("dr7", into[DR7]);
  into[XCR0] = xcr0_is();
  reads(0xc0000080, &into[EFER]);
#define SELECTOR(what, at) __asm__ volatile("mov %%" what ", %0" : "=rm"(selector)); into[at] = selector
  SELECTOR("ds", DS);
  SELECTOR("es", ES);
  SELECTOR("fs", FS);
  SELECTOR("gs", GS);
  __asm__ volatile("sldt %0" : "=rm"(selector));
  into[LDTR] = selector;
  __asm__ volatile("str %0" : "=rm"(selector));
  into[TR] = selector;
  // Only the processor itself still knows where the local table is.
  __asm__ volatile("lsl %1, %0" : "+r"(limit) : "r"(8 * 41 | 4) : "cc");
  into[LDT] = limit;
  __asm__ volatile("sgdt %0\nsidt %1" : "=m"(all), "=m"(traps));
  into[GDT_LIMIT] = all.limit;
  into[IDT_LIMIT] = traps.limit;
}

static u64 cr4_may, efer_may, pcid;

static void look_for_bits(void) {
  u32 one[4], seven[4], first[4];
  leaf(0, 0, first);
  leaf(1, 0, one);
  leaf(7, 0, seven);
  // TSD, DE, MCE, PGE, PCE.
  cr4_may = 1 << 2 | 1 << 3 | 1 << 6 | 1 << 7 | 1 << 8;
  if (one[3] >> 1 & 1) cr4_may |= 3;
  if (seven[2] >> 2 & 1) cr4_may |= 1 << 11;
  if (seven[1] & 1) cr4_may |= 1 << 16;
  if (seven[1] >> 7 & 1) cr4_may |= 1 << 20;
  if (seven[1] >> 20 & 1) cr4_may |= 1 << 21;
  if (seven[2] >> 3 & 1) cr4_may |= CR4_PKE;
  if (one[2] >> 17 & 1) pcid = CR4_PCIDE;
  u64 efer, back;
  reads(0xc0000080, &efer);
  // SCE, NXE, FFXSR, TCE, and that the processor restricts branches itself. SVME would make it a machine that has machines.
  u64 tried = 1 | 1 << 11 | 1 << 14 | 1 << 15 | 1 << 21;
  for (u64 bit = 1; bit < 1ull << 32; bit <<= 1)
    if (tried & bit && writes(0xc0000080, efer | bit) && reads(0xc0000080, &back) && back & bit) efer_may |= bit;
  writes(0xc0000080, efer);
}

// A selector sets the base of its segment too: so these come before FS_BASE and GS_BASE.
static void set_tables(void) {
  struct table all = {8 * (16 + any() % 16) - 1, (u64)descriptors}, traps = {16 * (32 + any() % 200) - 1, (u64)gates};
  __asm__ volatile("lgdt %0\nlidt %1" : : "m"(all), "m"(traps));
#define DRAWN (u16)(MORE + 8 * (any() % 9) + any() % 4)
  __asm__ volatile("mov %0, %%ds\nmov %1, %%es\nmov %2, %%fs\nmov %3, %%gs" : : "r"(DRAWN), "r"(DRAWN), "r"(DRAWN), "r"(DRAWN));
}

static void set_singles(void) {
  static const u64 less[] = {0, 0, 1 << 9, 0xe0, 0xe4, 0x2e4};
  u64 value, efer;
  reads(0xc0000080, &efer);
  writes(0xc0000080, (efer & ~efer_may) | (any() & efer_may));
  READ("cr4", value);
  value = (value & ~(cr4_may | pcid)) | (any() & (cr4_may | pcid));
  WRITE("cr3", PAGES);
  WRITE("cr4", value);
  WRITE("cr3", PAGES | (value & CR4_PCIDE ? any() & 0xfff : any() & 8));
  // An address of 8 bytes that nothing has, and a trap at a write or any access there. Every other turn none is asked for.
  WRITE("dr0", address() & ~7ull);
  WRITE("dr1", address() & ~7ull);
  WRITE("dr2", address() & ~7ull);
  WRITE("dr3", address() & ~7ull);
  value = 0x400 | (any() & 0x300);
  for (int i = 0; i < 4; i++) value |= (1 | (any() & 2)) << (16 + 4 * i) | (any() & 3) << (18 + 4 * i);
  WRITE("dr7", turn % 2 ? value | (any() & 0xff) | 1 : value);
  WRITE("dr6", 0xffff0ff0 | (any() & 0xe00f));
  value = full & ~less[any() % 6];
  xcr0(value);
  READ("cr0", value);
  WRITE("cr0", (value & ~(1ull << 1 | 1 << 5 | 1 << 16 | 1 << 18)) | (any() & (1 << 1 | 1 << 5 | 1 << 16 | 1 << 18)) | CR0_TS);
  WRITE("cr2", address());
  WRITE("cr8", 1 + any() % 15);
}

static u64 wrong;

static int same(const char *name, u64 was, u64 is) {
  if (was == is) return 1;
  wrong++;
  tell("WRONG turn=%d %s was=%x is=%x", turn, name, was, is);
  return 0;
}

static int calls;

static void hold(u64 *began, u64 *ended) {
  *began = cycles();
  if (calls) odd_hold_calling();
  else odd_hold();
  *ended = cycles();
}

static int starts(const char *line, const char *word) {
  while (*word)
    if (*line++ != *word++) return 0;
  return 1;
}

static void read_line(void) {
  const char *line = (const char *)(u64) * (volatile u32 *)(ZERO_PAGE + 0x228);
  for (; line && *line; line++) {
    if (starts(line, "odd-calls")) calls = 1;
    if (starts(line, "odd-listed")) listed = 1;
    if (starts(line, "odd="))
      for (const char *digit = line + 4; *digit >= '0' && *digit <= '9'; digit++) seed = seed * 10 + *digit - '0';
  }
}

__attribute__((used, noreturn)) void odd_main(void) {
  u64 value, before = 0, right = 0, held = 0;
  own_tables();
  // Nothing may interrupt it. The old interrupt controllers are told so too.
  out(0x21, 0xff);
  out(0xa1, 0xff);
  read_line();
  tell("BEGIN seed=%d calls=%d", seed, (u64)calls);
  READ("cr4", value);
  u32 seven[4];
  leaf(7, 0, seven);
  WRITE("cr4", value | 1 << 9 | 1 << 10 | CR4_OSXSAVE | (seven[2] & 8 ? CR4_PKE : 0));
  READ("cr0", value);
  WRITE("cr0", (value & ~4ull) | 2);
  look_for_parts();
  xcr0(full);
  if (reads(0x1b, &value)) writes(0x1b, value | 0xc00);
  look_for_models();
  look_for_bits();
  for (int i = 0; i < GENERAL; i++) tell("holds %s", general[i]), held++;
  tell("holds flags"), held++;
  for (int i = 0; i < SINGLES; i++) tell("holds %s", singles[i]), held++;
  for (const struct part *part = parts; part < parts + PARTS; part++) tell(part->there ? "holds %s" : "has no %s", part->name), held += part->there;
  for (const struct model *model = models; model < models + MODELS; model++) {
    if (!model->there) tell("has no %s", model->name);
    else if (model->how == BITS) tell("holds %s bits=%x", model->name, model->bits), held++;
    else tell("holds %s", model->name), held++;
  }
  tell("spins %x %x %x %x", odd_from, odd_to, odd_calling_from, odd_calling_to);
  // How long a turn takes is the same everywhere, by the time counter.
  u64 began, ended;
  for (odd_count = 1000;; odd_count *= 2) {
    hold(&began, &ended);
    if (ended - began > HELD / 64) break;
  }
  odd_count = odd_count * (HELD / 1024) / ((ended - began) / 1024);
  for (turn = 1;; turn++) {
    drawn = turn << 20;
    u64 already = wrong, was_called = called;
    int branches = models[MODELS - 1].there, asks = any() & 1;
    for (int i = 0; i < GENERAL; i++) odd_in[i] = any();
    // CF, PF, AF, ZF, SF, DF, OF, both levels, NT, AC and ID.
    odd_flags_in = 2 | (any() & 0x247cd5);
    draw_vectors();
    load(area_in);
    store(area_was);
    set_tables();
    // The last branches: the processor notes some, and then keeps them, or goes on with it as long as they are held.
    if (branches) {
      writes(DEBUGCTL, 1);
      __asm__ volatile("int3");
      was_called++;
      for (volatile int i = any() & 7; i > 0; i--) {}
      writes(DEBUGCTL, 0);
    }
    for (struct model *model = models; model < models + MODELS; model++)
      if (model->there && model->how != FILLED) writes(model->index, model->index == DEBUGCTL ? (u64)asks : choose(model));
    for (struct model *model = models; model < models + MODELS; model++)
      if (model->there) reads(model->index, &model->was);
    set_singles();
    read_singles(single_was);
    hold(&began, &ended);
    read_singles(single_is);
    __asm__ volatile("clts");
    for (struct model *model = models; model < models + MODELS; model++) {
      if (!model->there || (model->how == FILLED && asks)) continue;
      u64 is = 0;
      if (!reads(model->index, &is)) tell("WRONG turn=%d %s cannot be read any more", turn, model->name), wrong++;
      else same(model->name, model->was, is);
    }
    for (int i = 0; i < SINGLES; i++) same(singles[i], single_was[i], single_is[i]);
    for (int i = 0; i < GENERAL; i++) same(general[i], odd_in[i], odd_out[i]);
    same("flags", odd_flags_in, odd_flags_out);
    // Back to where everything can be read.
    WRITE("cr8", 0);
    WRITE("cr3", PAGES);
    READ("cr4", value);
    WRITE("cr4", (value & ~pcid) | (seven[2] & 8 ? CR4_PKE : 0));
    WRITE("dr7", 0x400);
    xcr0(full);
    store(area_is);
    for (const struct part *part = parts; part < parts + PARTS; part++) {
      u64 bytes = 0, first = 0;
      for (u32 i = part->size; part->there && i-- > 0;)
        if (area_was[part->at + i] != area_is[part->at + i]) bytes++, first = i;
      if (!bytes) continue;
      wrong++;
      tell("WRONG turn=%d %s was=%x is=%x bytes=%d from=%d", turn, part->name, *(u64 *)(area_was + part->at + (first & ~7ull)),
        *(u64 *)(area_is + part->at + (first & ~7ull)), bytes, first);
    }
    // The gates, the task's segment and its stack are what this needs.
    __asm__ volatile("int3");
    same("int3", was_called + 1, called);
    // Its time counter is set anew in each turn, a little forwards or back.
    if (before && (long long)(began - before) > (long long)STOOD) tell("BETWEEN turn=%d cycles=%d", turn, began - before);
    if (ended - began > STOOD) tell("STOOD turn=%d cycles=%d held=%d", turn, ended - began, held - (asks && branches ? 4 : 0));
    before = ended;
    right += wrong == already;
    if (wrong != already || turn % 64 == 0 || turn == 1) tell("turn=%d right=%d wrong=%d", turn, right, wrong);
    if (AGAIN && turn % 64 == 0) say_again();
  }
}

__asm__(
  ".section .start, \"ax\"\n.globl odd_start\nodd_start:\ncli\ncld\n"
  "lea odd_bss(%rip), %rdi\nlea odd_bss_end(%rip), %rcx\nsub %rdi, %rcx\nxor %eax, %eax\nrep stosb\n"
  "lea odd_own_stack+16384(%rip), %rsp\nxor %ebp, %ebp\ncall odd_main\n.text\n");
__attribute__((used)) _Alignas(16) u8 odd_own_stack[16384];
