#ifndef VIRTAX_CRASH_H
#define VIRTAX_CRASH_H

#include <linux/ioctl.h>
#include <linux/types.h>

/*
 * What the crash path writes down of the machines' processors, interrupt
 * controllers and clock, for the second kernel to go on from. It copies KVM's
 * own structs as they lie, and beside them what only a processor of this
 * server knew. Nothing is worked out here: that is done by a program of the
 * second Linux (raise/state), which can say what it does not understand.
 *
 * No place inside a struct of KVM or of the kernel is known here. All of them
 * come in through VIRTAX_CRASH_ARM as text, found by name in the running
 * kernel's own type information, and that text lies in the record too.
 *
 * The record starts VIRTAX_STILL_ROOM bytes into the room for the crash path.
 * All places in the head are counted from the head's start.
 */
#define VIRTAX_CRASH_MAGIC 0x3148534152435856ULL /* "VXCRASH1" */
#define VIRTAX_CRASH_VERSION 1

/* What the record is. */
#define VIRTAX_CRASH_READY 1	/* a crash would fill it */
#define VIRTAX_CRASH_BEGUN 2	/* the crash path is at it */
#define VIRTAX_CRASH_WHOLE 3	/* every kept processor and machine is in it */
#define VIRTAX_CRASH_LOOK 4	/* no crash: a copy that somebody asked for */

#define VIRTAX_CRASH_HOST 4096
#define VIRTAX_CRASH_XSAVE 3904
#define VIRTAX_CRASH_NOBODY (~0U)
#define VIRTAX_CRASH_NOT_KNOWN (~0U - 1)
/*
 * Two marks, put at each entry into the guest where the processor writes over
 * them. In the exit code of its control block: still there, and the guest has
 * not run since. In the head of its state parts in memory, a bit that no
 * processor sets (XCOMP_BV): still there, and nothing has written the guest's
 * registers to memory since, so the newest are in the processor.
 */
#define VIRTAX_CRASH_NOT_RUN 0x56585254U
#define VIRTAX_CRASH_LOADED (1ULL << 62)

struct virtax_crash_head {
	u64 magic;
	u32 version;
	u32 state;
	/* The number of the watch over the stop of the processors (still.h) that this belongs to. */
	u64 number;
	/* The text of VIRTAX_CRASH_ARM. */
	u64 names;
	u64 names_size;
	/* Three tables: the server's processors, the machines, and the machines' processors. */
	u64 hosts;
	u64 machines;
	u64 processors;
	u32 hosts_count;
	u32 host_size;
	u32 machines_count;
	u32 machine_size;
	u32 processors_count;
	u32 processor_size;
	/* Where the pieces of a machine and of a processor start in their entry. */
	u32 machine_at[4];
	u32 processor_at[12];
	/* The time counter's kHz; the processor that ran the crash path. */
	u32 khz;
	u32 crashed;
	/* The moment the machines stopped, after every processor had: the time counter and the kernel's clocks, in ns. */
	u64 counter;
	u64 realtime;
	u64 monotonic;
	/* What KVM counts a machine's clock from when it has no master clock. */
	u64 base;
	/* VIRTAX_CRASH_SPEC_CTRL: the guests' SPEC_CTRL lies in their control blocks. */
	u32 flags;
	u32 reserved;
	/* The state parts XSAVE can hold here, the supervisor's among them, and of each its size, place and alignment. */
	u64 parts;
	u64 supervisor_parts;
	u32 part_size[32];
	u32 part_at[32];
	u32 part_flags[32];
};

#define VIRTAX_CRASH_SPEC_CTRL 1

/* One for each processor of the server: what dies with it. Written by itself as it stops. */
struct virtax_crash_host {
	/* Not 0: written, in the crash that this record is of. */
	u32 written;
	/* The machines' processor whose thread was running here, or VIRTAX_CRASH_NOBODY. */
	u32 processor;
	u64 counter;
	u32 flags;
	u32 pkru;
	u64 debug[4];
	/* The parts that `xsave` was asked for. */
	u64 parts;
	/* What the stop broke off: its address, and its name with the place in it. Only to be shown. */
	u64 address;
	char where[96];
	/*
	 * Only of the processor that crashed: the machine whose guest or monitor
	 * it was at work for, as its place in the table and one more. 0 is no
	 * machine, or an interrupt that came there by chance.
	 */
	u32 guilty;
	u8 xsave[VIRTAX_CRASH_XSAVE] __aligned(64);
};

#define VIRTAX_CRASH_HAS_PKRU 1

enum virtax_crash_machine_piece {
	VIRTAX_CRASH_KVM,
	VIRTAX_CRASH_IOAPIC,
	VIRTAX_CRASH_PIC,
	VIRTAX_CRASH_MACHINE_PIECES,
};

struct virtax_crash_machine {
	/* Who the monitor says it is; `used` is 0 where nobody is kept. */
	u64 machine;
	u32 used;
	u32 whole;
	u32 size[VIRTAX_CRASH_MACHINE_PIECES];
};

enum virtax_crash_processor_piece {
	VIRTAX_CRASH_SVM,
	VIRTAX_CRASH_VMCB,
	VIRTAX_CRASH_LAPIC,
	VIRTAX_CRASH_APIC,
	VIRTAX_CRASH_FPSTATE,
	VIRTAX_CRASH_CPUID,
	VIRTAX_CRASH_RUN,
	VIRTAX_CRASH_PORT,
	VIRTAX_CRASH_HYPERV,
	VIRTAX_CRASH_PROCESSOR_PIECES,
};

/*
 * Notes about what KVM is in the middle of. The guest's processor makes them
 * itself, each before KVM does what it is about, and each counts only until
 * the next entry: a note's `_in` is the number of the last entry before it,
 * and 0 is no note.
 */
struct virtax_crash_processor {
	u32 used;
	/* The entry in `machines` and the processor's own number. */
	u32 machine;
	u32 id;
	u32 whole;
	/* The server's processor that its thread was running on, or VIRTAX_CRASH_NOBODY. */
	u32 host;
	/* 1 from KVM's entry into the guest until KVM has noted the exit. */
	u32 inside;
	u64 entries;
	/* How long its thread has run, in ns. */
	u64 runtime;
	/* As the guest left: its PKRU, and its debug registers if it had them for itself. */
	u64 pkru_in;
	u64 debug_in;
	u64 debug[4];
	u32 pkru;
	/* A trap that ended this stretch is not the guest's: KVM steps over an instruction by itself. */
	u32 stepping;
	/* The vector KVM began to take from waiting to in service. */
	u64 taken_in;
	u32 taken;
	/*
	 * The guest had ended this interrupt in its own memory, and KVM began to
	 * note it; or none, VIRTAX_CRASH_NOBODY; or VIRTAX_CRASH_NOT_KNOWN.
	 */
	u32 ended;
	u64 ended_in;
	/* How many NMIs waited or were under way when KVM began to hand events to the guest. */
	u64 nmis_in;
	u32 nmis;
	u32 reserved;
	/* KVM began to take the event back that it had handed over. */
	u64 back_in;
	/*
	 * KVM's last_guest_tsc as the guest left. Still the same, and KVM has not
	 * finished leaving: what the guest has changed is not in its fields yet.
	 */
	u64 left;
	/* KVM began to take an interrupt from the old controller (PIC). */
	u64 old_in;
	/* The offer in the guest's memory to end an interrupt there (the crash path takes it back). */
	u32 offer;
	u32 size[VIRTAX_CRASH_PROCESSOR_PIECES];
};

/* `offer`: there was none; it stood; the guest had taken it; it could not be read. */
#define VIRTAX_CRASH_NO_OFFER 0
#define VIRTAX_CRASH_OFFER_STANDS 1
#define VIRTAX_CRASH_OFFER_TAKEN 2
#define VIRTAX_CRASH_OFFER_LOST 3

/* Why a processor is not kept. */
enum virtax_crash_why {
	VIRTAX_CRASH_KEPT,
	VIRTAX_CRASH_NOT_ARMED,
	VIRTAX_CRASH_NO_ROOM,
	VIRTAX_CRASH_NOT_A_PROCESSOR,
	VIRTAX_CRASH_OTHER_KIND,
	VIRTAX_CRASH_OTHER_KVM,
	VIRTAX_CRASH_OTHER_MACHINE,
	VIRTAX_CRASH_ENCRYPTED,
	VIRTAX_CRASH_NO_CHIPS,
	VIRTAX_CRASH_APICV,
	VIRTAX_CRASH_PARTS,
	VIRTAX_CRASH_CPUID_LONG,
	VIRTAX_CRASH_TWICE,
	VIRTAX_CRASH_NOT_WATCHED,
	VIRTAX_CRASH_BUSY,
};

/*
 * On /dev/virtax-crash. A file keeps one machine: from the first processor it
 * is given until it is closed.
 */
struct virtax_crash_arm {
	/* Lines of text, "name place size", as raise/state writes them. */
	u64 text;
	u64 size;
	/* Out: what is wrong with it, in words; empty when it is taken. */
	char refused[128];
};

struct virtax_crash_keep {
	/* What the machine is called in the record. */
	u64 machine;
	/* The file of its processor, from KVM_CREATE_VCPU. */
	s32 processor;
	/* Out: enum virtax_crash_why. */
	u32 why;
};

struct virtax_crash_look {
	/* Where a record of this machine alone goes, as a crash would leave it now, and how much there is room for. */
	u64 to;
	/* In: the room. Out: the bytes of the record. */
	u64 size;
};

/*
 * This kernel goes over to the second one that is loaded, on purpose and with
 * every processor stopped in good order before. It comes back only when that
 * was not possible, and then nothing has changed. The second kernel need not be
 * of this one's build. Whether its module can take the kept region over is for
 * the caller to look at before (keep_format).
 */
struct virtax_crash_change {
	/* Out: why not, in words. */
	char refused[128];
};

#define VIRTAX_CRASH_ARM _IOWR('x', 64, struct virtax_crash_arm)
#define VIRTAX_CRASH_KEEP _IOWR('x', 65, struct virtax_crash_keep)
#define VIRTAX_CRASH_LOOK_AT _IOWR('x', 66, struct virtax_crash_look)
#define VIRTAX_CRASH_CHANGE _IOR('x', 67, struct virtax_crash_change)

#ifdef CONFIG_X86_64
void virtax_crash_start(void);
void virtax_crash_end(void);
#else
static inline void virtax_crash_start(void)
{
}
static inline void virtax_crash_end(void)
{
}
#endif

#endif
