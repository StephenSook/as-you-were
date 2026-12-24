// SPDX-License-Identifier: GPL-2.0-only
/*
 * For a test: a machine crashes its server. This Linux dies when a machine asks it for a call that no KVM has. A real one
 * would need an error in KVM. With the second call an interrupt dies that only comes while the server is at work for
 * that machine.
 */
#include <linux/irq_work.h>
#include <linux/kprobes.h>
#include <linux/kvm_host.h>
#include <linux/module.h>

#define CALL_DIES 0x41595701UL
#define CALL_INTERRUPT_DIES 0x41595702UL

static void die_in_interrupt(struct irq_work *work)
{
	panic("planted by a test: an interrupt that came while a machine was at work");
}
static struct irq_work interrupt = IRQ_WORK_INIT_HARD(die_in_interrupt);

static int asked(struct kprobe *probe, struct pt_regs *regs)
{
	const struct kvm_vcpu *vcpu = (const struct kvm_vcpu *)regs->di;

	switch (vcpu->arch.regs[VCPU_REGS_RAX]) {
	case CALL_DIES:
		panic("planted by a test: a call of a machine");
	case CALL_INTERRUPT_DIES:
		irq_work_queue(&interrupt);
	}
	return 0;
}

static struct kprobe probe = { .symbol_name = "kvm_emulate_hypercall", .pre_handler = asked };

static int __init guilty_init(void)
{
	return register_kprobe(&probe);
}
module_init(guilty_init);

static void __exit guilty_exit(void)
{
	unregister_kprobe(&probe);
	irq_work_sync(&interrupt);
}
module_exit(guilty_exit);

MODULE_DESCRIPTION("For a test: this Linux dies when a machine asks for it");
MODULE_LICENSE("GPL");
