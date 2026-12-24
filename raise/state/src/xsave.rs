//! The guest's vector and other extended registers, in the form KVM_GET_XSAVE has them in.

use crate::names::*;
use crate::record::{LEFT_OUT, LOADED, Object, long, word};
use crate::state::Processor;

const AREA: usize = 4096;
const MXCSR: usize = 24;
const REGISTERS: usize = 160;
const SOFTWARE: usize = 464;
const HEADER: usize = 512;
pub const PACKED_AS: usize = 520;
pub const PARTS: usize = 576;
const PACKED: u64 = 1 << 63;

const X87: u64 = 1;
const SSE: u64 = 1 << 1;
const YMM: u64 = 1 << 2;
const PKRU: usize = 9;
const CET_USER_PART: usize = 11;
const CET_KERNEL_PART: usize = 12;

/// What the guest's kernel alone may read, which has no place in the area.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Supervisor {
    pub user_cet: u64,
    /// The shadow stack pointers of the privilege levels 0 to 3.
    pub stacks: [u64; 4],
}

pub struct Vectors {
    pub area: Vec<u8>,
    pub supervisor: Supervisor,
}

/// Which bits of MXCSR this processor has. The record is of the same server, and a new area says it too.
#[cfg(target_arch = "x86_64")]
fn mxcsr_mask() -> [u8; 4] {
    #[repr(align(16))]
    struct Fx([u8; 512]);
    let mut fx = Fx([0; 512]);
    // SAFETY: every x86-64 processor has FXSAVE, and it writes 512 bytes on a border of 16.
    unsafe { std::arch::x86_64::_fxsave64(fx.0.as_mut_ptr()) };
    [fx.0[28], fx.0[29], fx.0[30], fx.0[31]]
}

#[cfg(not(target_arch = "x86_64"))]
fn mxcsr_mask() -> [u8; 4] {
    [0; 4]
}

/// Takes the registers from the processor that held them, or from memory: the mark of the last entry tells which.
pub fn area(processor: &mut Processor<'_>) -> Result<Vectors, String> {
    let head = &processor.record.head;
    let memory = &processor.fpstate.bytes[processor.record.names.at(FPSTATE_REGS).at as usize..];
    let live = long(memory, PACKED_AS) & LOADED != 0;
    let held;
    let from: &[u8] = if live {
        held = processor.host.as_ref().ok_or("its registers were in a processor that did not write them down")?;
        &held.xsave
    } else {
        memory
    };
    // The guest may have what was in memory, and what it is shown of that is KVM's choice.
    let allowed = processor.vcpu.get(VCPU_XCR0_ALLOWED) | X87 | SSE;
    if allowed & !head.parts != 0 {
        return Err(format!("it may use registers that are not in the record ({:#x})", allowed & !head.parts));
    }
    let shown = processor.fpstate.get(FPSTATE_USER_PARTS) & allowed;
    let (has, packed_as) = (long(from, HEADER), long(from, PACKED_AS));
    let packed = packed_as & PACKED != 0;

    let mut area = vec![0; AREA];
    if has & X87 != 0 {
        area[..MXCSR].copy_from_slice(&from[..MXCSR]);
        area[32..REGISTERS].copy_from_slice(&from[32..REGISTERS]);
    } else {
        area[..4].copy_from_slice(&[0x7f, 3, 0, 0]);
    }
    area[MXCSR..32].copy_from_slice(&from[MXCSR..32]);
    if has & (SSE | YMM) == 0 {
        area[MXCSR..MXCSR + 4].copy_from_slice(&0x1f80u32.to_le_bytes());
        area[MXCSR + 4..32].copy_from_slice(&mxcsr_mask());
    }
    if has & SSE != 0 {
        area[REGISTERS..REGISTERS + 256].copy_from_slice(&from[REGISTERS..REGISTERS + 256]);
    }
    // Linux says here which parts it lets programs use, also those that no guest here may have.
    let left_out =
        (0..32).filter(|part| head.part_flags[*part] & LEFT_OUT != 0).fold(0, |all, part| all | 1u64 << part);
    area[SOFTWARE..SOFTWARE + 8].copy_from_slice(&((head.parts | left_out) & !head.supervisor_parts).to_le_bytes());
    let mut supervisor = Supervisor::default();
    let mut next = PARTS;
    for part in 2..32 {
        if packed && packed_as >> part & 1 == 0 {
            continue;
        }
        let (size, place) = (head.part_size[part] as usize, head.part_at[part] as usize);
        let at = if packed {
            if head.part_flags[part] & 2 != 0 {
                next = next.next_multiple_of(64);
            }
            let at = next;
            next += size;
            at
        } else {
            place
        };
        if has >> part & 1 == 0 {
            continue;
        }
        let bytes = from
            .get(at..at + size)
            .filter(|_| size != 0)
            .ok_or_else(|| format!("part {part} of its registers was not written whole"))?;
        match part {
            CET_USER_PART => {
                let user = Object { names: &processor.record.names, bytes };
                supervisor.user_cet = user.get(CET_USER);
                supervisor.stacks[3] = user.get(CET_USER_SSP);
            }
            CET_KERNEL_PART => {
                supervisor.stacks[..3].copy_from_slice(&[long(bytes, 0), long(bytes, 8), long(bytes, 16)])
            }
            PKRU => {}
            _ if shown >> part & 1 != 0 => match area.get_mut(place..place + size) {
                Some(to) => to.copy_from_slice(bytes),
                None => return Err(format!("part {part} of its registers does not fit into virtax's state")),
            },
            _ => {}
        }
    }
    let mut parts = has & shown;
    if shown >> PKRU & 1 != 0 {
        // The kernel keeps it apart from the others, and shows it always.
        let place = head.part_at[PKRU] as usize;
        parts |= 1 << PKRU;
        let to = area.get_mut(place..place + 4).ok_or("PKRU does not fit into virtax's state")?;
        to.copy_from_slice(&processor.pkru()?.to_le_bytes());
    }
    area[HEADER..HEADER + 8].copy_from_slice(&parts.to_le_bytes());
    debug_assert_eq!(word(&area, HEADER + 8), 0);
    if live {
        processor.note("its vector registers were in the processor".into());
    }
    Ok(Vectors { area, supervisor })
}
