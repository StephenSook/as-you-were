#include <linux/cpu.h>
#include <linux/cpuhotplug.h>
#include <linux/crash_dump.h>
#include <linux/ftrace.h>
#include <linux/kprobes.h>
#include <linux/kvm_para.h>
#include <linux/module.h>
#include <linux/objtool.h>
#include <linux/pgtable.h>
#include <linux/random.h>
#include <linux/slab.h>
#include <asm/desc_defs.h>
#include <asm/msr.h>
#include <asm/nospec-branch.h>
#include <asm/segment.h>
#include <asm/smp.h>
#include <asm/special_insns.h>
#include <asm/trapnr.h>
#include <asm/tsc.h>

#include "still.h"
#include "virtax.h"

static struct virtax_still_head *head;
static struct virtax_still *table;
static int hotplug;
/* What KVM offers to this Linux, when that runs in a virtual machine. */
static u32 offers;

void notrace __weak virtax_crash_save(unsigned int cpu, struct pt_regs *regs)
{
}

/*
 * A server can be a virtual machine itself. KVM under it writes into a page of
 * each processor, also when that has stopped for good, and the page may be
 * somebody else's by then. Linux ends this only for the processor that crashed.
 */
static __always_inline void virtax_still_unshare(void)
{
	if (offers & BIT(KVM_FEATURE_STEAL_TIME))
		native_wrmsr(MSR_KVM_STEAL_TIME, 0, 0);
	if (offers & BIT(KVM_FEATURE_PV_EOI))
		native_wrmsr(MSR_KVM_PV_EOI_EN, 0, 0);
	if (offers & BIT(KVM_FEATURE_ASYNC_PF))
		native_wrmsr(MSR_KVM_ASYNC_PF_EN, 0, 0);
	if (offers & BIT(KVM_FEATURE_CLOCKSOURCE2))
		native_wrmsr(MSR_KVM_SYSTEM_TIME_NEW, 0, 0);
}

/*
 * A counter of performance counts on after its kernel has crashed, and tells
 * by an interrupt that cannot be held off when it runs over. Linux itself uses
 * one on each processor to see that one hangs. The next kernel knows nothing of
 * it, and on some servers it is set to end by an interrupt that it does not know.
 */
static u32 counters[VIRTAX_COUNTERS];
static unsigned int counting;

/* After everything is saved: until then they may still belong to a machine. */
static __always_inline void virtax_still_uncount(void)
{
	unsigned int number;

	for (number = 0; number < counting; number++)
		native_wrmsr(counters[number], 0, 0);
}

static void virtax_still_counters(void)
{
	struct virtax_counters_said said = {
		.amd = boot_cpu_data.x86_vendor == X86_VENDOR_AMD || boot_cpu_data.x86_vendor == X86_VENDOR_HYGON,
	};
	u32 found, number, low, high;

	if (cpuid_eax(0) >= 10) {
		said.counters = cpuid_eax(10);
		said.fixed = cpuid_edx(10);
	}
	if (cpuid_eax(0x80000000) >= 0x80000001)
		said.more = cpuid_ecx(0x80000001);
	if (cpuid_eax(0x80000000) >= 0x80000022) {
		said.amd_version = cpuid_eax(0x80000022);
		said.amd_counters = cpuid_ebx(0x80000022);
	}
	found = virtax_counters(&said, counters);
	counting = 0;
	/* A computer below this one can name some and not have them. There is no way out of a write that fails in a crash. */
	for (number = 0; number < found; number++)
		if (!rdmsr_safe(counters[number], &low, &high))
			counters[counting++] = counters[number];
	pr_info("virtax_host: a crash switches %u of %u registers for performance counters off\n", counting, found);
}

/* Linux has asked for this too, but does not tell modules. */
static u32 virtax_still_offers(void)
{
	u32 base, last, name[3];

	if (!boot_cpu_has(X86_FEATURE_HYPERVISOR))
		return 0;
	for (base = 0x40000000; base < 0x40010000; base += 0x100) {
		cpuid(base, &last, &name[0], &name[1], &name[2]);
		if (!memcmp(name, KVM_SIGNATURE, sizeof(name)))
			return cpuid_eax(base | KVM_CPUID_FEATURES);
	}
	return 0;
}

/*
 * Where a processor stands that has stopped. Linux lets it stand in its own
 * code, on its own page tables. But that memory belongs to the next kernel
 * soon, and a processor that sleeps still wakes: for a system management
 * interrupt, for a machine check, or for the stop of the next crash. It would
 * run whatever is there by then.
 *
 * So there is a place in kept memory with all that a sleeping processor needs:
 * its code, page tables that map 2 MiB around it to the same addresses, and a
 * table that sends every exception back to sleep. Nothing in it belongs to one
 * processor or one kernel, and only the stack is ever written.
 */
#define STAND_CODE 0
#define STAND_EXCEPTIONS 1
#define STAND_LEVEL5 2
#define STAND_LEVEL4 3
#define STAND_LEVEL3 4
#define STAND_LEVEL2 5
#define STAND_FIXED (6 * PAGE_SIZE)
/* A page as the stack of all: what an exception leaves there is never read. */
#define STAND_SIZE (STAND_FIXED + PAGE_SIZE)
static_assert(VIRTAX_STILL_STAND + STAND_SIZE <= VIRTAX_STILL_ROOM);

#define STAND_CODE_SIZE 1024
struct virtax_still_stand {
	u8 code[STAND_CODE_SIZE];
	u64 segments[GDT_ENTRY_KERNEL_CS + 1];
	struct desc_ptr segments_at;
	struct desc_ptr exceptions_at;
};

/*
 * Comes here with rax: the page tables of this place, rbx: cr4 without global
 * pages, so that nothing of the old tables stays in the processor, rdi and esi:
 * where the answer goes and what it is, r8: the start of this code, r9 and r10:
 * the two tables' descriptors, r11: the stack.
 */
asm(".pushsection .rodata\n"
    "virtax_stand_code:\n"
    "	endbr64\n"
    "	mov %rbx, %cr4\n"
    "	mov %rax, %cr3\n"
    "	lgdt (%r9)\n"
    "	lidt (%r10)\n"
    "	mov %r11, %rsp\n"
    "	mov %esi, (%rdi)\n"
    "1:	cli\n"
    "	hlt\n"
    "	jmp 1b\n"
    "virtax_stand_exception:\n"
    "	endbr64\n"
    "	mov %r11, %rsp\n"
    "	jmp 1b\n"
    /* The next one restarts the server when this one does not count as handled. */
    "virtax_stand_machine_check:\n"
    "	endbr64\n"
    "	mov %r11, %rsp\n"
    "	mov $" __stringify(MSR_IA32_MCG_STATUS) ", %ecx\n"
    "	xor %eax, %eax\n"
    "	xor %edx, %edx\n"
    "	wrmsr\n"
    "	jmp 1b\n"
    "	.org virtax_stand_code + " __stringify(STAND_CODE_SIZE) "\n"
    ".popsection\n");
extern const u8 virtax_stand_code[], virtax_stand_exception[], virtax_stand_machine_check[];

/* The physical address of the place, the page tables on it, and those that lead there from this kernel. */
static u64 stand, stand_tables, stand_way;
static pgd_t *way;

/* The same bytes each time, for the same address. */
static void virtax_stand_write(void *to, u64 at)
{
	struct virtax_still_stand *first = to;
	gate_desc *exceptions = to + STAND_EXCEPTIONS * PAGE_SIZE;
	/* With the marks that a processor would otherwise set when it uses them. */
	const u64 table = _PAGE_PRESENT | _PAGE_RW | _PAGE_ACCESSED | _PAGE_DIRTY;
	unsigned int vector;

	memset(to, 0, STAND_FIXED);
	memcpy(first->code, virtax_stand_code, STAND_CODE_SIZE);
	/* 64-bit code for the kernel, present and used. */
	first->segments[GDT_ENTRY_KERNEL_CS] = 0x00af9b000000ffffULL;
	first->segments_at.size = sizeof(first->segments) - 1;
	first->segments_at.address = at + offsetof(struct virtax_still_stand, segments);
	first->exceptions_at.size = 256 * sizeof(*exceptions) - 1;
	first->exceptions_at.address = at + STAND_EXCEPTIONS * PAGE_SIZE;
	for (vector = 0; vector < 256; vector++) {
		const u8 *code = vector == X86_TRAP_MC ? virtax_stand_machine_check : virtax_stand_exception;
		u64 there = at + (code - virtax_stand_code);

		exceptions[vector] = (gate_desc){
			.offset_low = (u16)there,
			.offset_middle = (u16)(there >> 16),
			.offset_high = (u32)(there >> 32),
			.segment = __KERNEL_CS,
			.bits = { .type = GATE_INTERRUPT, .p = 1 },
		};
	}
	*(u64 *)(to + STAND_LEVEL5 * PAGE_SIZE + (at >> 48 & 511) * sizeof(u64)) = (at + STAND_LEVEL4 * PAGE_SIZE) | table;
	*(u64 *)(to + STAND_LEVEL4 * PAGE_SIZE + (at >> 39 & 511) * sizeof(u64)) = (at + STAND_LEVEL3 * PAGE_SIZE) | table;
	*(u64 *)(to + STAND_LEVEL3 * PAGE_SIZE + (at >> 30 & 511) * sizeof(u64)) = (at + STAND_LEVEL2 * PAGE_SIZE) | table;
	*(u64 *)(to + STAND_LEVEL2 * PAGE_SIZE + (at >> 21 & 511) * sizeof(u64)) = (at & PMD_MASK) | table | _PAGE_PSE;
}

/* What is wrong, or NULL. */
static const char *virtax_stand_start(void *room)
{
	u64 room_at = slow_virt_to_phys(room);
	const bool five = pgtable_l5_enabled();
	void *new;
	pgd_t *top;
	unsigned int at;

	if (smp_ops.stop_this_cpu)
		return "somebody else has a place for processors that stopped";
	if (cpu_feature_enabled(X86_FEATURE_FRED))
		return "processors with FRED on need another table for exceptions";
	if ((room_at & PMD_MASK) != ((room_at + VIRTAX_STILL_ROOM - 1) & PMD_MASK) || room_at >> 46)
		return "the room lies where one page of 2 MiB does not map it";
	stand = room_at + VIRTAX_STILL_STAND;

	new = kzalloc(STAND_FIXED, GFP_KERNEL);
	way = (pgd_t *)get_zeroed_page(GFP_KERNEL);
	if (!new || !way) {
		kfree(new);
		free_page((unsigned long)way);
		return "no memory";
	}
	virtax_stand_write(new, stand);
	if (memcmp(room + VIRTAX_STILL_STAND, new, STAND_FIXED)) {
		/* Processors of the kernel that crashed may stand there. */
		if (is_kdump_kernel()) {
			kfree(new);
			free_page((unsigned long)way);
			return "another version of this module has made the place where stopped processors stand";
		}
		memcpy(room + VIRTAX_STILL_STAND, new, STAND_FIXED);
	}

	/* This kernel's own half of its page tables, and in the other half the way to that place. */
	top = new + (five ? STAND_LEVEL5 : STAND_LEVEL4) * PAGE_SIZE;
	at = five ? stand >> 48 & 511 : stand >> 39 & 511;
	memcpy(way + PTRS_PER_PGD / 2, (pgd_t *)__va(read_cr3_pa()) + PTRS_PER_PGD / 2, PAGE_SIZE / 2);
	way[at] = top[at];
	stand_tables = stand + (five ? STAND_LEVEL5 : STAND_LEVEL4) * PAGE_SIZE;
	stand_way = __pa(way);
	kfree(new);
	return NULL;
}

/*
 * The end of the stop, on each processor but the one that crashed. Nothing is
 * left to do for it in this kernel: the crash path calls this last.
 */
static void notrace virtax_stand(void)
{
	register u64 code asm("r8") = stand;
	register u64 segments asm("r9") = stand + offsetof(struct virtax_still_stand, segments_at);
	register u64 exceptions asm("r10") = stand + offsetof(struct virtax_still_stand, exceptions_at);
	register u64 stack asm("r11") = stand + STAND_SIZE;
	u64 answer = stand - VIRTAX_STILL_STAND + VIRTAX_STILL_TABLE +
		     raw_smp_processor_id() * sizeof(struct virtax_still) + offsetof(struct virtax_still, answered);

	/* What was saved of this processor has to be there before its answer is. */
	wmb();
	asm volatile("mov %[way], %%cr3\n\t"
		     ANNOTATE_RETPOLINE_SAFE "\n\t"
		     "jmp *%[code]"
		     :
		     : [way] "r"(stand_way), [code] "r"(code), "a"(stand_tables),
		       "b"(__read_cr4() & ~(X86_CR4_PGE | X86_CR4_PCIDE)), "D"(answer), "S"((u32)head->number),
		       "r"(segments), "r"(exceptions), "r"(stack)
		     : "memory");
	unreachable();
}
STACK_FRAME_NON_STANDARD(virtax_stand);

/*
 * The two places are in the crash path itself. A panic notifier would come too
 * late: the second kernel starts before any of them. Both run where the
 * processor's work is over for good, so nothing here may wait or fail.
 */

/* On the processor that crashed, before it tells the others to stop. */
static void notrace virtax_still_ask(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				     struct ftrace_regs *regs)
{
	unsigned int cpu = raw_smp_processor_id();

	head->crashed = cpu;
	head->asked = rdtsc_ordered();
	virtax_crash_save(cpu, NULL);
	virtax_still_uncount();
	smp_wmb();
	WRITE_ONCE(table[cpu].answered, (u32)head->number);
	smp_wmb();
	WRITE_ONCE(head->state, VIRTAX_STILL_ASKED);
}

/* On each other processor, in the interrupt that tells it to stop. It never leaves that: see virtax_stand. */
static void notrace virtax_still_stop(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				      struct ftrace_regs *regs)
{
	virtax_still_unshare();
	virtax_crash_save(raw_smp_processor_id(), (struct pt_regs *)ftrace_regs_get_argument(regs, 1));
	virtax_still_uncount();
}

/*
 * Permanent: they must not go quiet when somebody switches function tracing
 * off. No protection against recursion, which could swallow the one call that
 * counts: neither function calls anything that is traced.
 */
static struct ftrace_ops asking = { .func = virtax_still_ask, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops stopping = { .func = virtax_still_stop, .flags = FTRACE_OPS_FL_PERMANENT };

/*
 * Where these functions begin. One of a module has that module's name before a
 * colon. ftrace takes names too, but then it looks up the name of everything
 * that it can follow, and for each function of a module the kernel goes through
 * that module's whole table: beside a large graphics driver one name took more
 * than a second (ftrace_match_record in kernel/trace/ftrace.c). A probe that is
 * never set is the kernel's own way from a name to an address.
 */
int virtax_find_functions(const char *const *names, unsigned long *at, unsigned int count)
{
	struct kprobe **list = kcalloc(count, sizeof(*list), GFP_KERNEL);
	struct kprobe *probes = kcalloc(count, sizeof(*probes), GFP_KERNEL);
	unsigned int number;
	int error = -ENOMEM;

	if (!list || !probes)
		goto free;
	for (number = 0; number < count; number++) {
		probes[number].symbol_name = names[number];
		probes[number].flags = KPROBE_FLAG_DISABLED;
		list[number] = probes + number;
	}
	error = register_kprobes(list, count);
	if (error)
		goto free;
	for (number = 0; number < count; number++)
		at[number] = (unsigned long)probes[number].addr;
	unregister_kprobes(list, count);
free:
	kfree(probes);
	kfree(list);
	return error;
}

static int virtax_still_hook(struct ftrace_ops *ops, unsigned long function)
{
	int error = ftrace_set_filter_ip(ops, function, 0, 1);

	return error ?: register_ftrace_function(ops);
}

/*
 * A processor counts from before it is started until after it is gone, not only
 * while it is online: in between it runs code of this kernel too.
 */
static int virtax_still_started(unsigned int cpu)
{
	table[cpu].cpu = per_cpu(x86_cpu_to_apicid, cpu);
	WRITE_ONCE(table[cpu].answered, ~(u32)head->number);
	return 0;
}

static int virtax_still_gone(unsigned int cpu)
{
	WRITE_ONCE(table[cpu].answered, 0);
	return 0;
}

bool virtax_still_plan(bool planned)
{
	if (!head)
		return false;
	WRITE_ONCE(head->planned, planned);
	return true;
}

/* The number of this watch and where its answers lie, for whoever loads the second kernel. Empty: nothing is watched. */
static int virtax_still_say(char *buffer, const struct kernel_param *param)
{
	if (!head)
		return 0;
	return sysfs_emit(buffer, "%016llx %#llx\n", head->number, (u64)slow_virt_to_phys(head));
}

static const struct kernel_param_ops still_ops = { .get = virtax_still_say };
module_param_cb(still, &still_ops, NULL, 0444);
MODULE_PARM_DESC(still, "the number of this watch over the stop of the processors and the physical address of its answers (read only)");

static int virtax_still_count(char *buffer, const struct kernel_param *param)
{
	unsigned int cpu, watched = 0;

	for (cpu = 0; head && cpu < head->size; cpu++)
		watched += READ_ONCE(table[cpu].answered) == ~(u32)head->number;
	return sysfs_emit(buffer, "%u\n", watched);
}

static const struct kernel_param_ops watched_ops = { .get = virtax_still_count };
module_param_cb(still_watched, &watched_ops, NULL, 0444);
MODULE_PARM_DESC(still_watched, "how many processors would have to answer the stop now (read only)");

static void virtax_still_forget(void)
{
	if (head)
		head->magic = 0;
	head = NULL;
}

/*
 * A module that cannot watch, or that has no kept region to write into, still
 * works as virtax's own: then `still` is empty, and nobody calls the server
 * protected.
 */
void virtax_still_start(void)
{
	static const char *const names[] = { "kdump_nmi_callback", "kdump_nmi_shootdown_cpus" };
	unsigned long at[ARRAY_SIZE(names)];
	const char *what;
	u64 size;
	void *room = virtax_keep_room(&size);
	int error;

	if (!room)
		return;
	if (size < VIRTAX_STILL_ROOM ||
	    VIRTAX_STILL_TABLE + nr_cpu_ids * sizeof(struct virtax_still) > VIRTAX_STILL_STAND) {
		pr_err("virtax_host: no room for the answers of %u processors: their stop is not watched\n", nr_cpu_ids);
		virtax_still_forget();
		return;
	}
	memset(room, 0, VIRTAX_STILL_STAND);
	what = virtax_stand_start(room);
	if (what) {
		pr_err("virtax_host: %s: the stop of the processors is not watched\n", what);
		virtax_still_forget();
		return;
	}
	table = room + VIRTAX_STILL_TABLE;
	head = room;
	/* Neither half of the pair may look like a processor that was never started. */
	do
		head->number = get_random_u64();
	while (!(u32)head->number || !~(u32)head->number);
	head->size = nr_cpu_ids;
	head->crashed = ~0U;
	head->khz = tsc_khz;
	head->state = VIRTAX_STILL_WATCHES;

	offers = virtax_still_offers();
	virtax_still_counters();

	what = "count the processors";
	hotplug = cpuhp_setup_state(CPUHP_BP_PREPARE_DYN, "virtax:still", virtax_still_started, virtax_still_gone);
	error = hotplug;
	if (error < 0)
		goto forget;
	what = "find the crash path";
	error = virtax_find_functions(names, at, ARRAY_SIZE(names));
	if (error)
		goto uncount;
	what = "follow the stop of the others";
	error = virtax_still_hook(&stopping, at[0]);
	if (error)
		goto uncount;
	what = "follow the crash path";
	error = virtax_still_hook(&asking, at[1]);
	if (error)
		goto unhook;
	smp_ops.stop_this_cpu = virtax_stand;
	smp_wmb();
	head->magic = VIRTAX_STILL_MAGIC;
	return;
unhook:
	unregister_ftrace_function(&stopping);
uncount:
	cpuhp_remove_state_nocalls(hotplug);
forget:
	free_page((unsigned long)way);
	virtax_still_forget();
	pr_err("virtax_host: cannot %s (%d): the stop of the processors is not watched\n", what, error);
}

void virtax_still_end(void)
{
	if (!head)
		return;
	smp_ops.stop_this_cpu = NULL;
	unregister_ftrace_function(&asking);
	unregister_ftrace_function(&stopping);
	cpuhp_remove_state_nocalls(hotplug);
	free_page((unsigned long)way);
	virtax_still_forget();
}
