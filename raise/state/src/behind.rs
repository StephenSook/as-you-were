// SPDX-License-Identifier: Apache-2.0
//! What a guest's processor had done to the interrupt controllers and KVM had not followed yet when the server died.
//!
//! With AVIC the processor runs a machine's local controllers itself. It leaves the guest only for what it cannot do, and
//! for most of that behind the instruction that asked for it. So the instruction does not come again, and what KVM still
//! had to do is done here as arch/x86/kvm/svm/avic.c and arch/x86/kvm/lapic.c do it. Nothing says whether KVM had done it
//! already. All of it can be done again, but a message to another processor can then come twice.

use crate::state::apic;

/// The processor could not deliver a message to other processors, or could not do an access to its controller.
const MESSAGE: u32 = 0x401;
const ACCESS: u32 = 0x402;

/// Bits of the register with which a processor sends a message.
const LOGICAL: u32 = 1 << 11;
const BUSY: u32 = 1 << 12;
const ASSERTED: u32 = 1 << 14;
const LEVEL: u32 = 1 << 15;
/// A local source of interrupts is switched off.
const MASKED: u32 = 1 << 16;
/// The controller is switched on by the guest.
const ON: u32 = 1 << 8;

/// What KVM was asked for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Asked {
    /// To send a message: the two halves of the register for it.
    Message { low: u32, high: u32 },
    /// To follow a write to this register, which has its value already.
    Write(usize),
    /// To end this interrupt.
    End(u32),
}

/// What an exit left to KVM, or nothing when its instruction comes again or nothing was left.
pub fn asked(exit: u32, first: u64, second: u64) -> Option<Asked> {
    let (low, high) = (first as u32, (first >> 32) as u32);
    match exit {
        // For 1 the interrupt waits at the other processor already, which finds it as it goes on. The rest reaches none.
        MESSAGE => matches!(second >> 32, 0 | 2).then_some(Asked::Message { low, high }),
        ACCESS if high & 1 != 0 => match (low & 0xff0) as usize {
            apic::END => Some(Asked::End(second as u32 & 0xff)),
            place @ (apic::LOGICAL_ID
            | apic::LOGICAL_FORM
            | apic::SWITCH
            | apic::MESSAGE
            | apic::TIMER..=apic::LAST_SOURCE
            | apic::COUNT
            | apic::DIVIDE) => Some(Asked::Write(place)),
            _ => None,
        },
        _ => None,
    }
}

/// A processor's local controller, as the machine gets it back.
pub struct Local<'a> {
    /// The processor's number in the machine.
    pub id: u32,
    /// Its newer form, with wider numbers (x2APIC).
    pub newer: bool,
    pub page: &'a mut [u8],
    pub asked: Option<Asked>,
    /// How its timer was to count before the write that KVM had not followed.
    pub counted: u32,
    /// An NMI came for it.
    pub nmi: bool,
}

impl Local<'_> {
    fn get(&self, at: usize) -> u32 {
        apic::get(self.page, at)
    }

    fn change(&mut self, at: usize, to: impl FnOnce(u32) -> u32) {
        let value = to(self.get(at));
        apic::set(self.page, at, value);
    }

    fn mark(&mut self, row: usize, vector: u32, on: bool) {
        let (at, bit) = apic::bit(row, vector);
        self.change(at, |bits| if on { bits | bit } else { bits & !bit });
    }

    /// Whether this interrupt waits here or is being handled.
    pub fn has(&self, vector: u32) -> bool {
        [apic::WAITING, apic::SERVICE].into_iter().any(|row| self.is_marked(row, vector))
    }

    fn is_marked(&self, row: usize, vector: u32) -> bool {
        let (at, bit) = apic::bit(row, vector);
        self.get(at) & bit != 0
    }

    /// Whether a message from a controller of that form is for this one (kvm_apic_match_dest).
    fn is_meant(&self, newer: bool, to: u32, logical: bool) -> bool {
        if to == if newer { u32::MAX } else { 0xff } {
            return true;
        }
        let (own, group) = (self.get(apic::LOGICAL_ID), self.get(apic::LOGICAL_FORM) >> 28 != 0xf);
        match (logical, self.newer) {
            (false, true) => to == self.id,
            (false, false) => to == self.get(apic::ID) >> 24,
            (true, true) => to >> 16 == own >> 16 && to & own & 0xffff != 0,
            (true, false) if group => to >> 4 == own >> 28 && to & own >> 24 & 0xf != 0,
            (true, false) => to & own >> 24 != 0,
        }
    }

    /// Follows a write to one of its registers (kvm_lapic_reg_write).
    fn follow(&mut self, place: usize) {
        let deadline = |timer: u32| timer >> 17 & 3 == 2;
        let on = self.get(apic::SWITCH) & ON != 0;
        match place {
            apic::LOGICAL_ID if !self.newer => self.change(place, |id| id & 0xff00_0000),
            apic::LOGICAL_FORM => self.change(place, |form| form | 0x0fff_ffff),
            apic::SWITCH if !on => {
                for source in (apic::TIMER..=apic::LAST_SOURCE).step_by(16) {
                    self.change(source, |source| source | MASKED);
                }
            }
            apic::TIMER..=apic::LAST_SOURCE => {
                if !on {
                    self.change(place, |source| source | MASKED);
                }
                if place == apic::TIMER && deadline(self.get(place)) != deadline(self.counted) {
                    self.change(apic::COUNT, |_| 0);
                    self.change(apic::LEFT, |_| 0);
                }
            }
            // It starts now, when nothing says how long ago KVM had started it.
            apic::COUNT if !deadline(self.get(apic::TIMER)) => {
                let count = self.get(place);
                self.change(apic::LEFT, |_| count);
            }
            apic::DIVIDE => self.change(place, |by| by & 0xb),
            _ => {}
        }
    }
}

/// What was done, each with the number of its processor, or the one with which the machine cannot go on, and why.
pub type Said = Result<Vec<(u32, String)>, (u32, String)>;

/// Does what KVM had not done yet.
pub fn follow(locals: &mut [Local]) -> Said {
    let mut said = Vec::new();
    for from in 0..locals.len() {
        let local = &mut locals[from];
        let (id, Some(asked)) = (local.id, local.asked.take()) else { continue };
        let words = match asked {
            Asked::End(vector) => {
                if !local.is_marked(apic::SERVICE, vector) {
                    continue;
                }
                local.mark(apic::SERVICE, vector, false);
                format!("the guest had ended interrupt {vector}")
            }
            Asked::Write(apic::MESSAGE) => {
                let (low, high) = (local.get(apic::MESSAGE), local.get(apic::MESSAGE + 16));
                send(locals, from, low, high).map_err(|why| (id, why))?
            }
            Asked::Message { low, high } => send(locals, from, low, high).map_err(|why| (id, why))?,
            Asked::Write(place) => {
                local.follow(place);
                format!("KVM had not followed a write to its controller ({place:#x})")
            }
        };
        said.push((id, words));
    }
    Ok(said)
}

/// Sends a message (kvm_apic_send_ipi, __apic_accept_irq).
fn send(locals: &mut [Local], from: usize, low: u32, high: u32) -> Result<String, String> {
    let (vector, kind, newer) = (low & 0xff, low >> 8 & 7, locals[from].newer);
    locals[from].change(apic::MESSAGE, |low| low & !BUSY);
    let to = if newer { high } else { high >> 24 };
    let nothing = low & LEVEL != 0 && low & ASSERTED == 0;
    match kind {
        0 | 1 | 4 => {}
        5 if nothing => return Ok("it had taken back a restart of another processor".into()),
        5 | 6 => return Err("it was starting another processor".into()),
        _ => return Err(format!("it was sending a message of kind {kind}, which is not sent again here")),
    }
    let mut came = 0;
    for (at, local) in locals.iter_mut().enumerate() {
        let meant = match low >> 18 & 3 {
            0 => local.is_meant(newer, to, low & LOGICAL != 0),
            1 => at == from,
            2 => true,
            _ => at != from,
        };
        if !meant {
            continue;
        }
        if kind == 4 {
            local.nmi = true;
        } else if nothing || local.get(apic::SWITCH) & ON == 0 {
            continue;
        } else {
            local.mark(apic::LEVELS, vector, low & LEVEL != 0);
            local.mark(apic::WAITING, vector, true);
        }
        came += 1;
        // One of them is enough for an interrupt that goes to whoever has the least to do.
        if kind == 1 {
            break;
        }
    }
    let what = if kind == 4 { "an NMI".into() } else { format!("interrupt {vector}") };
    Ok(format!("{what} had not reached the {came} processors that it was for"))
}

/// Opens each line of the common controller whose interrupt has been ended, as KVM does it right after that.
///
/// KVM notes at the line that its interrupt went out and takes the next one only when that is ended. The interrupt waits
/// at a processor before the note is made, and it is ended there before the note goes. So a note without its interrupt
/// was about to go, and with it nothing would come from this line for ever.
pub fn open(lines: &mut [u64], has: impl Fn(u32) -> bool) -> Vec<usize> {
    const OUT: u64 = 1 << 14;
    const WHILE_IT_IS_THERE: u64 = 1 << 15;
    let stuck = |line: u64| line & OUT != 0 && line & WHILE_IT_IS_THERE != 0 && !has(line as u32 & 0xff);
    let opened = lines.iter().enumerate().filter(|(_, line)| stuck(**line)).map(|(at, _)| at).collect::<Vec<_>>();
    opened.iter().for_each(|at| lines[*at] &= !OUT);
    opened
}

#[cfg(test)]
mod tests {
    use super::*;

    const VECTOR: u32 = 0xe1;

    /// The controllers of four processors, switched on, each with its number in the forms that Linux gives them.
    struct Made {
        newer: bool,
        pages: Vec<Vec<u8>>,
        asked: Option<Asked>,
        counted: u32,
    }

    impl Made {
        fn new(newer: bool, asked: Asked) -> Self {
            let page = |id: u32| {
                let mut page = vec![0; 1024];
                let (number, logical) = if newer { (id, 1 << id) } else { (id << 24, 1 << id << 24) };
                for (at, value) in [
                    (apic::ID, number),
                    (apic::LOGICAL_ID, logical),
                    (apic::LOGICAL_FORM, u32::MAX),
                    (apic::SWITCH, ON | 0xff),
                ] {
                    apic::set(&mut page, at, value);
                }
                page
            };
            Self { newer, pages: (0..4).map(page).collect(), asked: Some(asked), counted: 0 }
        }

        /// Processor 1 is the one whose exit KVM had not followed. Answers what was said, and who got an NMI.
        fn follow(&mut self) -> (Said, Vec<u32>) {
            let (newer, counted) = (self.newer, self.counted);
            let mut locals: Vec<_> = (0..)
                .zip(&mut self.pages)
                .map(|(id, page)| {
                    let asked = if id == 1 { self.asked } else { None };
                    Local { id, newer, page, asked, counted, nmi: false }
                })
                .collect();
            let said = follow(&mut locals);
            (said, locals.iter().filter(|local| local.nmi).map(|local| local.id).collect())
        }

        fn get(&self, id: usize, at: usize) -> u32 {
            apic::get(&self.pages[id], at)
        }

        /// The processors at which an interrupt waits, or is being handled.
        fn with(&self, row: usize, vector: u32) -> Vec<usize> {
            let (at, bit) = apic::bit(row, vector);
            (0..self.pages.len()).filter(|id| self.get(*id, at) & bit != 0).collect()
        }
    }

    #[test]
    fn a_message_reaches_whom_it_was_for() {
        const LOWEST: u32 = 1 << 8;
        let short = |how: u32| how << 18;
        // In the older form the other processor's number stands in the upper byte.
        for (newer, low, high, to) in [
            (true, 0, 2, vec![2]),
            (false, 0, 2 << 24, vec![2]),
            (true, 0, u32::MAX, vec![0, 1, 2, 3]),
            (false, 0, 0xff << 24, vec![0, 1, 2, 3]),
            (true, 0, 0xff, vec![]),
            (true, LOGICAL, 0b1100, vec![2, 3]),
            (true, LOGICAL, 1 << 16 | 0b1100, vec![]),
            (false, LOGICAL, 0b101 << 24, vec![0, 2]),
            (true, LOGICAL | LOWEST, 0b1100, vec![2]),
            (true, short(1), 3, vec![1]),
            (true, short(2), 3, vec![0, 1, 2, 3]),
            (false, short(3), 0, vec![0, 2, 3]),
            // An interrupt that is taken back is none.
            (true, LEVEL, 2, vec![]),
        ] {
            let asserted = if low == LEVEL { 0 } else { ASSERTED };
            let mut made = Made::new(newer, Asked::Message { low: low | asserted | VECTOR, high });
            let (said, nmis) = made.follow();
            assert_eq!(made.with(apic::WAITING, VECTOR), to, "{newer} {low:#x} {high:#x}");
            assert_eq!((said.map(|said| said.len()), nmis), (Ok(1), vec![]));
        }
        // In groups of four, as Linux has them with more than 8 processors of the older form.
        let mut made = Made::new(false, Asked::Message { low: LOGICAL | ASSERTED | VECTOR, high: 0x21 << 24 });
        for (id, page) in made.pages.iter_mut().enumerate() {
            apic::set(page, apic::LOGICAL_FORM, 0x0fff_ffff);
            apic::set(page, apic::LOGICAL_ID, [0x11, 0x21, 0x22, 0x31][id] << 24);
        }
        assert!(made.follow().0.is_ok());
        assert_eq!(made.with(apic::WAITING, VECTOR), [1]);
    }

    #[test]
    fn a_message_is_sent_as_what_it_is() {
        const RESTART: u32 = 5 << 8;
        let message = |low| Made::new(true, Asked::Message { low, high: 2 });
        let mut made = message(ASSERTED | VECTOR);
        // That processor has its controller off, so nothing waits there.
        apic::set(&mut made.pages[2], apic::SWITCH, 0xff);
        assert_eq!(
            made.follow().0,
            Ok(vec![(1, "interrupt 225 had not reached the 0 processors that it was for".into())])
        );
        assert_eq!(made.with(apic::WAITING, VECTOR), Vec::<usize>::new());
        // An NMI has no number, and comes also to a controller that is off.
        let mut made = message(4 << 8 | ASSERTED);
        apic::set(&mut made.pages[2], apic::SWITCH, 0xff);
        assert_eq!(made.follow().1, [2]);
        assert_eq!(made.with(apic::WAITING, 0), Vec::<usize>::new());
        // A level stays marked as one, and what comes later at the same number without one is none.
        let mut made = message(LEVEL | ASSERTED | VECTOR);
        assert!(made.follow().0.is_ok());
        assert_eq!(made.with(apic::LEVELS, VECTOR), [2]);
        made.asked = Some(Asked::Message { low: ASSERTED | VECTOR, high: 2 });
        assert!(made.follow().0.is_ok());
        assert_eq!(made.with(apic::LEVELS, VECTOR), Vec::<usize>::new());
        // Whoever was about to start another processor is refused, also when the start itself was the message.
        for low in [RESTART | ASSERTED, 6 << 8 | ASSERTED | 0x9a, RESTART | ASSERTED | LEVEL] {
            let refused = (1, "it was starting another processor".to_owned());
            assert_eq!(message(low).follow().0, Err(refused), "{low:#x}");
        }
        assert_eq!(message(RESTART | LEVEL).follow().0.map(|said| said.len()), Ok(1));
        assert!(message(2 << 8 | ASSERTED).follow().0.is_err());
    }

    #[test]
    fn a_message_that_is_only_written_down_is_sent_too() {
        for (newer, high) in [(true, 3), (false, 3 << 24)] {
            let mut made = Made::new(newer, Asked::Write(apic::MESSAGE));
            apic::set(&mut made.pages[1], apic::MESSAGE, BUSY | ASSERTED | VECTOR);
            apic::set(&mut made.pages[1], apic::MESSAGE + 16, high);
            assert!(made.follow().0.is_ok());
            assert_eq!(made.with(apic::WAITING, VECTOR), [3]);
            assert_eq!(made.get(1, apic::MESSAGE), ASSERTED | VECTOR);
        }
    }

    #[test]
    fn an_interrupt_is_ended_once() {
        let mut made = Made::new(true, Asked::End(VECTOR));
        for vector in [VECTOR, VECTOR - 1] {
            let (at, bit) = apic::bit(apic::SERVICE, vector);
            let before = made.get(1, at);
            apic::set(&mut made.pages[1], at, before | bit);
        }
        assert_eq!(made.follow().0, Ok(vec![(1, "the guest had ended interrupt 225".into())]));
        // KVM had done it already, and the one below is still being handled.
        assert_eq!(made.follow().0, Ok(vec![]));
        assert_eq!((made.with(apic::SERVICE, VECTOR), made.with(apic::SERVICE, VECTOR - 1)), (vec![], vec![1]));
        // It has come again meanwhile, and waits.
        let (at, bit) = apic::bit(apic::WAITING, VECTOR);
        apic::set(&mut made.pages[1], at, bit);
        assert_eq!(made.follow().0, Ok(vec![]));
        assert_eq!(made.with(apic::WAITING, VECTOR), [1]);
    }

    #[test]
    fn a_write_to_the_controller_is_followed() {
        const DEADLINE: u32 = 2 << 17;
        const PERIODIC: u32 = 1 << 17;
        const THIRD: usize = apic::TIMER + 0x30;
        // What the registers have, what KVM's own field says of the timer, which write it was, and what comes of it.
        type Registers<'a> = &'a [(usize, u32)];
        let cases: [(Registers, u32, usize, Registers); 11] = [
            // The timer starts with its whole count.
            (&[(apic::COUNT, 900), (apic::LEFT, 20)], 0, apic::COUNT, &[(apic::LEFT, 900)]),
            (&[(apic::COUNT, 0), (apic::LEFT, 20)], 0, apic::COUNT, &[(apic::LEFT, 0)]),
            // One that waits for a time has no count.
            (&[(apic::TIMER, DEADLINE), (apic::COUNT, 900)], DEADLINE, apic::COUNT, &[(apic::LEFT, 0)]),
            // Its kind changes: what it had counted for the other kind is void.
            (
                &[(apic::TIMER, DEADLINE | 236), (apic::COUNT, 900), (apic::LEFT, 20)],
                PERIODIC,
                apic::TIMER,
                &[(apic::TIMER, DEADLINE | 236), (apic::COUNT, 0), (apic::LEFT, 0)],
            ),
            (
                &[(apic::TIMER, 236), (apic::COUNT, 900), (apic::LEFT, 20)],
                PERIODIC,
                apic::TIMER,
                &[(apic::TIMER, 236), (apic::COUNT, 900), (apic::LEFT, 20)],
            ),
            // With the controller off every source of its own is off.
            (
                &[(apic::SWITCH, 0xff), (apic::TIMER, 236), (apic::LAST_SOURCE, 254)],
                0,
                apic::SWITCH,
                &[(apic::TIMER, MASKED | 236), (THIRD, MASKED), (apic::LAST_SOURCE, MASKED | 254)],
            ),
            (&[(apic::SWITCH, 0xff), (THIRD, 1024)], 0, THIRD, &[(THIRD, MASKED | 1024), (apic::TIMER, 0)]),
            (&[(THIRD, 1024)], 0, THIRD, &[(THIRD, 1024)]),
            (&[(apic::TIMER, 236)], 0, apic::SWITCH, &[(apic::TIMER, 236)]),
            (&[(apic::LOGICAL_FORM, 0xf000_0000)], 0, apic::LOGICAL_FORM, &[(apic::LOGICAL_FORM, u32::MAX)]),
            (&[(apic::DIVIDE, u32::MAX)], 0, apic::DIVIDE, &[(apic::DIVIDE, 0xb)]),
        ];
        for (at, (has, counted, place, gets)) in cases.into_iter().enumerate() {
            let mut made = Made::new(true, Asked::Write(place));
            made.counted = counted;
            has.iter().for_each(|(at, value)| apic::set(&mut made.pages[1], *at, *value));
            assert_eq!(made.follow().0.map(|said| said.len()), Ok(1));
            for (register, value) in gets {
                assert_eq!(made.get(1, *register), *value, "case {at}, register {register:#x}");
            }
        }
        for (newer, left) in [(true, 0x0012_0003), (false, 0)] {
            let mut made = Made::new(newer, Asked::Write(apic::LOGICAL_ID));
            apic::set(&mut made.pages[1], apic::LOGICAL_ID, 0x0012_0003);
            assert!(made.follow().0.is_ok());
            assert_eq!(made.get(1, apic::LOGICAL_ID), left);
        }
    }

    #[test]
    fn what_an_exit_left_is_told_by_its_words() {
        let write = |place: u64| 1 << 32 | place;
        let message = Some(Asked::Message { low: 0x40e1, high: 3 });
        for (exit, first, second, left) in [
            (MESSAGE, 3 << 32 | 0x40e1, 0, message),
            (MESSAGE, 3 << 32 | 0x40e1, 2 << 32 | 7, message),
            // It waits there already, or it never was one.
            (MESSAGE, 3 << 32 | 0x40e1, 1 << 32, None),
            (MESSAGE, 3 << 32 | 0x40e1, 3 << 32, None),
            (MESSAGE, 3 << 32 | 0x40e1, 4 << 32, None),
            (ACCESS, write(0xb0), 0xe1, Some(Asked::End(0xe1))),
            (ACCESS, write(0x380), 0, Some(Asked::Write(0x380))),
            (ACCESS, write(0x350), 0, Some(Asked::Write(0x350))),
            (ACCESS, write(0x300), 0, Some(Asked::Write(0x300))),
            // A read, and a write that does not come behind its instruction: the guest does it again.
            (ACCESS, 0x380, 0, None),
            (ACCESS, write(0x390), 0, None),
            (0x400, write(0x380), 0, None),
        ] {
            assert_eq!(asked(exit, first, second), left, "{exit:#x} {first:#x} {second:#x}");
        }
    }

    #[test]
    fn a_line_whose_interrupt_is_over_is_open_again() {
        let line = |vector: u64, level: bool| 1 << 14 | u64::from(level) << 15 | vector;
        let mut lines = [line(0x31, true), line(0x32, true), line(0x33, false), 1 << 15 | 0x34];
        let before = lines;
        assert_eq!(open(&mut lines, |vector| vector == 0x31), [1]);
        assert_eq!(lines, [before[0], 1 << 15 | 0x32, before[2], before[3]]);
    }
}
