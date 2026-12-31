#include <linux/capability.h>
#include <linux/cpu.h>
#include <linux/delay.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/ftrace.h>
#include <linux/hashtable.h>
#include <linux/io.h>
#include <linux/kallsyms.h>
#include <linux/miscdevice.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/pgtable.h>
#include <linux/slab.h>
#include <linux/stop_machine.h>
#include <linux/timekeeping.h>
#include <linux/tracepoint.h>
#include <linux/uaccess.h>
#include <linux/utsname.h>
#include <linux/kvm.h>
#include <asm/debugreg.h>
#include <asm/fpu/xcr.h>
#include <asm/fpu/xstate.h>
#include <asm/pkru.h>
#include <asm/tsc.h>

#include "crash.h"
#include "keep.h"
#include "still.h"
#include "virtax.h"

#define VIRTAX_CRASH_MOST_TEXT (128U << 10)
#define VIRTAX_CRASH_MOST_CPUID 128U
/* The CPUID leaf that lists the parts of XSAVE. */
#define VIRTAX_CRASH_STATE_LEAF 0xd
/* KVM_APIC_PV_EOI_PENDING of asm/kvm_host.h: KVM has offered the guest to end an interrupt in its own memory. */
#define VIRTAX_CRASH_OFFERED BIT(1)

/*
 * Every place in a struct of KVM or of the kernel that is used here. What is
 * needed to understand the copies is not among them: only what it takes to
 * find and make them, and to keep the notes.
 */
#define VIRTAX_CRASH_PLACES(place) \
	place(VCPU_KVM, "kvm_vcpu.kvm") \
	place(VCPU_ID, "kvm_vcpu.vcpu_id") \
	place(VCPU_MUTEX, "kvm_vcpu.mutex") \
	place(VCPU_RUN, "kvm_vcpu.run") \
	place(VCPU_APIC, "kvm_vcpu.arch.apic") \
	place(VCPU_ATTENTION, "kvm_vcpu.arch.apic_attention") \
	place(VCPU_FPSTATE, "kvm_vcpu.arch.guest_fpu.fpstate") \
	place(VCPU_DEBUG, "kvm_vcpu.arch.switch_db_regs") \
	place(VCPU_LEFT, "kvm_vcpu.arch.last_guest_tsc") \
	place(VCPU_NMIS_QUEUED, "kvm_vcpu.arch.nmi_queued.counter") \
	place(VCPU_NMIS_PENDING, "kvm_vcpu.arch.nmi_pending") \
	place(VCPU_NMI_INJECTED, "kvm_vcpu.arch.nmi_injected") \
	place(VCPU_CPUID, "kvm_vcpu.arch.cpuid_entries") \
	place(VCPU_CPUID_COUNT, "kvm_vcpu.arch.cpuid_nent") \
	place(VCPU_PORT, "kvm_vcpu.arch.pio_data") \
	place(VCPU_HYPERV, "kvm_vcpu.arch.hyperv") \
	place(VCPU_ENCRYPTED, "kvm_vcpu.arch.guest_state_protected") \
	place(VCPU_OFFER, "kvm_vcpu.arch.pv_eoi.msr_val") \
	place(VCPU_OFFER_AT, "kvm_vcpu.arch.pv_eoi.data.hva") \
	place(VCPU_OFFER_MAP, "kvm_vcpu.arch.pv_eoi.data.generation") \
	place(SVM, "vcpu_svm") \
	place(SVM_VCPU, "vcpu_svm.vcpu") \
	place(SVM_VMCB, "vcpu_svm.vmcb") \
	place(SVM_STEPPING, "vcpu_svm.nmi_singlestep") \
	place(VMCB, "vmcb") \
	place(VMCB_EXIT, "vmcb.control.exit_code") \
	place(LAPIC, "kvm_lapic") \
	place(LAPIC_REGS, "kvm_lapic.regs") \
	place(FPSTATE_SIZE, "fpstate.size") \
	place(FPSTATE_REGS, "fpstate.regs") \
	place(FPSTATE_LOADED, "fpstate.regs.xsave.header.xcomp_bv") \
	place(CPUID, "kvm_cpuid_entry2") \
	place(HYPERV, "kvm_vcpu_hv") \
	place(KVM, "kvm") \
	place(KVM_MM, "kvm.mm") \
	place(KVM_MAPS, "kvm.memslots") \
	place(MAPS_GENERATION, "kvm_memslots.generation") \
	place(KVM_IOAPIC, "kvm.arch.vioapic") \
	place(KVM_PIC, "kvm.arch.vpic") \
	place(KVM_ENCRYPTED, "kvm_svm.sev_info.active") \
	place(KVM_INHIBITED, "kvm.arch.apicv_inhibit_reasons") \
	place(APICV_DISABLED, "APICV_INHIBIT_REASON_DISABLED") \
	place(DEBUG_WONT_EXIT, "KVM_DEBUGREG_WONT_EXIT") \
	place(TASK_RUNTIME, "task_struct.se.sum_exec_runtime") \
	place(IOAPIC, "kvm_ioapic") \
	place(PIC, "kvm_pic")

enum virtax_crash_place {
#define VIRTAX_CRASH_ID(id, name) AT_##id,
	VIRTAX_CRASH_PLACES(VIRTAX_CRASH_ID)
	VIRTAX_CRASH_PLACE_COUNT,
};

static const char *const virtax_crash_names[] = {
#define VIRTAX_CRASH_NAME(id, name) name,
	VIRTAX_CRASH_PLACES(VIRTAX_CRASH_NAME)
};

static struct {
	u32 at;
	/* A struct's or a member's bytes; for an enumerator its value is in `at` and this is 0. */
	u32 size;
} places[VIRTAX_CRASH_PLACE_COUNT];

/* A machine that is kept, and one of its processors. */
struct virtax_crash_kept_machine {
	void *kvm;
	u32 at;
	struct virtax_crash_machine *entry;
};

struct virtax_crash_kept {
	struct hlist_node node;
	struct list_head beside;
	void *vcpu;
	void *svm;
	struct file *file;
	/* The thread that entered the guest last. */
	struct task_struct *thread;
	struct virtax_crash_kept_machine *machine;
	u32 at;
	struct virtax_crash_processor *entry;
};

/* What one open file keeps. */
struct virtax_crash_file {
	struct virtax_crash_kept_machine machine;
	struct list_head processors;
};

/* Held for everything but the notes and the crash path, which hold nothing. */
static DEFINE_MUTEX(virtax_crash_lock);
static DEFINE_HASHTABLE(virtax_crash_processors, 9);
static struct virtax_crash_head *head;
static bool armed;
static char kvm_amd_built[40];
static struct module *kvm;

static u64 virtax_crash_get(const void *object, enum virtax_crash_place place)
{
	u64 value = 0;

	memcpy(&value, object + places[place].at, min(places[place].size, 8U));
	return value;
}

static void *virtax_crash_pointer(const void *object, enum virtax_crash_place place)
{
	return (void *)(unsigned long)virtax_crash_get(object, place);
}

/* KVM holds this for as long as a thread is in one of the processor's calls. */
static struct mutex *virtax_crash_busy(const void *vcpu)
{
	return (struct mutex *)(vcpu + places[AT_VCPU_MUTEX].at);
}

/* In the crash path nothing is taken for granted: 0 for what cannot be read. */
static u64 virtax_crash_try(const void *object, enum virtax_crash_place place)
{
	u64 value = 0;

	if (!object || copy_from_kernel_nofault(&value, object + places[place].at, min(places[place].size, 8U)))
		return 0;
	return value;
}

static struct virtax_crash_kept *virtax_crash_find(const void *vcpu)
{
	struct virtax_crash_kept *kept;

	hash_for_each_possible_rcu_notrace(virtax_crash_processors, kept, node, (unsigned long)vcpu)
		if (kept->vcpu == vcpu)
			return kept;
	return NULL;
}

/*
 * The notes. Each is made before KVM does what it is about, on the thread of
 * the guest's processor, so that a stop at any instruction after it finds it.
 *
 * KVM calls most of these places with preemption on. A thread that slept in
 * one of them could find its entry freed when it wakes up, as the monitor may
 * let go of the machine meanwhile, so each keeps the processor to its end.
 */

static void virtax_crash_enters(void *data, void *vcpu)
{
	guard(preempt_notrace)();
	struct virtax_crash_kept *kept = virtax_crash_find(vcpu);
	struct virtax_crash_processor *entry;
	u32 not_run = VIRTAX_CRASH_NOT_RUN;

	if (!kept)
		return;
	entry = kept->entry;
	WRITE_ONCE(kept->thread, current);
	/* KVM reads neither before the processor has written it: the exit code on its way out, the other as it saves. */
	memcpy(virtax_crash_pointer(kept->svm, AT_SVM_VMCB) + places[AT_VMCB_EXIT].at, &not_run, sizeof(not_run));
	*(u64 *)(virtax_crash_pointer(vcpu, AT_VCPU_FPSTATE) + places[AT_FPSTATE_LOADED].at) |= VIRTAX_CRASH_LOADED;
	barrier();
	WRITE_ONCE(entry->entries, entry->entries + 1);
	barrier();
	WRITE_ONCE(entry->inside, 1);
}

static void virtax_crash_leaves(void *data, void *vcpu)
{
	guard(preempt_notrace)();
	struct virtax_crash_kept *kept = virtax_crash_find(vcpu);
	struct virtax_crash_processor *entry;

	if (!kept)
		return;
	entry = kept->entry;
	if (cpu_feature_enabled(X86_FEATURE_OSPKE)) {
		entry->pkru = rdpkru();
		barrier();
		WRITE_ONCE(entry->pkru_in, entry->entries);
	}
	if (unlikely(virtax_crash_get(vcpu, AT_VCPU_DEBUG) & places[AT_DEBUG_WONT_EXIT].at)) {
		get_debugreg(entry->debug[0], 0);
		get_debugreg(entry->debug[1], 1);
		get_debugreg(entry->debug[2], 2);
		get_debugreg(entry->debug[3], 3);
		barrier();
		WRITE_ONCE(entry->debug_in, entry->entries);
	}
	entry->stepping = virtax_crash_get(kept->svm, AT_SVM_STEPPING);
	entry->left = virtax_crash_get(vcpu, AT_VCPU_LEFT);
	barrier();
	WRITE_ONCE(entry->inside, 0);
}

/*
 * kvm_check_and_inject_events(vcpu, ...): an NMI goes from pending to under
 * way in two steps, and between them it is in neither count.
 */
static void notrace virtax_crash_hands(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				       struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	const void *vcpu = (void *)ftrace_regs_get_argument(regs, 0);
	struct virtax_crash_kept *kept = virtax_crash_find(vcpu);

	if (!kept)
		return;
	WRITE_ONCE(kept->entry->nmis_in, 0);
	barrier();
	kept->entry->nmis = virtax_crash_get(vcpu, AT_VCPU_NMIS_QUEUED) + virtax_crash_get(vcpu, AT_VCPU_NMIS_PENDING) +
			    virtax_crash_get(vcpu, AT_VCPU_NMI_INJECTED);
	barrier();
	WRITE_ONCE(kept->entry->nmis_in, kept->entry->entries);
}

/*
 * svm_cancel_injection(vcpu): what was handed to the control block goes back
 * to KVM's own fields, which are emptied for it first.
 */
static void notrace virtax_crash_takes_back(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
					    struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	struct virtax_crash_kept *kept = virtax_crash_find((void *)ftrace_regs_get_argument(regs, 0));

	if (!kept)
		return;
	/* What is counted from here on is counted anew before it is handed over again. */
	WRITE_ONCE(kept->entry->nmis_in, 0);
	WRITE_ONCE(kept->entry->back_in, kept->entry->entries);
}

/*
 * kvm_apic_ack_interrupt(vcpu, vector): from waiting (IRR) to in service
 * (ISR), and only after its return is the interrupt queued for the guest. In
 * between it is nowhere, and without this note it would be lost for good.
 */
static void notrace virtax_crash_takes(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				       struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	struct virtax_crash_kept *kept = virtax_crash_find((void *)ftrace_regs_get_argument(regs, 0));

	if (!kept)
		return;
	/* What was ended before is noted by now, and the same vector may come into service again. */
	WRITE_ONCE(kept->entry->ended_in, 0);
	barrier();
	kept->entry->taken = ftrace_regs_get_argument(regs, 1);
	barrier();
	WRITE_ONCE(kept->entry->taken_in, kept->entry->entries);
}

static u32 virtax_crash_in_service(const void *vcpu)
{
	const void *registers = virtax_crash_pointer(virtax_crash_pointer(vcpu, AT_VCPU_APIC), AT_LAPIC_REGS);
	int at;

	for (at = 7; at >= 0; at--) {
		u32 word = READ_ONCE(*(u32 *)(registers + APIC_ISR + 0x10 * at));

		if (word)
			return at * 32 + __fls(word);
	}
	return VIRTAX_CRASH_NOBODY;
}

/* Whether the machine's memory still lies where it did when KVM looked for the byte of its offer. */
static bool virtax_crash_offer_is_there(const void *vcpu)
{
	const void *machine = (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_KVM);
	const void *maps = (void *)(unsigned long)virtax_crash_try(machine, AT_KVM_MAPS);

	return maps && virtax_crash_try(maps, AT_MAPS_GENERATION) == virtax_crash_try(vcpu, AT_VCPU_OFFER_MAP);
}

/*
 * kvm_lapic_sync_from_vapic(vcpu): KVM looks whether the guest has taken its
 * offer, takes it back, and then ends the interrupt. The same look first, as
 * KVM forgets the answer before it has acted on it.
 */
static void notrace virtax_crash_ends(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				      struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	void *vcpu = (void *)ftrace_regs_get_argument(regs, 0);
	struct virtax_crash_kept *kept = virtax_crash_find(vcpu);
	u32 ended;
	u8 offer;

	if (!kept || !(virtax_crash_get(vcpu, AT_VCPU_ATTENTION) & VIRTAX_CRASH_OFFERED))
		return;
	/* KVM looks for the byte again if the memory was moved, and a page of it may be on a disk. */
	if (!virtax_crash_offer_is_there(vcpu) ||
	    copy_from_user_nofault(&offer, (void __user *)(unsigned long)virtax_crash_get(vcpu, AT_VCPU_OFFER_AT), 1))
		ended = VIRTAX_CRASH_NOT_KNOWN;
	else
		ended = offer & 1 ? VIRTAX_CRASH_NOBODY : virtax_crash_in_service(vcpu);
	WRITE_ONCE(kept->entry->ended_in, 0);
	barrier();
	kept->entry->ended = ended;
	barrier();
	WRITE_ONCE(kept->entry->ended_in, kept->entry->entries);
}

/*
 * kvm_arch_vcpu_ioctl_run(vcpu): the monitor may have changed anything since
 * the notes were made. They are of the entry before, and there is none yet.
 */
static void notrace virtax_crash_runs(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				      struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	struct virtax_crash_kept *kept = virtax_crash_find((void *)ftrace_regs_get_argument(regs, 0));

	if (kept)
		WRITE_ONCE(kept->entry->entries, kept->entry->entries + 1);
}

/* kvm_vcpu_reset(vcpu, init): nothing that was on its way is any more. */
static void notrace virtax_crash_resets(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
					struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	struct virtax_crash_kept *kept = virtax_crash_find((void *)ftrace_regs_get_argument(regs, 0));

	if (!kept)
		return;
	WRITE_ONCE(kept->entry->taken_in, 0);
	WRITE_ONCE(kept->entry->ended_in, 0);
	WRITE_ONCE(kept->entry->nmis_in, 0);
	WRITE_ONCE(kept->entry->back_in, 0);
	/* Nor does a trap that ended this stretch go to the guest. */
	WRITE_ONCE(kept->entry->stepping, 1);
}

/* kvm_pic_read_irq(kvm): no Linux of today is given an interrupt this way, so it is only noted that one was. */
static void notrace virtax_crash_takes_old(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
					   struct ftrace_regs *regs)
{
	guard(preempt_notrace)();
	void *machine = (void *)ftrace_regs_get_argument(regs, 0);
	struct virtax_crash_kept *kept;
	int bucket;

	hash_for_each_rcu(virtax_crash_processors, bucket, kept, node)
		if (kept->machine->kvm == machine && kept->thread == current)
			WRITE_ONCE(kept->entry->old_in, kept->entry->entries);
}

/* The crash path. Nothing here waits, and nothing here calls what could be traced and come back. */

/* The number of the watch over the stop of the processors, which may have begun after the places were taken in. */
static u64 virtax_crash_watch(void)
{
	const struct virtax_still_head *still = (void *)head - VIRTAX_STILL_ROOM;

	return still->magic == VIRTAX_STILL_MAGIC ? still->number : 0;
}

static struct virtax_crash_host *virtax_crash_host_of(unsigned int cpu)
{
	return (void *)head + head->hosts + (u64)cpu * head->host_size;
}

/* The guest's own choice of parts may still be in force. It is changed for one instruction, and put back. */
static __always_inline void virtax_crash_registers(struct virtax_crash_host *host)
{
	u32 low = head->parts, high = head->parts >> 32;
	u64 parts = xgetbv(XCR_XFEATURE_ENABLED_MASK), supervisor_parts;

	xsetbv(XCR_XFEATURE_ENABLED_MASK, head->parts & ~head->supervisor_parts);
	host->parts = head->parts;
	memset(host->xsave + XSAVE_HDR_OFFSET, 0, XSAVE_HDR_SIZE);
	if (cpu_feature_enabled(X86_FEATURE_XSAVES)) {
		rdmsrq(MSR_IA32_XSS, supervisor_parts);
		wrmsrq(MSR_IA32_XSS, head->supervisor_parts);
		asm volatile("xsaves64 %0" : "+m" (host->xsave) : "a" (low), "d" (high) : "memory");
		wrmsrq(MSR_IA32_XSS, supervisor_parts);
	} else {
		asm volatile("xsavec64 %0" : "+m" (host->xsave) : "a" (low), "d" (high) : "memory");
	}
	xsetbv(XCR_XFEATURE_ENABLED_MASK, parts);
}

/*
 * On each of the server's processors as it stops: what is in its registers and
 * nowhere else. Every state part that the server has is written out, whatever
 * the kernel says about where the newer copy is; which one counts is decided
 * later, with both at hand.
 */
void notrace virtax_crash_save(unsigned int cpu, struct pt_regs *regs)
{
	struct virtax_crash_host *host;
	struct virtax_crash_kept *kept;
	int bucket;

	if (!READ_ONCE(armed) || cpu >= head->hosts_count)
		return;
	/* Without a machine nothing is hooked that would finish the record, and there is nothing to write. */
	if (!regs && !hash_empty(virtax_crash_processors)) {
		head->number = virtax_crash_watch();
		head->crashed = cpu;
		WRITE_ONCE(head->state, VIRTAX_CRASH_BEGUN);
	}
	host = virtax_crash_host_of(cpu);
	host->counter = rdtsc_ordered();
	host->processor = VIRTAX_CRASH_NOBODY;
	host->guilty = 0;
	host->flags = 0;
	if (cpu_feature_enabled(X86_FEATURE_OSPKE)) {
		host->pkru = rdpkru();
		host->flags |= VIRTAX_CRASH_HAS_PKRU;
	}
	get_debugreg(host->debug[0], 0);
	get_debugreg(host->debug[1], 1);
	get_debugreg(host->debug[2], 2);
	get_debugreg(host->debug[3], 3);
	hash_for_each_rcu(virtax_crash_processors, bucket, kept, node) {
		if (READ_ONCE(kept->thread) == current)
			host->processor = kept->at;
		/* A machine's processors, its monitor's other threads and vhost's all have the monitor's memory. */
		if (!regs && in_task() && current->mm &&
		    virtax_crash_try(kept->machine->kvm, AT_KVM_MM) == (unsigned long)current->mm)
			host->guilty = kept->machine->at + 1;
	}
	if (host->processor != VIRTAX_CRASH_NOBODY)
		virtax_crash_registers(host);
	if (regs)
		host->address = regs->ip;
	smp_wmb();
	WRITE_ONCE(host->written, 1);
}

static bool virtax_crash_copy(void *entry, u32 at, u32 room, u32 *size, const void *from, u64 bytes)
{
	*size = 0;
	if (!from || bytes > room || copy_from_kernel_nofault(entry + at, from, bytes))
		return false;
	*size = bytes;
	return true;
}

/* What the page tables of another program than the present one have at an address: the kernel's own view of it. */
static u8 *virtax_crash_byte(struct mm_struct *mm, unsigned long address)
{
	unsigned long pfn;
	pgd_t *pgd;
	p4d_t *p4d;
	pud_t *pud;
	pmd_t *pmd;
	pte_t *pte;

	if (!mm || !address || address >= TASK_SIZE_MAX)
		return NULL;
	pgd = pgd_offset(mm, address);
	if (pgd_none(*pgd) || pgd_bad(*pgd))
		return NULL;
	p4d = p4d_offset(pgd, address);
	if (p4d_none(*p4d) || p4d_bad(*p4d))
		return NULL;
	pud = pud_offset(p4d, address);
	if (!pud_present(*pud))
		return NULL;
	if (pud_leaf(*pud)) {
		pfn = pud_pfn(*pud) + ((address & ~PUD_MASK) >> PAGE_SHIFT);
		goto found;
	}
	pmd = pmd_offset(pud, address);
	if (!pmd_present(*pmd))
		return NULL;
	if (pmd_leaf(*pmd)) {
		pfn = pmd_pfn(*pmd) + ((address & ~PMD_MASK) >> PAGE_SHIFT);
		goto found;
	}
	pte = pte_offset_kernel(pmd, address);
	if (!pte_present(*pte))
		return NULL;
	pfn = pte_pfn(*pte);
found:
	return phys_to_virt(PFN_PHYS(pfn)) + offset_in_page(address);
}

/*
 * The second kernel's KVM knows of no offer, so none may stand in the guest's
 * memory when it runs again: the guest would take it, and the interrupt would
 * stay in service for ever.
 */
static u32 virtax_crash_offer(const void *vcpu, const void *machine, bool take_back)
{
	struct mm_struct *mm;
	u8 *byte, offer;

	if (!(virtax_crash_try(vcpu, AT_VCPU_OFFER) & 1))
		return VIRTAX_CRASH_NO_OFFER;
	/* What lies at the old place may be the guest's own by now. KVM sets the byte only where it is. */
	if (!virtax_crash_offer_is_there(vcpu))
		return virtax_crash_try(vcpu, AT_VCPU_ATTENTION) & VIRTAX_CRASH_OFFERED ? VIRTAX_CRASH_OFFER_LOST :
											  VIRTAX_CRASH_NO_OFFER;
	mm = (void *)(unsigned long)virtax_crash_try(machine, AT_KVM_MM);
	byte = virtax_crash_byte(mm, virtax_crash_try(vcpu, AT_VCPU_OFFER_AT));
	if (!byte || copy_from_kernel_nofault(&offer, byte, 1))
		return VIRTAX_CRASH_OFFER_LOST;
	if (take_back)
		WRITE_ONCE(*byte, offer & ~1);
	return offer & 1 ? VIRTAX_CRASH_OFFER_STANDS : VIRTAX_CRASH_OFFER_TAKEN;
}

static void virtax_crash_copy_processor(const struct virtax_crash_head *into, struct virtax_crash_processor *entry,
					const struct virtax_crash_kept *kept, bool crash)
{
	const void *vcpu = kept->vcpu;
	const void *lapic = (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_APIC);
	const void *fpstate = (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_FPSTATE);
	const void *hyperv = (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_HYPERV);
	const struct {
		const void *from;
		u64 bytes;
	} pieces[VIRTAX_CRASH_PROCESSOR_PIECES] = {
		[VIRTAX_CRASH_SVM] = { kept->svm, places[AT_SVM].size },
		[VIRTAX_CRASH_VMCB] = { (void *)(unsigned long)virtax_crash_try(kept->svm, AT_SVM_VMCB),
					places[AT_VMCB].size },
		[VIRTAX_CRASH_LAPIC] = { lapic, places[AT_LAPIC].size },
		[VIRTAX_CRASH_APIC] = { (void *)(unsigned long)virtax_crash_try(lapic, AT_LAPIC_REGS),
					sizeof(struct kvm_lapic_state) },
		[VIRTAX_CRASH_FPSTATE] = { fpstate, places[AT_FPSTATE_REGS].at +
						    virtax_crash_try(fpstate, AT_FPSTATE_SIZE) },
		[VIRTAX_CRASH_CPUID] = { (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_CPUID),
					 virtax_crash_try(vcpu, AT_VCPU_CPUID_COUNT) * places[AT_CPUID].size },
		[VIRTAX_CRASH_RUN] = { (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_RUN),
				       sizeof(struct kvm_run) },
		[VIRTAX_CRASH_PORT] = { (void *)(unsigned long)virtax_crash_try(vcpu, AT_VCPU_PORT), PAGE_SIZE },
		[VIRTAX_CRASH_HYPERV] = { hyperv, places[AT_HYPERV].size },
	};
	bool whole = true;
	int piece;

	for (piece = 0; piece < VIRTAX_CRASH_PROCESSOR_PIECES; piece++) {
		u32 at = into->processor_at[piece];

		if (piece == VIRTAX_CRASH_HYPERV && !hyperv)
			entry->size[piece] = 0;
		else
			whole &= virtax_crash_copy(entry, at, into->processor_at[piece + 1] - at, &entry->size[piece],
						   pieces[piece].from, pieces[piece].bytes);
	}
	entry->runtime = virtax_crash_try(kept->thread, AT_TASK_RUNTIME);
	entry->offer = virtax_crash_offer(vcpu, kept->machine->kvm, crash);
	entry->whole = whole;
}

static void virtax_crash_copy_machine(const struct virtax_crash_head *into, struct virtax_crash_machine *entry,
				      const void *machine)
{
	const struct {
		const void *from;
		u32 bytes;
	} pieces[VIRTAX_CRASH_MACHINE_PIECES] = {
		[VIRTAX_CRASH_KVM] = { machine, places[AT_KVM].size },
		[VIRTAX_CRASH_IOAPIC] = { (void *)(unsigned long)virtax_crash_try(machine, AT_KVM_IOAPIC),
					  places[AT_IOAPIC].size },
		[VIRTAX_CRASH_PIC] = { (void *)(unsigned long)virtax_crash_try(machine, AT_KVM_PIC),
				       places[AT_PIC].size },
	};
	bool whole = true;
	int piece;

	for (piece = 0; piece < VIRTAX_CRASH_MACHINE_PIECES; piece++) {
		u32 at = into->machine_at[piece];

		whole &= virtax_crash_copy(entry, at, into->machine_at[piece + 1] - at, &entry->size[piece],
					   pieces[piece].from, pieces[piece].bytes);
	}
	entry->whole = whole;
}

static void virtax_crash_times(struct virtax_crash_head *into)
{
	into->counter = rdtsc_ordered();
	into->realtime = ktime_get_real_fast_ns();
	into->monotonic = ktime_get_mono_fast_ns();
	into->base = ktime_get_raw_fast_ns() + (ktime_get_boot_fast_ns() - into->monotonic);
}

/*
 * cpu_emergency_disable_virtualization(), which the processor that crashed
 * calls once all others have stopped, or have not answered for a second. The
 * memory stands still now, so one processor copies everything.
 */
static void notrace virtax_crash_all(unsigned long ip, unsigned long parent, struct ftrace_ops *ops,
				     struct ftrace_regs *regs)
{
	struct virtax_crash_kept *kept;
	unsigned int cpu = raw_smp_processor_id();
	int bucket;

	if (READ_ONCE(head->state) != VIRTAX_CRASH_BEGUN || head->crashed != cpu)
		return;
	virtax_crash_times(head);
	hash_for_each_rcu(virtax_crash_processors, bucket, kept, node) {
		kept->entry->host = VIRTAX_CRASH_NOBODY;
		virtax_crash_copy_processor(head, kept->entry, kept, true);
		if (!kept->machine->entry->whole)
			virtax_crash_copy_machine(head, kept->machine->entry, kept->machine->kvm);
	}
	for (cpu = 0; cpu < head->hosts_count; cpu++) {
		struct virtax_crash_host *host = virtax_crash_host_of(cpu);

		if (!READ_ONCE(host->written))
			continue;
		smp_rmb();
		if (host->processor < head->processors_count) {
			struct virtax_crash_processor *entry = (void *)head + head->processors +
							       (u64)host->processor * head->processor_size;

			entry->host = cpu;
		}
		if (host->address) {
			/* The kernel uses all of KSYM_SYMBOL_LEN, whatever the name's length. */
			static char where[KSYM_SYMBOL_LEN];

			sprint_symbol(where, host->address);
			strscpy(host->where, where, sizeof(host->where));
		}
	}
	smp_wmb();
	WRITE_ONCE(head->state, VIRTAX_CRASH_WHOLE);
}

static struct ftrace_ops copying = { .func = virtax_crash_all, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops taking = { .func = virtax_crash_takes, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops ending = { .func = virtax_crash_ends, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops handing = { .func = virtax_crash_hands, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops taking_back = { .func = virtax_crash_takes_back, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops resetting = { .func = virtax_crash_resets, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops running = { .func = virtax_crash_runs, .flags = FTRACE_OPS_FL_PERMANENT };
static struct ftrace_ops taking_old = { .func = virtax_crash_takes_old, .flags = FTRACE_OPS_FL_PERMANENT };

static struct {
	struct ftrace_ops *ops;
	char function[40];
} hooks[] = {
	{ &copying, "cpu_emergency_disable_virtualization" },
	{ &taking, "kvm:kvm_apic_ack_interrupt" },
	{ &ending, "kvm:kvm_lapic_sync_from_vapic" },
	{ &resetting, "kvm:kvm_vcpu_reset" },
	{ &handing, "kvm:kvm_check_and_inject_events" },
	{ &taking_back, "kvm_amd:svm_cancel_injection" },
	{ &running, "kvm:kvm_arch_vcpu_ioctl_run" },
	{ &taking_old, "kvm:kvm_pic_read_irq" },
};

static struct {
	const char *name;
	void *probe;
	struct tracepoint *point;
} points[] = {
	{ "kvm_entry", virtax_crash_enters },
	{ "kvm_exit", virtax_crash_leaves },
};

static void virtax_crash_unhook(unsigned int hooked, unsigned int pointed)
{
	while (pointed--)
		tracepoint_probe_unregister(points[pointed].point, points[pointed].probe, NULL);
	tracepoint_synchronize_unregister();
	while (hooked--) {
		unregister_ftrace_function(hooks[hooked].ops);
		ftrace_free_filter(hooks[hooked].ops);
	}
}

/* NULL, or what this kernel does not let itself be watched at. */
static const char *virtax_crash_hook(void)
{
	const char *names[ARRAY_SIZE(hooks)];
	unsigned long at[ARRAY_SIZE(hooks)];
	unsigned int hooked, pointed;

	for (hooked = 0; hooked < ARRAY_SIZE(hooks); hooked++)
		names[hooked] = hooks[hooked].function;
	if (virtax_find_functions(names, at, ARRAY_SIZE(hooks)))
		return "one of the functions";
	for (hooked = 0; hooked < ARRAY_SIZE(hooks); hooked++)
		if (ftrace_set_filter_ip(hooks[hooked].ops, at[hooked], 0, 1) ||
		    register_ftrace_function(hooks[hooked].ops)) {
			virtax_crash_unhook(hooked, 0);
			return hooks[hooked].function;
		}
	for (pointed = 0; pointed < ARRAY_SIZE(points); pointed++)
		if (!points[pointed].point ||
		    tracepoint_probe_register(points[pointed].point, points[pointed].probe, NULL)) {
			virtax_crash_unhook(hooked, pointed);
			return points[pointed].name;
		}
	return NULL;
}

/* Fills the record's head for tables of these lengths. Its bytes in all, or 0 when a piece would not fit. */
static u64 virtax_crash_lay_out(struct virtax_crash_head *into, u32 names_size, u32 hosts, u32 machines,
				u32 processors)
{
	const u32 machine_pieces[] = {
		[VIRTAX_CRASH_KVM] = places[AT_KVM].size,
		[VIRTAX_CRASH_IOAPIC] = places[AT_IOAPIC].size,
		[VIRTAX_CRASH_PIC] = places[AT_PIC].size,
	};
	const u32 processor_pieces[] = {
		[VIRTAX_CRASH_SVM] = places[AT_SVM].size,
		[VIRTAX_CRASH_VMCB] = places[AT_VMCB].size,
		[VIRTAX_CRASH_LAPIC] = places[AT_LAPIC].size,
		[VIRTAX_CRASH_APIC] = sizeof(struct kvm_lapic_state),
		[VIRTAX_CRASH_FPSTATE] = places[AT_FPSTATE_REGS].at + VIRTAX_CRASH_XSAVE,
		[VIRTAX_CRASH_CPUID] = VIRTAX_CRASH_MOST_CPUID * places[AT_CPUID].size,
		[VIRTAX_CRASH_RUN] = sizeof(struct kvm_run),
		[VIRTAX_CRASH_PORT] = PAGE_SIZE,
		[VIRTAX_CRASH_HYPERV] = places[AT_HYPERV].size,
	};
	u32 at, piece;

	BUILD_BUG_ON(ARRAY_SIZE(machine_pieces) + 1 > ARRAY_SIZE(into->machine_at));
	BUILD_BUG_ON(ARRAY_SIZE(processor_pieces) + 1 > ARRAY_SIZE(into->processor_at));
	BUILD_BUG_ON(sizeof(*into) > PAGE_SIZE);
	BUILD_BUG_ON(sizeof(struct virtax_crash_host) != VIRTAX_CRASH_HOST);

	at = ALIGN(sizeof(struct virtax_crash_machine), 64);
	for (piece = 0; piece < ARRAY_SIZE(machine_pieces); piece++) {
		into->machine_at[piece] = at;
		at = ALIGN(at + machine_pieces[piece], 64);
	}
	into->machine_at[piece] = at;
	into->machine_size = PAGE_ALIGN(at);
	at = ALIGN(sizeof(struct virtax_crash_processor), 64);
	for (piece = 0; piece < ARRAY_SIZE(processor_pieces); piece++) {
		into->processor_at[piece] = at;
		at = ALIGN(at + processor_pieces[piece], 64);
	}
	into->processor_at[piece] = at;
	into->processor_size = PAGE_ALIGN(at);

	into->names = PAGE_SIZE;
	into->names_size = names_size;
	into->hosts = PAGE_ALIGN(into->names + names_size);
	into->host_size = VIRTAX_CRASH_HOST;
	into->hosts_count = hosts;
	into->machines = into->hosts + (u64)hosts * into->host_size;
	into->machines_count = machines;
	into->processors = into->machines + (u64)machines * into->machine_size;
	into->processors_count = processors;
	return into->processors + (u64)processors * into->processor_size;
}

/* Files, one for each machine. */

static struct virtax_crash_machine *virtax_crash_machine_of(u32 at)
{
	return (void *)head + head->machines + (u64)at * head->machine_size;
}

static struct virtax_crash_processor *virtax_crash_processor_of(u32 at)
{
	return (void *)head + head->processors + (u64)at * head->processor_size;
}

/* The state parts of this server and where XSAVES puts them. False when they are more than a record has room for. */
static bool virtax_crash_parts(struct virtax_crash_head *into)
{
	u32 at = XSAVE_HDR_OFFSET + XSAVE_HDR_SIZE, part, low, high, unused;

	into->supervisor_parts = 0;
	if (boot_cpu_has(X86_FEATURE_XSAVES)) {
		cpuid_count(VIRTAX_CRASH_STATE_LEAF, 1, &unused, &unused, &low, &high);
		/* The supervisor's parts that KVM gives to guests. */
		into->supervisor_parts = low & (XFEATURE_MASK_CET_USER | XFEATURE_MASK_CET_KERNEL);
	}
	into->parts = xgetbv(XCR_XFEATURE_ENABLED_MASK) | into->supervisor_parts;
	for (part = 2; part < ARRAY_SIZE(into->part_size); part++) {
		if (!(into->parts & BIT_ULL(part)))
			continue;
		cpuid_count(VIRTAX_CRASH_STATE_LEAF, part, &into->part_size[part], &into->part_at[part], &into->part_flags[part],
			    &unused);
		/* Bit 1: the part starts on a border of 64 bytes where the area is packed. */
		if (into->part_flags[part] & BIT(1))
			at = ALIGN(at, 64);
		at += into->part_size[part];
	}
	return !(into->parts >> ARRAY_SIZE(into->part_size)) && at <= VIRTAX_CRASH_XSAVE;
}

static void virtax_crash_describe(struct virtax_crash_head *into)
{
	into->version = VIRTAX_CRASH_VERSION;
	into->crashed = VIRTAX_CRASH_NOBODY;
	into->khz = tsc_khz;
	into->flags = boot_cpu_has(X86_FEATURE_V_SPEC_CTRL) ? VIRTAX_CRASH_SPEC_CTRL : 0;
}

/* The value of the text's line that starts with `name` and a space, up to the line's end, or NULL. */
static const char *virtax_crash_line(const char *text, const char *name, size_t *length)
{
	size_t size = strlen(name);

	while (*text) {
		const char *end = strchrnul(text, '\n');

		if (!strncmp(text, name, size) && text[size] == ' ') {
			*length = end - text - size - 1;
			return text + size + 1;
		}
		text = *end ? end + 1 : end;
	}
	return NULL;
}

static bool virtax_crash_says(const char *text, const char *name, const char *value)
{
	size_t length;
	const char *line = virtax_crash_line(text, name, &length);

	return line && length == strlen(value) && !memcmp(line, value, length);
}

/* Takes the places out of the text. NULL, or the name that is missing or makes no sense. */
static const char *virtax_crash_learn(const char *text)
{
	u32 place;

	for (place = 0; place < VIRTAX_CRASH_PLACE_COUNT; place++) {
		size_t length;
		const char *line = virtax_crash_line(text, virtax_crash_names[place], &length);
		u32 at, size;

		if (!line || sscanf(line, "%u %u", &at, &size) != 2 || at > SZ_64K || size > SZ_64K)
			return virtax_crash_names[place];
		places[place].at = at;
		places[place].size = size;
	}
	return NULL;
}

/* Why the text is not taken, or NULL and `head` stands. */
static const char *virtax_crash_take_text(const char *text, u32 length, char *refused, size_t size)
{
	struct virtax_crash_head *into;
	const char *missing;
	u32 machines = 0;
	u64 room, bytes;
	void *start = virtax_keep_room(&room);

	if (!start || room <= VIRTAX_STILL_ROOM)
		return "no memory is kept for the crash path";
	if (!virtax_crash_says(text, "release", init_utsname()->release))
		return "the places are of another kernel";
	if (!kvm)
		return "KVM is not loaded";
	if (!kvm->srcversion || !virtax_crash_says(text, "source.kvm", kvm->srcversion))
		return "the places are of another build of kvm";
	if (!boot_cpu_has(X86_FEATURE_XSAVEC))
		return "the processor has no XSAVEC";
	missing = virtax_crash_learn(text);
	if (missing) {
		scnprintf(refused, size, "no place for %s", missing);
		return refused;
	}
	into = start + VIRTAX_STILL_ROOM;
	room -= VIRTAX_STILL_ROOM;
	memset(into, 0, PAGE_SIZE);
	if (!virtax_crash_parts(into))
		return "the processor's registers are more than there is room for";
	virtax_crash_describe(into);
	/* As many machines as processors: a server full of small machines must not run out of the one before the other. */
	bytes = virtax_crash_lay_out(into, length, nr_cpu_ids, 0, 0);
	if (bytes < room)
		machines = min_t(u64, (room - bytes) / (into->machine_size + into->processor_size), 4096);
	if (!machines)
		return "too little memory is kept for the crash path";
	bytes = virtax_crash_lay_out(into, length, nr_cpu_ids, machines, machines);
	memset((void *)into + PAGE_SIZE, 0, bytes - PAGE_SIZE);
	memcpy((void *)into + into->names, text, length);
	into->state = VIRTAX_CRASH_READY;
	head = into;
	smp_wmb();
	into->magic = VIRTAX_CRASH_MAGIC;
	return NULL;
}

static long virtax_crash_arm(struct virtax_crash_arm __user *user)
{
	struct virtax_crash_arm arm;
	const char *refused;
	size_t length = 0;
	const char *line;
	char *text;

	if (copy_from_user(&arm, user, sizeof(arm)))
		return -EFAULT;
	if (!arm.size || arm.size > VIRTAX_CRASH_MOST_TEXT)
		return -EINVAL;
	text = memdup_user_nul(u64_to_user_ptr(arm.text), arm.size);
	if (IS_ERR(text))
		return PTR_ERR(text);
	if (strlen(text) != arm.size) {
		kfree(text);
		return -EINVAL;
	}
	memset(arm.refused, 0, sizeof(arm.refused));
	if (!hash_empty(virtax_crash_processors)) {
		refused = "machines are kept with the places it has";
	} else {
		WRITE_ONCE(armed, false);
		/* Not under the hands of a crash that has begun: then this never comes back. */
		synchronize_rcu();
		if (head)
			head->magic = 0;
		head = NULL;
		refused = virtax_crash_take_text(text, arm.size, arm.refused, sizeof(arm.refused));
		line = virtax_crash_line(text, "source.kvm_amd", &length);
		if (!refused && (!line || length >= sizeof(kvm_amd_built)))
			refused = "it does not say which build of kvm_amd the places are of";
		if (!refused) {
			memcpy(kvm_amd_built, line, length);
			kvm_amd_built[length] = '\0';
			smp_store_release(&armed, true);
		}
	}
	kfree(text);
	if (refused && refused != arm.refused)
		strscpy(arm.refused, refused, sizeof(arm.refused));
	return copy_to_user(user, &arm, sizeof(arm)) ? -EFAULT : 0;
}

/* Whether KVM may let the processor deliver interrupts itself, behind the back of what is noted here. */
static bool virtax_crash_apicv(const void *machine)
{
	return !(virtax_crash_get(machine, AT_KVM_INHIBITED) & BIT_ULL(places[AT_APICV_DISABLED].at));
}

static u32 virtax_crash_refuses(const struct virtax_crash_file *own, struct file *file)
{
	const struct module *owner = file->f_op->owner;
	const void *vcpu, *machine, *fpstate;
	struct virtax_crash_kept *kept;
	int bucket;

	if (strncmp(file->f_path.dentry->d_name.name, "kvm-vcpu:", 9) || !owner)
		return VIRTAX_CRASH_NOT_A_PROCESSOR;
	if (strcmp(owner->name, "kvm_amd"))
		return VIRTAX_CRASH_OTHER_KIND;
	if (!owner->srcversion || strcmp(owner->srcversion, kvm_amd_built))
		return VIRTAX_CRASH_OTHER_KVM;
	vcpu = file->private_data;
	machine = virtax_crash_pointer(vcpu, AT_VCPU_KVM);
	if (own->machine.kvm && own->machine.kvm != machine)
		return VIRTAX_CRASH_OTHER_MACHINE;
	hash_for_each(virtax_crash_processors, bucket, kept, node)
		if (kept->vcpu == vcpu || (kept->machine->kvm == machine && kept->machine != &own->machine))
			return VIRTAX_CRASH_TWICE;
	if (virtax_crash_get(vcpu, AT_VCPU_ENCRYPTED) || virtax_crash_get(machine, AT_KVM_ENCRYPTED))
		return VIRTAX_CRASH_ENCRYPTED;
	if (!virtax_crash_get(vcpu, AT_VCPU_APIC) || !virtax_crash_get(machine, AT_KVM_IOAPIC) ||
	    !virtax_crash_get(machine, AT_KVM_PIC))
		return VIRTAX_CRASH_NO_CHIPS;
	if (virtax_crash_apicv(machine))
		return VIRTAX_CRASH_APICV;
	fpstate = virtax_crash_pointer(vcpu, AT_VCPU_FPSTATE);
	if (virtax_crash_get(fpstate, AT_FPSTATE_SIZE) > VIRTAX_CRASH_XSAVE)
		return VIRTAX_CRASH_PARTS;
	if (virtax_crash_get(vcpu, AT_VCPU_CPUID_COUNT) > VIRTAX_CRASH_MOST_CPUID)
		return VIRTAX_CRASH_CPUID_LONG;
	return VIRTAX_CRASH_KEPT;
}

static u32 virtax_crash_keep_idle(struct virtax_crash_file *own, u64 machine, struct file *file)
{
	struct virtax_crash_kept *kept;
	u32 at;

	if (!own->machine.kvm) {
		for (at = 0; at < head->machines_count && virtax_crash_machine_of(at)->used; at++)
			;
		if (at == head->machines_count)
			return VIRTAX_CRASH_NO_ROOM;
		own->machine.at = at;
		own->machine.entry = virtax_crash_machine_of(at);
	}
	for (at = 0; at < head->processors_count && virtax_crash_processor_of(at)->used; at++)
		;
	kept = at < head->processors_count ? kzalloc(sizeof(*kept), GFP_KERNEL) : NULL;
	if (!kept)
		return VIRTAX_CRASH_NO_ROOM;
	if (hash_empty(virtax_crash_processors) && virtax_crash_hook()) {
		kfree(kept);
		return VIRTAX_CRASH_NOT_WATCHED;
	}
	if (!own->machine.kvm) {
		memset(own->machine.entry, 0, sizeof(*own->machine.entry));
		own->machine.entry->machine = machine;
		own->machine.kvm = virtax_crash_pointer(file->private_data, AT_VCPU_KVM);
		WRITE_ONCE(own->machine.entry->used, 1);
	}
	kept->vcpu = file->private_data;
	kept->svm = kept->vcpu - places[AT_SVM_VCPU].at;
	kept->file = get_file(file);
	kept->machine = &own->machine;
	kept->at = at;
	kept->entry = virtax_crash_processor_of(at);
	memset(kept->entry, 0, sizeof(*kept->entry));
	kept->entry->machine = own->machine.at;
	kept->entry->id = virtax_crash_get(kept->vcpu, AT_VCPU_ID);
	kept->entry->host = VIRTAX_CRASH_NOBODY;
	/* 0 is no note. */
	kept->entry->entries = 1;
	/* It has not left the guest yet, and KVM's own number for that is 0 then. */
	kept->entry->left = ~0ULL;
	WRITE_ONCE(kept->entry->used, 1);
	list_add_tail(&kept->beside, &own->processors);
	hash_add_rcu(virtax_crash_processors, &kept->node, (unsigned long)kept->vcpu);
	return VIRTAX_CRASH_KEPT;
}

static u32 virtax_crash_keep_one(struct virtax_crash_file *own, u64 machine, struct file *file)
{
	u32 why = virtax_crash_refuses(own, file);
	struct mutex *busy;

	if (why)
		return why;
	/* The notes have to begin outside of the guest. */
	busy = virtax_crash_busy(file->private_data);
	if (!mutex_trylock(busy))
		return VIRTAX_CRASH_BUSY;
	why = virtax_crash_keep_idle(own, machine, file);
	mutex_unlock(busy);
	return why;
}

static long virtax_crash_keep(struct virtax_crash_file *own, struct virtax_crash_keep __user *user)
{
	struct virtax_crash_keep keep;
	struct file *file;

	if (copy_from_user(&keep, user, sizeof(keep)))
		return -EFAULT;
	keep.why = VIRTAX_CRASH_NOT_ARMED;
	if (armed) {
		file = fget(keep.processor);
		if (!file)
			return -EBADF;
		keep.why = virtax_crash_keep_one(own, keep.machine, file);
		fput(file);
	}
	return copy_to_user(user, &keep, sizeof(keep)) ? -EFAULT : 0;
}

static long virtax_crash_look(struct virtax_crash_file *own, struct virtax_crash_look __user *user)
{
	struct virtax_crash_look look;
	struct virtax_crash_head *into;
	struct virtax_crash_machine *machine;
	struct virtax_crash_kept *kept;
	u32 count = list_count_nodes(&own->processors);
	void *entry;
	u64 bytes, room;
	long error;

	if (!count)
		return -ENOENT;
	if (copy_from_user(&look, user, sizeof(look)))
		return -EFAULT;
	into = kvzalloc(PAGE_SIZE, GFP_KERNEL);
	if (!into)
		return -ENOMEM;
	*into = *head;
	bytes = virtax_crash_lay_out(into, head->names_size, 0, 1, count);
	room = look.size;
	look.size = bytes;
	error = copy_to_user(user, &look, sizeof(look)) ? -EFAULT : room < bytes ? -ENOSPC : 0;
	kvfree(into);
	if (error)
		return error;
	into = kvzalloc(bytes, GFP_KERNEL);
	if (!into)
		return -ENOMEM;
	*into = *head;
	virtax_crash_lay_out(into, head->names_size, 0, 1, count);
	into->state = VIRTAX_CRASH_LOOK;
	memcpy((void *)into + into->names, (void *)head + head->names, head->names_size);
	virtax_crash_times(into);
	machine = (void *)into + into->machines;
	*machine = *own->machine.entry;
	virtax_crash_copy_machine(into, machine, own->machine.kvm);
	entry = (void *)into + into->processors;
	list_for_each_entry(kept, &own->processors, beside) {
		struct virtax_crash_processor *processor = entry;

		if (!mutex_trylock(virtax_crash_busy(kept->vcpu))) {
			error = -EBUSY;
			break;
		}
		*processor = *kept->entry;
		processor->machine = 0;
		virtax_crash_copy_processor(into, processor, kept, false);
		mutex_unlock(virtax_crash_busy(kept->vcpu));
		entry += into->processor_size;
	}
	if (!error && copy_to_user(u64_to_user_ptr(look.to), into, bytes))
		error = -EFAULT;
	kvfree(into);
	return error;
}

/* The kernel's crash_kexec(), which starts the second kernel and is offered to no module. */
static void (*virtax_crash_next)(struct pt_regs *regs);

/*
 * The change itself, on one processor. All others stand in the kernel's own
 * stop (kernel/stop_machine.c) with their interrupts off. For that each thread
 * was switched away from at a place where the kernel does so anyway: no
 * processor of a machine is in its guest or on its way in or out, its registers
 * are in memory, and no thread holds what the kernel must not be stopped with.
 * From here on it is the way of a crash. The server's programs can be in the
 * middle of their work, as they can be in one.
 */
static int virtax_crash_change_now(void *data)
{
	const char **refused = data;
	struct virtax_crash_kept *kept;
	int bucket;

	hash_for_each_rcu(virtax_crash_processors, bucket, kept, node)
		if (READ_ONCE(kept->entry->inside)) {
			*refused = "a processor of a machine was still in its guest";
			return -EAGAIN;
		}
	*refused = virtax_keep_hand_over();
	if (*refused)
		return -EAGAIN;
	if (virtax_still_plan(true)) {
		virtax_crash_next(NULL);
		virtax_still_plan(false);
		*refused = "the kernel has no second one that it could go over to, or somebody is just loading it";
	} else {
		*refused = "nobody watches whether all processors stop";
	}
	virtax_keep_hand_back();
	return -ENOENT;
}

static long virtax_crash_change(struct virtax_crash_change __user *user)
{
	static const char *const name[] = { "crash_kexec" };
	struct virtax_crash_change change = {};
	const char *refused = "";
	unsigned long at;
	unsigned int tries = 0;
	int error;

	if (!capable(CAP_SYS_BOOT))
		return -EPERM;
	/* An indirect call to a function that no part of the kernel calls so would end this kernel there. */
	if (cpu_feature_enabled(X86_FEATURE_IBT))
		return -EOPNOTSUPP;
	error = virtax_find_functions(name, &at, 1);
	if (error)
		return error;
	virtax_crash_next = (void *)at;
	pr_emerg("virtax_host: this kernel goes over to the second one, as it was told to\n");
	/* A thread writes to the consoles, and it ends with this kernel. The machines run on meanwhile. */
	msleep(200);
	/* No layer, region or table changes meanwhile. What a machine does with its pages is asked at each try. */
	virtax_lock();
	while ((error = stop_machine(virtax_crash_change_now, &refused, NULL)) == -EAGAIN && ++tries < 20)
		usleep_range(500, 1000);
	virtax_unlock();
	pr_emerg("virtax_host: it does not go over: %s\n", refused);
	if (error != -EAGAIN && error != -ENOENT)
		return error;
	strscpy(change.refused, refused, sizeof(change.refused));
	return copy_to_user(user, &change, sizeof(change)) ? -EFAULT : 0;
}

static long virtax_crash_ioctl(struct file *file, unsigned int command, unsigned long argument)
{
	void __user *user = (void __user *)argument;
	long result;

	mutex_lock(&virtax_crash_lock);
	switch (command) {
	case VIRTAX_CRASH_ARM:
		result = virtax_crash_arm(user);
		break;
	case VIRTAX_CRASH_KEEP:
		result = virtax_crash_keep(file->private_data, user);
		break;
	case VIRTAX_CRASH_LOOK_AT:
		result = virtax_crash_look(file->private_data, user);
		break;
	case VIRTAX_CRASH_CHANGE:
		result = virtax_crash_change(user);
		break;
	default:
		result = -ENOTTY;
	}
	mutex_unlock(&virtax_crash_lock);
	return result;
}

static int virtax_crash_open(struct inode *inode, struct file *file)
{
	struct virtax_crash_file *own = kzalloc(sizeof(*own), GFP_KERNEL);

	if (!own)
		return -ENOMEM;
	INIT_LIST_HEAD(&own->processors);
	file->private_data = own;
	return 0;
}

static int virtax_crash_release(struct inode *inode, struct file *file)
{
	struct virtax_crash_file *own = file->private_data;
	struct virtax_crash_kept *kept, *next;

	mutex_lock(&virtax_crash_lock);
	if (!list_empty(&own->processors)) {
		list_for_each_entry(kept, &own->processors, beside) {
			hash_del_rcu(&kept->node);
			WRITE_ONCE(kept->entry->used, 0);
		}
		WRITE_ONCE(own->machine.entry->used, 0);
		if (hash_empty(virtax_crash_processors))
			virtax_crash_unhook(ARRAY_SIZE(hooks), ARRAY_SIZE(points));
		tracepoint_synchronize_unregister();
		synchronize_rcu();
		list_for_each_entry_safe(kept, next, &own->processors, beside) {
			fput(kept->file);
			kfree(kept);
		}
	}
	mutex_unlock(&virtax_crash_lock);
	kfree(own);
	return 0;
}

static const struct file_operations virtax_crash_operations = {
	.owner = THIS_MODULE,
	.open = virtax_crash_open,
	.release = virtax_crash_release,
	.unlocked_ioctl = virtax_crash_ioctl,
};

static struct miscdevice virtax_crash_device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "virtax-crash",
	.fops = &virtax_crash_operations,
	.mode = 0600,
};

/*
 * KVM may come and go while this module stays, so nothing of it is linked to:
 * its two tracepoints are found as it loads. While a machine is kept, KVM is
 * held by the files of the machine's processors.
 */
static int virtax_crash_module(struct notifier_block *block, unsigned long event, void *data)
{
	struct tp_module *module = data;
	tracepoint_ptr_t *at;
	unsigned int point;

	if (strcmp(module->mod->name, "kvm"))
		return NOTIFY_OK;
	mutex_lock(&virtax_crash_lock);
	kvm = event == MODULE_STATE_COMING ? module->mod : NULL;
	for (point = 0; point < ARRAY_SIZE(points); point++)
		points[point].point = NULL;
	if (event != MODULE_STATE_COMING) {
		/* Another build may come, and with it other places. */
		WRITE_ONCE(armed, false);
	} else {
		for (at = module->mod->tracepoints_ptrs;
		     at < module->mod->tracepoints_ptrs + module->mod->num_tracepoints; at++)
			for (point = 0; point < ARRAY_SIZE(points); point++)
				if (!strcmp(tracepoint_ptr_deref(at)->name, points[point].name))
					points[point].point = tracepoint_ptr_deref(at);
	}
	mutex_unlock(&virtax_crash_lock);
	return NOTIFY_OK;
}

static struct notifier_block virtax_crash_modules = { .notifier_call = virtax_crash_module };
static bool started;

/* For whoever has to know before a crash what a crash would write down: a machine per line, and how many processors. */
static int virtax_crash_say(char *buffer, const struct kernel_param *param)
{
	struct virtax_crash_kept *kept;
	int bucket, bytes = 0;
	u32 at, count;

	mutex_lock(&virtax_crash_lock);
	for (at = 0; armed && at < head->machines_count; at++) {
		if (!virtax_crash_machine_of(at)->used)
			continue;
		count = 0;
		hash_for_each(virtax_crash_processors, bucket, kept, node)
			count += kept->machine->at == at;
		bytes += sysfs_emit_at(buffer, bytes, "%#llx %u\n", virtax_crash_machine_of(at)->machine, count);
	}
	mutex_unlock(&virtax_crash_lock);
	return bytes;
}

static const struct kernel_param_ops kept_ops = { .get = virtax_crash_say };
module_param_cb(crash_kept, &kept_ops, NULL, 0400);
MODULE_PARM_DESC(crash_kept, "the machines whose processors a crash would write down, and how many of each (read only)");

/* A module that cannot do this still works as virtax's own: then the device is not there, and no machine is kept. */
void virtax_crash_start(void)
{
	int error = register_tracepoint_module_notifier(&virtax_crash_modules);
	void *start;
	u64 room;

	/*
	 * What an earlier crash left says nothing of the next one, also when
	 * nobody ever tells this module where KVM keeps its state. Whoever goes
	 * on with those machines has read it: until then the room is not ours.
	 */
	start = virtax_keep_room(&room);
	if (start && room > VIRTAX_STILL_ROOM)
		WRITE_ONCE(((struct virtax_crash_head *)(start + VIRTAX_STILL_ROOM))->magic, 0);
	if (!error) {
		error = misc_register(&virtax_crash_device);
		if (error)
			unregister_tracepoint_module_notifier(&virtax_crash_modules);
	}
	started = !error;
	if (error)
		pr_err("virtax_host: what the processors do is not written down in a crash (%d)\n", error);
}

void virtax_crash_end(void)
{
	if (!started)
		return;
	misc_deregister(&virtax_crash_device);
	unregister_tracepoint_module_notifier(&virtax_crash_modules);
	WRITE_ONCE(armed, false);
	if (head)
		head->magic = 0;
	head = NULL;
}
