//! What it costs a guest that the module is asked for its written pages, as
//! whoever copies a running machine asks again and again.

use std::time::Instant;

use virtax_host_module::{Control, PAGE};
use virtax_machine::Bytes;

use crate::guest::Guest;
use crate::{Machine, PAGES, middle, said};

/// Where the pages lie that the guest uses.
const FROM: u32 = 16 << 20;
/// It reads each of them and then writes a few, far from each other.
const READ: u32 = 4096;
const WRITTEN: u32 = 87;
const APART: u32 = 47;
const TURNS: usize = 25;

/// Reads the pages, writes to the few, halts, and again.
fn code() -> Vec<u8> {
    let page = PAGE as u32;
    let mut code = vec![0xbe]; // mov esi, FROM
    code.extend(FROM.to_le_bytes());
    code.push(0xb9); // mov ecx, READ
    code.extend(READ.to_le_bytes());
    code.extend([0x8b, 0x06, 0x81, 0xc6]); // mov eax, [esi]; add esi, PAGE
    code.extend(page.to_le_bytes());
    code.extend([0x49, 0x75, 0xf5]); // dec ecx; jnz to the read
    code.push(0xbf); // mov edi, FROM
    code.extend(FROM.to_le_bytes());
    code.push(0xb9); // mov ecx, WRITTEN
    code.extend(WRITTEN.to_le_bytes());
    code.extend([0xff, 0x07, 0x81, 0xc7]); // inc dword [edi]; add edi, APART pages
    code.extend((APART * page).to_le_bytes());
    code.extend([0x49, 0x75, 0xf5]); // dec ecx; jnz to the write
    code.push(0xf4); // hlt
    let back = i8::try_from(-(code.len() as i32 + 2)).expect("a short jump");
    code.extend([0xeb, back as u8]); // jmp to the start
    code
}

/// How many faults of guests this kernel's KVM has handled: here runs only one guest.
fn faults() -> u64 {
    std::fs::read_to_string("/sys/kernel/debug/kvm/pf_taken")
        .expect("KVM counts the faults of its guests")
        .trim()
        .parse()
        .expect("a number")
}

fn asked(control: &Control, machine: &Machine) -> u64 {
    control
        .written(&machine.region.name, Bytes(PAGES * PAGE))
        .expect("the module answers")
        .expect("the region is there")
        .iter()
        .map(|run| run.size.0 / PAGE)
        .sum()
}

#[test]
#[ignore = "a measurement: needs root, KVM and the host module loaded (try/costs)"]
fn a_guest_whose_written_pages_are_asked_for() {
    let control = Control::open().expect("the host module is loaded");
    let machine = Machine::made(&control, "asked");
    // Every page is there before, so that a fault is only of a mapping that went.
    for page in 0..u64::from(READ) {
        // SAFETY: the byte lies inside the live mapping, which no guest uses yet.
        unsafe {
            machine
                .bytes()
                .add((u64::from(FROM) + page * PAGE) as usize)
                .write_volatile(0)
        };
    }
    let mut guest = Guest::made(&machine, &code());
    guest.runs_to_its_halt();
    asked(&control, &machine);
    guest.runs_to_its_halt();
    let left = |guest: &mut Guest| {
        let before = faults();
        let took = guest.runs_to_its_halt();
        (took.as_nanos() as f64, faults() - before)
    };
    let (mut alone, mut after, mut asking, mut again) = (vec![], vec![], vec![], vec![]);
    for _ in 0..TURNS {
        let (took, none) = left(&mut guest);
        assert_eq!(none, 0, "nothing took a mapping from the guest");
        alone.push(took);
        let began = Instant::now();
        let told = asked(&control, &machine);
        asking.push(began.elapsed().as_nanos() as f64);
        assert_eq!(told, u64::from(WRITTEN));
        let (took, faulted) = left(&mut guest);
        after.push(took);
        again.push(faulted as f64);
        // How many more there may be, costs-table says: the module that this
        // one is held against drops thousands.
        assert!(
            faulted >= u64::from(WRITTEN),
            "every page told is told again"
        );
    }
    said("asked-told", f64::from(WRITTEN), "pages/answer");
    said("asked-not", middle(alone), "ns/round");
    said("asked-for", middle(after), "ns/round");
    said("asked-faults", middle(again), "faults/round");
    said("asked-answer", middle(asking), "ns/answer");
    drop(guest);
    machine.gone(&control);
}
