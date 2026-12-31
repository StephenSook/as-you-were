#ifndef VIRTAX_STILL_H
#define VIRTAX_STILL_H

#include <linux/ptrace.h>
#include <linux/types.h>

/*
 * Whether every processor of a kernel that crashed has stopped, written down
 * in kept memory for the second kernel. A processor that did not answer the
 * stop can still write anywhere, and then no machine may go on.
 *
 * In the first VIRTAX_STILL_ROOM bytes of the room for the crash path: the
 * head, VIRTAX_STILL_TABLE bytes after its start one struct virtax_still for
 * each processor by its number in the kernel that crashed, and
 * VIRTAX_STILL_STAND bytes after its start the place where the processors that
 * stopped stand. They give their answer from there, so whoever has answered uses
 * no memory of the kernel that crashed any more. One of them stays there over
 * every later crash: the one that the server started with, which no other can
 * start again. So this place is the same for each kernel and never changes.
 *
 * `answered` is 0 for a processor that was not started, the opposite of the
 * low half of `number` (all bits turned) for one that was started and has not
 * answered, and the low half of `number` itself for one that has. The number
 * is drawn anew each time the module starts to watch, so an answer from an
 * earlier life of the server never counts.
 */
#define VIRTAX_STILL_ROOM (128UL << 10)
#define VIRTAX_STILL_TABLE 4096
#define VIRTAX_STILL_STAND (96UL << 10)
#define VIRTAX_STILL_MAGIC 0x314c4c4954535856ULL /* "VXSTILL1" */

#define VIRTAX_STILL_WATCHES 1
/* The crash path has begun: every processor in the table has been told to stop, or is `crashed`. */
#define VIRTAX_STILL_ASKED 2

struct virtax_still_head {
	u64 magic;
	u64 number;
	/* How many entries the table has. */
	u32 size;
	u32 state;
	/* The processor that runs the crash path, and later the second kernel. */
	u32 crashed;
	/* The time counter's kHz, and what it said when the stop began. */
	u32 khz;
	u64 asked;
	/* 1: this kernel did not crash. It went over to the next one because it was told to. */
	u32 planned;
	u32 unused;
};

struct virtax_still {
	/* The processor's APIC id. */
	u32 cpu;
	u32 answered;
};

/* What CPUID says about the performance counters of a processor, for zig/counters.zig, which says what each word is. */
struct virtax_counters_said {
	u32 amd;
	u32 more;
	u32 amd_version;
	u32 amd_counters;
	u32 counters;
	u32 fixed;
};
/* As many registers as virtax_counters() fills in at most. */
#define VIRTAX_COUNTERS 20

/* The room for the crash path in kept memory (keep.c), NULL when there is none. */
void *virtax_keep_room(u64 *size);

/*
 * Called for each processor in the crash path, before it says that it has
 * stopped: whatever has to be saved of it is saved here, or its answer would
 * promise too much. `regs` is what the interrupt broke off, NULL on the
 * processor that crashed.
 */
void virtax_crash_save(unsigned int cpu, struct pt_regs *regs);

#ifdef CONFIG_X86_64
/* Whether the stop that comes is one that somebody ordered. False when no stop is watched. */
bool virtax_still_plan(bool planned);
/* The addresses of functions of the kernel (NAME) and of its modules (MODULE:NAME), in the order of their names. */
int virtax_find_functions(const char *const *names, unsigned long *at, unsigned int count);
void virtax_still_start(void);
void virtax_still_end(void);
#else
static inline void virtax_still_start(void)
{
}
static inline void virtax_still_end(void)
{
}
#endif

#endif
