//! What a record says of each processor, in numbers. Only for looking.
use kvm_bindings as kvm;
use raise_state::record::{self, Record};
use raise_state::{names::*, state};

fn at<T: Copy>(bytes: &[u8]) -> T {
    assert!(bytes.len() >= size_of::<T>());
    unsafe { std::ptr::read_unaligned(bytes.as_ptr().cast()) }
}
fn word(b: &[u8], a: usize) -> u32 { u32::from_le_bytes(b[a..a + 4].try_into().unwrap()) }
fn row(l: &[u8], a: usize) -> String {
    let v: Vec<_> = (0..256u32).filter(|v| word(l, a + 16 * (*v as usize / 32)) >> (v % 32) & 1 != 0).map(|v| format!("{v:#x}")).collect();
    v.join(",")
}

fn main() {
    for path in std::env::args().skip(1) {
        println!("==== {path}");
        let raw = std::fs::read(&path).unwrap();
        let record = Record::any(&raw).or_else(|_| Record::any(&raw[record::START..])).unwrap();
        let h = &record.head;
        println!("counter {:#x} khz {} monotonic {}", h.counter, h.khz, h.monotonic);
        let numbers: Vec<_> = record.machines().map(|(n, m)| (n, m)).collect();
        for (n, m) in numbers {
            for (a, p) in record.processors(n) {
                let vmx = record.of_processor(a, &p, record::SVM, VMX).unwrap();
                let vcpu = vmx.inner(VMX_VCPU);
                let lapic = record.of_processor(a, &p, record::LAPIC, LAPIC).unwrap();
                println!("noted cpu{}: inside {} entries {} left {} taken {}@{} back_in {} ended {}@{} offer {} old_in {} whole {}; kvm left {} injected {} vector {} soft {} exc inj {} pend {} attention {:#x} regs_dirty {:#x} hflags {:#x} fired {} target {} period {} deadline {:#x} mp {} pv_unhalted {}",
                    p.id, p.inside, p.entries, p.left, p.taken, p.taken_in, p.back_in, p.ended, p.ended_in, p.offer, p.old_in, p.whole,
                    vcpu.get(VCPU_LEFT), vcpu.get(VCPU_INTERRUPT_INJECTED), vcpu.get(VCPU_INTERRUPT_VECTOR), vcpu.get(VCPU_INTERRUPT_SOFT),
                    vcpu.get(VCPU_EXCEPTION_INJECTED), vcpu.get(VCPU_EXCEPTION_PENDING), vcpu.get(VCPU_ATTENTION), vcpu.get(VCPU_REGS_DIRTY), vcpu.get(VCPU_HFLAGS),
                    lapic.get(LAPIC_FIRED), lapic.get(LAPIC_TARGET), lapic.get(LAPIC_PERIOD), lapic.get(LAPIC_DEADLINE), vcpu.get(VCPU_MP_STATE), vcpu.get(VCPU_PV_UNHALTED));
            }
            let whole = match state::machine(&record, m.machine) { Ok(w) => w, Err(w) => { println!("refused {w}"); continue } };
            for note in &whole.notes { println!("note {note}"); }
            for (i, p) in whole.state.processors.iter().enumerate() {
                let regs: kvm::kvm_regs = at(&p.regs);
                let sregs: kvm::kvm_sregs = at(&p.sregs);
                let e: kvm::kvm_vcpu_events = at(&p.events);
                let d: kvm::kvm_debugregs = at(&p.debug_regs);
                let l = &p.lapic;
                println!("cpu{i} rip {:#x} rsp {:#x} rflags {:#x} cs {:#x} cr0 {:#x} cr3 {:#x} cr4 {:#x} cr8 {} mp {} exit {:?}", regs.rip, regs.rsp, regs.rflags, sregs.cs.selector, sregs.cr0, sregs.cr3, sregs.cr4, sregs.cr8, word(&p.mp_state, 0), whole.exits.get(i).map(|x| (x.reason, x.open, x.inside, x.place, x.size, x.write, x.data.clone())));
                println!("  irq inj {} nr {:#x} soft {} shadow {}; nmi inj {} pend {} masked {}; exc inj {} pend {} nr {} err {} payload {} {:#x}; triple {}", e.interrupt.injected, e.interrupt.nr, e.interrupt.soft, e.interrupt.shadow, e.nmi.injected, e.nmi.pending, e.nmi.masked, e.exception.injected, e.exception.pending, e.exception.nr, e.exception.error_code, e.exception_has_payload, e.exception_payload, e.triple_fault.pending);
                println!("  db {:x?} dr6 {:#x} dr7 {:#x}", d.db, d.dr6, d.dr7);
                println!("  apic id {:#x} tpr {:#x} ppr {:#x} svr {:#x} lvtt {:#x} lvt0 {:#x} tmict {:#x} tmcct {:#x} icr {:#x} {:#x} isr [{}] irr [{}] tmr [{}]", word(l, 0x20), word(l, 0x80), word(l, 0xa0), word(l, 0xf0), word(l, 0x320), word(l, 0x350), word(l, 0x380), word(l, 0x390), word(l, 0x300), word(l, 0x310), row(l, 0x100), row(l, 0x200), row(l, 0x180));
                println!("  msrs {}", p.msrs.iter().filter(|m| m.data != 0).map(|m| format!("{:x}={:x}", m.index, m.data)).collect::<Vec<_>>().join(" "));
            }
        }
    }
}
