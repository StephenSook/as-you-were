#include <linux/bitops.h>
#include <linux/cpumask.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/preempt.h>
#include <linux/sizes.h>
#include <linux/smp.h>
#include <linux/string.h>
#include <linux/uaccess.h>
#include <asm/debugreg.h>
#include <asm/hardirq.h>
#include <asm/io.h>
#include <asm/msr.h>
#include <asm/nmi.h>
#include <asm/special_insns.h>
#include <asm/tsc.h>
#include <asm/vmx.h>

#include "crash.h"
#include "crash_vmx.h"

/*
 * What is asked of a machine's control structure: what a machine that goes on
 * needs of it (raise/state/src/vmx.rs), and no more, as in a server that is
 * itself a machine each of these questions can go to the server below it.
 */
#define VIRTAX_CRASH_VMX_LIST(field) \
	field(TSC_OFFSET, 0x2010) \
	field(GUEST_IA32_DEBUGCTL, 0x2802) \
	field(GUEST_BNDCFGS, 0x2812) \
	field(VM_ENTRY_INTR_INFO_FIELD, 0x4016) \
	field(VM_ENTRY_EXCEPTION_ERROR_CODE, 0x4018) \
	field(VM_EXIT_INTR_INFO, 0x4404) \
	field(IDT_VECTORING_INFO_FIELD, 0x4408) \
	field(IDT_VECTORING_ERROR_CODE, 0x440a) \
	field(GUEST_ES_SELECTOR, 0x0800) \
	field(GUEST_CS_SELECTOR, 0x0802) \
	field(GUEST_SS_SELECTOR, 0x0804) \
	field(GUEST_DS_SELECTOR, 0x0806) \
	field(GUEST_FS_SELECTOR, 0x0808) \
	field(GUEST_GS_SELECTOR, 0x080a) \
	field(GUEST_LDTR_SELECTOR, 0x080c) \
	field(GUEST_TR_SELECTOR, 0x080e) \
	field(GUEST_ES_LIMIT, 0x4800) \
	field(GUEST_CS_LIMIT, 0x4802) \
	field(GUEST_SS_LIMIT, 0x4804) \
	field(GUEST_DS_LIMIT, 0x4806) \
	field(GUEST_FS_LIMIT, 0x4808) \
	field(GUEST_GS_LIMIT, 0x480a) \
	field(GUEST_LDTR_LIMIT, 0x480c) \
	field(GUEST_TR_LIMIT, 0x480e) \
	field(GUEST_ES_AR_BYTES, 0x4814) \
	field(GUEST_CS_AR_BYTES, 0x4816) \
	field(GUEST_SS_AR_BYTES, 0x4818) \
	field(GUEST_DS_AR_BYTES, 0x481a) \
	field(GUEST_FS_AR_BYTES, 0x481c) \
	field(GUEST_GS_AR_BYTES, 0x481e) \
	field(GUEST_LDTR_AR_BYTES, 0x4820) \
	field(GUEST_TR_AR_BYTES, 0x4822) \
	field(GUEST_ES_BASE, 0x6806) \
	field(GUEST_CS_BASE, 0x6808) \
	field(GUEST_SS_BASE, 0x680a) \
	field(GUEST_DS_BASE, 0x680c) \
	field(GUEST_FS_BASE, 0x680e) \
	field(GUEST_GS_BASE, 0x6810) \
	field(GUEST_LDTR_BASE, 0x6812) \
	field(GUEST_TR_BASE, 0x6814) \
	field(GUEST_GDTR_LIMIT, 0x4810) \
	field(GUEST_IDTR_LIMIT, 0x4812) \
	field(GUEST_INTERRUPTIBILITY_INFO, 0x4824) \
	field(GUEST_ACTIVITY_STATE, 0x4826) \
	field(GUEST_SYSENTER_CS, 0x482a) \
	field(EXIT_QUALIFICATION, 0x6400) \
	field(GUEST_CR0, 0x6800) \
	field(GUEST_CR3, 0x6802) \
	field(GUEST_CR4, 0x6804) \
	field(GUEST_GDTR_BASE, 0x6816) \
	field(GUEST_IDTR_BASE, 0x6818) \
	field(GUEST_DR7, 0x681a) \
	field(GUEST_RSP, 0x681c) \
	field(GUEST_RIP, 0x681e) \
	field(GUEST_RFLAGS, 0x6820) \
	field(GUEST_PENDING_DBG_EXCEPTIONS, 0x6822) \
	field(GUEST_SYSENTER_ESP, 0x6824) \
	field(GUEST_SYSENTER_EIP, 0x6826) \
	field(GUEST_S_CET, 0x6828) \
	field(GUEST_SSP, 0x682a) \
	field(GUEST_INTR_SSP_TABLE, 0x682c) \
	field(HOST_RIP, 0x6c16)

#define VIRTAX_CRASH_VMX_NUMBER(name, number) number,
#define VIRTAX_CRASH_VMX_IS(name, number) static_assert(name == number);
static const u32 virtax_crash_vmx_list[] = { VIRTAX_CRASH_VMX_LIST(VIRTAX_CRASH_VMX_NUMBER) };
VIRTAX_CRASH_VMX_LIST(VIRTAX_CRASH_VMX_IS)
static_assert(ARRAY_SIZE(virtax_crash_vmx_list) <= VIRTAX_CRASH_VMX_FIELDS);

#define VIRTAX_CRASH_VMX_PLACES(place) \
	place(EXIT, "vcpu_vmx.vt.exit_reason.full") \
	place(LOADED, "vcpu_vmx.loaded_vmcs") \
	place(VMCS, "loaded_vmcs.vmcs") \
	place(ON, "loaded_vmcs.cpu") \
	place(MSRS, "loaded_vmcs.msr_bitmap")

enum virtax_crash_vmx_place {
#define VIRTAX_CRASH_VMX_ID(id, name) AT_##id,
	VIRTAX_CRASH_VMX_PLACES(VIRTAX_CRASH_VMX_ID)
	VIRTAX_CRASH_VMX_PLACE_COUNT,
};

static const char *const virtax_crash_vmx_names[] = {
#define VIRTAX_CRASH_VMX_NAME(id, name) name,
	VIRTAX_CRASH_VMX_PLACES(VIRTAX_CRASH_VMX_NAME)
};

static u32 places[VIRTAX_CRASH_VMX_PLACE_COUNT];

/* The registers that KVM leaves loaded for programs of the server, of those that this server has. */
static u32 shared[sizeof_field(struct virtax_crash_vmx, shared) / sizeof(u32)];

/* The processors of the server that hold no part of any control structure any more. */
static struct cpumask given;

/* What the processor says when no control structure is loaded. */
#define VIRTAX_CRASH_VMX_NOTHING (~0ULL)

/*
 * The processor's instructions, each with its answer whether it has done what
 * it was asked for. Where virtualization is off they are not possible at all,
 * and that is a no like the others.
 */
#define VIRTAX_CRASH_VMX_ASKS(instruction) \
	static __always_inline bool virtax_crash_##instruction(u64 *vmcs) \
	{ \
		u8 failed = 1; \
\
		asm volatile("1: " #instruction " %[vmcs]\n\t" \
			     "setna %[failed]\n" \
			     "2:\n" _ASM_EXTABLE(1b, 2b) \
			     : [failed] "+q"(failed), [vmcs] "+m"(*vmcs) \
			     : \
			     : "cc", "memory"); \
		return !failed; \
	}

VIRTAX_CRASH_VMX_ASKS(vmptrld)
VIRTAX_CRASH_VMX_ASKS(vmptrst)
VIRTAX_CRASH_VMX_ASKS(vmclear)

static __always_inline bool virtax_crash_vmread(u64 field, u64 *value)
{
	u64 read = 0;
	u8 failed = 1;

	asm volatile("1: vmread %[field], %[read]\n\t"
		     "setna %[failed]\n"
		     "2:\n" _ASM_EXTABLE(1b, 2b)
		     : [failed] "+q"(failed), [read] "+r"(read)
		     : [field] "r"(field)
		     : "cc");
	*value = read;
	return !failed;
}

static u64 notrace virtax_crash_vmx_loaded(void)
{
	u64 vmcs;

	return virtax_crash_vmptrst(&vmcs) ? vmcs : VIRTAX_CRASH_VMX_NOTHING;
}

/* Where a machine's control structure is, and the server's processor it was loaded on last, or less than 0. */
static bool notrace virtax_crash_vmx_find(const void *vmx, u64 *vmcs, int *on)
{
	const void *loaded, *page;

	if (copy_from_kernel_nofault(&loaded, vmx + places[AT_LOADED], sizeof(loaded)) || !loaded ||
	    copy_from_kernel_nofault(&page, loaded + places[AT_VMCS], sizeof(page)) || !virt_addr_valid(page) ||
	    copy_from_kernel_nofault(on, loaded + places[AT_ON], sizeof(*on)))
		return false;
	*vmcs = __pa(page);
	return true;
}

/* It stays loaded here. */
static bool notrace virtax_crash_vmx_take(struct virtax_crash_vmx *note, u64 vmcs)
{
	u64 begun = rdtsc_ordered();
	u32 at;

	if (!virtax_crash_vmptrld(&vmcs))
		return false;
	for (at = 0; at < ARRAY_SIZE(virtax_crash_vmx_list); at++) {
		struct virtax_crash_vmx_field *field = &note->fields[at];

		field->field = virtax_crash_vmx_list[at];
		field->wrong = !virtax_crash_vmread(field->field, &field->value);
	}
	note->count = at;
	note->ticks = rdtsc_ordered() - begun;
	return true;
}

/*
 * A Linux that ends in a non-maskable interrupt does not say what that broke
 * off, and here it can come between KVM and the guest: AMD's processors hold
 * it back there. So the last one of each processor is noted as it comes.
 */
static DEFINE_PER_CPU(struct {
	const struct pt_regs *regs;
	u64 cr2;
	unsigned int count;
}, broke);
static bool hears;

static int virtax_crash_vmx_hears(unsigned int type, struct pt_regs *regs)
{
	__this_cpu_write(broke.cr2, read_cr2());
	__this_cpu_write(broke.regs, regs);
	__this_cpu_write(broke.count, __this_cpu_read(irq_stat.__nmi_count));
	return NMI_DONE;
}

/* The same registers, in the same order, that kvm_intel tries as it loads (vmx_setup_user_return_msrs). */
static void virtax_crash_vmx_learn_shared(void)
{
	static const u32 tried[] = {
		MSR_SYSCALL_MASK, MSR_LSTAR, MSR_CSTAR, MSR_EFER, MSR_TSC_AUX, MSR_STAR, MSR_IA32_TSX_CTRL,
	};
	u32 at, count = 0;
	u64 value;

	BUILD_BUG_ON(ARRAY_SIZE(tried) >= ARRAY_SIZE(shared));
	memset(shared, 0, sizeof(shared));
	for (at = 0; at < ARRAY_SIZE(tried); at++) {
		guard(preempt)();
		if (!rdmsrq_safe(tried[at], &value) && !wrmsrq_safe(tried[at], value))
			shared[count++] = tried[at];
	}
}

const char *virtax_crash_vmx_learn(const char *text)
{
	u32 place;

	for (place = 0; place < VIRTAX_CRASH_VMX_PLACE_COUNT; place++) {
		size_t length;
		const char *line = virtax_crash_line(text, virtax_crash_vmx_names[place], &length);

		if (!line || sscanf(line, "%u ", &places[place]) != 1 || places[place] > SZ_64K)
			return virtax_crash_vmx_names[place];
	}
	virtax_crash_vmx_learn_shared();
	/* Before the others, as one of them may be what ends this Linux. */
	if (!hears && !register_nmi_handler(NMI_LOCAL, virtax_crash_vmx_hears, NMI_FLAG_FIRST, "virtax_crash"))
		hears = true;
	return NULL;
}

void virtax_crash_vmx_end(void)
{
	if (hears)
		unregister_nmi_handler(NMI_LOCAL, "virtax_crash");
	hears = false;
}

/* What the non-maskable interrupt broke off that is being handled here, or NULL. */
static const struct pt_regs *notrace virtax_crash_vmx_broke(void)
{
	return in_nmi() && __this_cpu_read(broke.count) == __this_cpu_read(irq_stat.__nmi_count) ?
		       __this_cpu_read(broke.regs) :
		       NULL;
}

u64 notrace virtax_crash_vmx_broke_at(void)
{
	const struct pt_regs *regs = virtax_crash_vmx_broke();

	return regs ? regs->ip : 0;
}

void notrace virtax_crash_vmx_enters(void *vmx)
{
	/* KVM does not read it before the processor has answered. */
	WRITE_ONCE(*(u32 *)(vmx + places[AT_EXIT]), VIRTAX_CRASH_NOT_RUN);
}

void notrace virtax_crash_vmx_leaves(struct virtax_crash_vmx *note, u64 entries)
{
	get_debugreg(note->left_dr6, 6);
	barrier();
	WRITE_ONCE(note->left_dr6_in, entries);
}

/* Whether KVM lets the guest write this register without being asked. */
static bool notrace virtax_crash_vmx_writes_itself(const void *vmx, u32 msr)
{
	/* The third quarter of the page: a bit for each of the low registers, which keeps the guest from writing it. */
	const u32 low_writes = 0x800;
	const void *loaded, *bitmap;
	u8 bits;

	return !copy_from_kernel_nofault(&loaded, vmx + places[AT_LOADED], sizeof(loaded)) && loaded &&
	       !copy_from_kernel_nofault(&bitmap, loaded + places[AT_MSRS], sizeof(bitmap)) && bitmap &&
	       !copy_from_kernel_nofault(&bits, bitmap + low_writes + msr / 8, 1) && !(bits & BIT(msr % 8));
}

void notrace virtax_crash_vmx_stops(struct virtax_crash_vmx *note, const void *vmx, const struct pt_regs *regs)
{
	/* First, as a page that is not there would change it. */
	note->cr2 = read_cr2();
	if (!regs) {
		regs = virtax_crash_vmx_broke();
		/* What this Linux has said since then may have changed it. */
		if (regs)
			note->cr2 = __this_cpu_read(broke.cr2);
	}
	get_debugreg(note->dr6, 6);
	rdmsrq(MSR_KERNEL_GS_BASE, note->kernel_gs);
	note->flags = 0;
	if (boot_cpu_has(X86_FEATURE_MSR_SPEC_CTRL)) {
		rdmsrq(MSR_IA32_SPEC_CTRL, note->spec_ctrl);
		if (virtax_crash_vmx_writes_itself(vmx, MSR_IA32_SPEC_CTRL))
			note->flags |= VIRTAX_CRASH_VMX_SPEC_CTRL;
		if (cpu_feature_enabled(X86_FEATURE_KERNEL_IBRS))
			note->flags |= VIRTAX_CRASH_VMX_IBRS;
	}
	if (regs && !user_mode(regs)) {
		const u64 registers[] = {
			regs->ax, regs->cx, regs->dx,  regs->bx,  regs->sp,  regs->bp,	regs->si,  regs->di,
			regs->r8, regs->r9, regs->r10, regs->r11, regs->r12, regs->r13, regs->r14, regs->r15,
		};

		BUILD_BUG_ON(sizeof(registers) != sizeof(note->registers));
		memcpy(note->registers, registers, sizeof(registers));
		if (copy_from_kernel_nofault(&note->top, (void *)regs->sp, sizeof(note->top)))
			note->top = 0;
		note->ip = regs->ip;
	}
	note->noted = 1;
}

void notrace virtax_crash_vmx_gives(const void *vmx, unsigned int cpu)
{
	u64 vmcs;
	int on;

	if (virtax_crash_vmx_find(vmx, &vmcs, &on) && on == cpu)
		virtax_crash_vmclear(&vmcs);
}

void notrace virtax_crash_vmx_has_given(unsigned int cpu)
{
	/* KVM loads one first, and then notes where. */
	u64 vmcs = virtax_crash_vmx_loaded();

	if (vmcs != VIRTAX_CRASH_VMX_NOTHING)
		virtax_crash_vmclear(&vmcs);
	cpumask_set_cpu(cpu, &given);
}

void notrace virtax_crash_vmx_reads(struct virtax_crash_vmx *note, const void *vmx, unsigned int cpu)
{
	unsigned int other;
	bool whole;
	u64 vmcs;
	int on;

	note->read = 0;
	note->loaded_on = VIRTAX_CRASH_VMX_NOWHERE;
	note->silent = 0;
	for_each_online_cpu(other)
		note->silent += other != cpu && !cpumask_test_cpu(other, &given);
	if (!virtax_crash_vmx_find(vmx, &vmcs, &on))
		return;
	if (on < 0) {
		whole = !note->silent || virtax_crash_vmx_loaded() == vmcs;
	} else {
		note->loaded_on = on;
		whole = on == cpu || (on < nr_cpu_ids && cpumask_test_cpu(on, &given));
	}
	if (!whole)
		return;
	note->read = virtax_crash_vmx_take(note, vmcs);
	/* KVM does this for its own next, and then virtualization is off. */
	if (on != cpu)
		virtax_crash_vmclear(&vmcs);
}

struct virtax_crash_vmx_look {
	struct virtax_crash_vmx *note;
	const void *vmx;
	bool done;
};

/* On the processor of the server that it is loaded on, which may be running another machine now. */
static void virtax_crash_vmx_look_here(void *data)
{
	struct virtax_crash_vmx_look *look = data;
	u64 vmcs, was;
	int on;

	if (!virtax_crash_vmx_find(look->vmx, &vmcs, &on) || (on >= 0 && on != smp_processor_id()))
		return;
	was = virtax_crash_vmx_loaded();
	look->done = virtax_crash_vmx_take(look->note, vmcs);
	if (on < 0)
		virtax_crash_vmclear(&vmcs);
	if (was != VIRTAX_CRASH_VMX_NOTHING && was != vmcs)
		WARN_ON_ONCE(!virtax_crash_vmptrld(&was));
}

bool virtax_crash_vmx_look(struct virtax_crash_vmx *note, const void *vmx)
{
	struct virtax_crash_vmx_look look = { .note = note, .vmx = vmx };
	u64 vmcs;
	int on;

	note->read = 0;
	note->silent = 0;
	note->loaded_on = VIRTAX_CRASH_VMX_NOWHERE;
	if (!virtax_crash_vmx_find(vmx, &vmcs, &on))
		return false;
	guard(preempt)();
	/* KVM keeps the machine's processor still: it can only be given back meanwhile, and then this comes again. */
	smp_call_function_single(on < 0 ? smp_processor_id() : on, virtax_crash_vmx_look_here, &look, 1);
	note->read = look.done;
	if (on >= 0)
		note->loaded_on = on;
	return look.done;
}

bool virtax_crash_vmx_keeps(struct virtax_crash_vmx *note, const void *vmx)
{
	memset(note, 0, sizeof(*note));
	memcpy(note->shared, shared, sizeof(shared));
	return virtax_crash_vmx_look(note, vmx);
}
