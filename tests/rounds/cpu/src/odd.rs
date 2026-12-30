//! The machine of odd/odd.c has a value in every register that no system uses, and names each one that comes back changed.
//! Here is the fault of its control: one bit is changed in all that it holds. The places are those of KVM's own structs
//! (linux/kvm.h, asm/kvm.h).

use std::arch::x86_64::__cpuid_count;
use virtax_vmm::proto::saved;

/// The word on the machine's kernel line by which it is known that this is the one.
pub const WORD: &str = "odd=";
/// Its file, beside the guest-kernel of the others.
pub const FILE: &str = "odd";

/// kvm_regs: 18 of 8 bytes. RCX counts while the others are held, and RIP is where the machine stands.
const GENERAL: usize = 18;
const RCX: usize = 2;
const RIP: usize = 16;
const FLAGS: usize = 17;
/// The bit AC, which means nothing to a kernel that has no SMAP.
const AC: usize = 18;

/// kvm_sregs: DS, ES, FS and GS with their selectors and two bases, TR and the local table, the limits of the two other
/// tables, CR0 (WP), CR2, CR3 (PWT), CR4 (TSD), CR8 and EFER (SCE): the place, and the bit in it.
const SYSTEM: [(usize, usize); 17] = [
    (24 + 12, 0),
    (48 + 12, 0),
    (72 + 12, 0),
    (96 + 12, 0),
    (72, 12),
    (96, 12),
    (144 + 12, 6),
    (168 + 12, 6),
    (168, 3),
    (192 + 8, 9),
    (208 + 8, 12),
    (224, 16),
    (232, 20),
    (240, 3),
    (248, 2),
    (256, 3),
    (264, 0),
];

/// kvm_debugregs: DR0 to DR3, DR6 and DR7.
const DEBUG: [(usize, usize); 6] = [(0, 12), (8, 12), (16, 12), (24, 12), (32, 14), (40, 9)];

/// The local interrupt controller: the priority, which is CR8, three entries of its table, and the divider of its timer.
const LOCAL: [(usize, usize); 5] = [(0x80, 7), (0x330, 3), (0x340, 3), (0x370, 3), (0x3e0, 0)];

/// The parts of the vector registers by their number in XSAVE, each with a byte in it.
const PARTS: [(u32, usize); 9] = [(0, 2), (0, 24), (0, 115), (1, 343), (2, 145), (5, 53), (6, 126), (7, 1023), (9, 2)];

/// Every other register, by its number, and the bit.
const MODELS: [(u32, u32); 38] = [
    (0xc000_0103, 9),
    (0xc000_0081, 50),
    (0xc000_0082, 9),
    (0xc000_0083, 9),
    (0xc000_0084, 9),
    (0xc000_0102, 9),
    (0x174, 9),
    (0x175, 9),
    (0x176, 9),
    (0x277, 56),
    (0x48, 2),
    (0xc001_011f, 2),
    (0xda0, 11),
    (0x6a0, 0),
    (0x6a2, 0),
    (0x6a4, 9),
    (0x6a5, 9),
    (0x6a6, 9),
    (0x6a7, 9),
    (0x6a8, 9),
    (0xc001_0015, 24),
    (0xc000_0104, 9),
    (0xc001_0200, 0),
    (0xc001_0201, 9),
    (0xc001_020a, 0),
    (0xc001_020b, 9),
    (0x3b, 9),
    (0x1a0, 9),
    (0x140, 0),
    (0x4b56_4d05, 0),
    (0x1d9, 0),
    (0x1db, 9),
    (0x1dc, 9),
    (0x1dd, 9),
    (0x1de, 9),
    // The interrupt controller again, should a server ever list these.
    (0x833, 3),
    (0x834, 3),
    (0x837, 3),
];

fn flip(bytes: &mut [u8], at: usize, bit: usize) {
    if let Some(byte) = bytes.get_mut(at + bit / 8) {
        *byte ^= 1 << (bit % 8);
    }
}

/// One bit of every register that the machine holds.
pub fn change(processor: &mut saved::Processor) {
    for at in (0..GENERAL).filter(|at| ![RCX, RIP, FLAGS].contains(at)) {
        flip(&mut processor.regs, 8 * at, 33);
    }
    flip(&mut processor.regs, 8 * FLAGS, AC);
    SYSTEM.iter().for_each(|(at, bit)| flip(&mut processor.sregs, *at, *bit));
    DEBUG.iter().for_each(|(at, bit)| flip(&mut processor.debug_regs, *at, *bit));
    LOCAL.iter().for_each(|(at, bit)| flip(&mut processor.lapic, *at, *bit));
    // XCR0 is the only one that KVM lists: without the wide registers when it had them, and otherwise with PKRU turned round.
    if let Some(shown) = processor.xcrs.get_mut(16..18) {
        if shown[0] & 0xe0 != 0 { shown[0] &= !0xe0 } else { shown[1] ^= 2 }
    }
    for (part, byte) in PARTS {
        // The first two are where they always were, and the processor says it of the others.
        let place = if part < 2 { 0 } else { __cpuid_count(0xd, part).ebx as usize };
        flip(&mut processor.xsave, place + byte, 4);
    }
    for msr in &mut processor.msrs {
        if let Some((_, bit)) = MODELS.iter().find(|(index, _)| *index == msr.index) {
            msr.data ^= 1 << bit;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn differ(old: &[u8], new: &[u8]) -> usize {
        old.iter().zip(new).filter(|(old, new)| old != new).count()
    }

    #[test]
    fn every_register_is_changed_once_and_those_that_are_not_held_never() {
        let msrs = MODELS.iter().map(|(index, _)| saved::Msr { index: *index, data: 0 });
        // The time counter goes on, and is not held.
        let msrs: Vec<_> = msrs.chain([saved::Msr { index: 0x10, data: 0 }]).collect();
        let old = saved::Processor {
            regs: vec![0; 144],
            sregs: vec![0; 312],
            debug_regs: vec![0; 128],
            lapic: vec![0; 1024],
            xcrs: vec![0xff; 392],
            xsave: vec![0; 4096],
            msrs,
            ..Default::default()
        };
        let mut new = old.clone();
        change(&mut new);
        assert_eq!(differ(&old.regs, &new.regs), GENERAL - 2);
        assert_eq!((&new.regs[16..24], &new.regs[128..136]), (&[0; 8][..], &[0; 8][..]));
        assert_eq!(differ(&old.sregs, &new.sregs), SYSTEM.len());
        assert_eq!(differ(&old.debug_regs, &new.debug_regs), DEBUG.len());
        assert_eq!(differ(&old.lapic, &new.lapic), LOCAL.len());
        assert_eq!((new.xcrs[16], differ(&old.xcrs, &new.xcrs)), (0x1f, 1));
        assert!(differ(&old.xsave, &new.xsave) >= 4);
        assert!(new.msrs[..MODELS.len()].iter().all(|msr| msr.data.count_ones() == 1));
        assert_eq!(new.msrs[MODELS.len()].data, 0);
    }

    /// The numbers and names of the registers that the machine itself has in its list.
    fn those_of_the_machine() -> Vec<(u32, &'static str)> {
        let list =
            include_str!("../odd/odd.c").split_once("models[] = {\n").and_then(|(_, rest)| rest.split_once("};"));
        let lines = list.expect("the list").0.lines();
        lines
            .map(|line| {
                let (name, rest) =
                    line.trim().strip_prefix("{\"").and_then(|line| line.split_once("\", 0x")).expect(line);
                (u32::from_str_radix(rest.split_once(',').expect(line).0, 16).expect(line), name)
            })
            .collect()
    }

    #[test]
    fn the_control_changes_each_register_that_the_machine_has_in_its_list() {
        // Two are among those of kvm_sregs, and one is the divider of the interrupt controller's timer.
        let elsewhere = [0xc000_0100, 0xc000_0101, 0x83e];
        let changed = |index: &u32| MODELS.iter().any(|(of, _)| of == index) || elsewhere.contains(index);
        let all = those_of_the_machine();
        let missing: Vec<_> = all.iter().filter(|(index, _)| !changed(index)).collect();
        assert!(missing.is_empty(), "{missing:x?}");
        assert_eq!(all.len(), MODELS.len() + elsewhere.len());
    }
}
