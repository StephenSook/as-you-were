//! The access to a device a processor was in when its vmm ended: whether it
//! was carried out, and what it was answered.
//!
//! KVM gives an access to the vmm in the processor's kvm_run and takes the
//! answer with the next KVM_RUN. Each access gets a number of the processor's
//! own. In the file `access` stand, for each processor, the number of the
//! last one begun and of the last one finished; an access that changed a
//! device stands with its answer in the record of that device's new state.
//! Before the vmm touches a device it marks the exit reason in kvm_run
//! (`BEGUN`), which KVM writes afresh at the next exit: an unmarked access is
//! one the vmm had not begun.
//!
//! The file, little-endian: a page (`virtax-n`, u32 version, u32 processors;
//! at 64 the u32 words below), then 64 bytes for each processor: u64 begun,
//! u64 finished, u64 the number of the access that is being carried out again
//! (0: none; the highest bit set: a write the processor is past).

use std::cell::RefCell;
use std::collections::BTreeMap;
use std::path::Path;
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};

use prost::Message;

use super::record::{Mapped, PAGE, Record, Unreadable};
use crate::proto::kept::{self, Exit};

const MAGIC: u64 = u64::from_le_bytes(*b"virtax-n");
const VERSION: u32 = 1;
const WORDS: usize = 64;
const EACH: usize = 64;

/// What the vmm sets in kvm_run's exit reason once it has begun an access.
/// KVM's own reasons are small numbers.
pub const BEGUN: u32 = 0x4b50_0000;

/// A state of 4 bytes, whole with every write, whose last value counts.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Word {
    PciAddress = 0,
    ClockIndex = 1,
    VsockPort = 2,
    /// How the machine ended itself: 0 while it runs.
    Ended = 3,
}

/// Set in the number of an access that is carried out again when it is a
/// write the processor is past.
const PAST: u64 = 1 << 63;

pub struct Numbers {
    map: Mapped,
    processors: usize,
}

impl Numbers {
    pub fn create(path: &Path, processors: usize) -> std::io::Result<Self> {
        let map = Mapped::create(path, PAGE + processors * EACH)?;
        map.word(8).store(VERSION, Ordering::Relaxed);
        map.word(12).store(
            u32::try_from(processors).unwrap_or(u32::MAX),
            Ordering::Relaxed,
        );
        map.long(0).store(MAGIC, Ordering::Release);
        Ok(Self { map, processors })
    }

    pub fn open(path: &Path) -> Result<Self, Unreadable> {
        let map = Mapped::open(path)?;
        if map.length() < PAGE || map.long(0).load(Ordering::Acquire) != MAGIC {
            return Err(Unreadable::Foreign);
        }
        match map.word(8).load(Ordering::Relaxed) {
            VERSION => {}
            other => return Err(Unreadable::Version(other)),
        }
        let processors = map.word(12).load(Ordering::Relaxed) as usize;
        if map.length() != PAGE + processors * EACH {
            return Err(Unreadable::Foreign);
        }
        Ok(Self { map, processors })
    }

    pub fn survives(&self) -> bool {
        self.map.survives()
    }

    pub fn word(&self, word: Word) -> &AtomicU32 {
        self.map.word(WORDS + word as usize * 4)
    }

    fn of(&self, processor: usize) -> [&AtomicU64; 3] {
        assert!(processor < self.processors);
        [0, 8, 16].map(|at| self.map.long(PAGE + processor * EACH + at))
    }

    /// The numbers of the last access `processor` began and finished, and of
    /// the one that is being carried out again.
    pub fn read(&self, processor: usize) -> Option<[u64; 3]> {
        (processor < self.processors).then(|| {
            self.of(processor)
                .map(|number| number.load(Ordering::Acquire))
        })
    }

    fn begin(&self, processor: usize) -> u64 {
        let [begun, ..] = self.of(processor);
        let number = begun.load(Ordering::Relaxed) + 1;
        begun.store(number, Ordering::Release);
        number
    }

    fn finish(&self, processor: usize, number: u64) {
        self.of(processor)[1].store(number, Ordering::Release);
    }

    /// The last access of `processor` is carried out again from now on: the
    /// one it last began, or one that is `new` to the vmm. Its number.
    fn again(&self, processor: usize, new: bool, past: bool) -> u64 {
        let [begun, _, again] = self.of(processor);
        let number = begun.load(Ordering::Relaxed) + u64::from(new);
        again.store(number | if past { PAST } else { 0 }, Ordering::Release);
        begun.store(number, Ordering::Release);
        number
    }

    /// What was carried out again is done. Its number stays in its place:
    /// the exit it came from may be handed over once more.
    fn done(&self, processor: usize) {
        let [begun, finished, _] = self.of(processor);
        finished.store(begun.load(Ordering::Relaxed), Ordering::Release);
    }

    /// The machine is in a run of its own now, and an exit of the one before
    /// is refused: none of its accesses is carried out again any more.
    pub fn go_on(&self) {
        for processor in 0..self.processors {
            self.of(processor)[2].store(0, Ordering::Release);
        }
    }
}

thread_local! {
    /// The access this processor's thread is carrying out, for the record of
    /// the device it changes.
    static NOW: RefCell<Option<kept::Access>> = const { RefCell::new(None) };
}

/// Carries `access` out, one part of `size` bytes after the other. `data` is
/// what is written, or is filled with what is read; the first `had` parts of
/// it are done already.
pub fn carry_out(
    access: kept::Access,
    data: &mut [u8],
    had: usize,
    mut part: impl FnMut(&mut [u8]),
) {
    let size = usize::try_from(access.size).unwrap_or(1).max(1);
    let write = access.write;
    let mut value = data[..(had * size).min(data.len())].to_vec();
    let mut access = Some(access);
    for bytes in data.chunks_mut(size).skip(had) {
        if write {
            value.extend_from_slice(bytes);
        }
        if let Some(mut now) = access.take() {
            now.value.clone_from(&value);
            NOW.with_borrow_mut(|slot| *slot = Some(now));
        }
        part(bytes);
        access = NOW.take();
        if !write {
            value.extend_from_slice(bytes);
        }
    }
}

/// The numbering of one processor's accesses, as its thread carries them out.
pub fn numbered(
    numbers: &Numbers,
    mut access: kept::Access,
    mark: impl FnOnce(),
    data: &mut [u8],
    part: impl FnMut(&mut [u8]),
) {
    let processor = access.processor as usize;
    access.number = numbers.begin(processor);
    mark();
    let number = access.number;
    carry_out(access, data, 0, part);
    numbers.finish(processor, number);
}

/// As [`numbered`], for the access `exit` a vmm before did not finish: its
/// first `had` parts are done, and `past` says that the processor does not
/// make it itself. Until [`finish_again`] it is not done.
pub fn numbered_again(
    numbers: &Numbers,
    exit: &Exit,
    past: bool,
    data: &mut [u8],
    had: usize,
    part: impl FnMut(&mut [u8]),
) {
    let new = exit.reason & BEGUN != BEGUN;
    let number = numbers.again(exit.processor as usize, new, past);
    let access = kept::Access {
        processor: exit.processor,
        number,
        instruction: exit.instruction,
        port: exit.port,
        write: exit.write,
        place: exit.place,
        size: exit.size,
        count: exit.count,
        value: Vec::new(),
    };
    carry_out(access, data, had, part);
}

pub fn finish_again(numbers: &Numbers, processor: u32) {
    numbers.done(processor as usize);
}

/// The record of a device's state with the answers it gave: for each
/// processor the last access that changed it.
pub struct Answers {
    record: Record,
    /// The field of the record's message that holds the answers.
    tag: u32,
    state: Option<Vec<u8>>,
    answered: BTreeMap<u32, kept::Access>,
}

impl Answers {
    pub fn new(record: Record, tag: u32, answered: Vec<kept::Access>) -> Self {
        Self {
            record,
            tag,
            state: None,
            answered: answered
                .into_iter()
                .map(|access| (access.processor, access))
                .collect(),
        }
    }

    /// Writes `state`, the device's encoded without its answers, when it is
    /// not what was written last; with it, as one record, the access that is
    /// being carried out, answered with `given` when it is a read.
    pub fn changed(&mut self, state: &impl Message, given: Option<&[u8]>) {
        let state = state.encode_to_vec();
        if self.state.as_ref() != Some(&state) {
            self.write(state, given);
        }
    }

    /// As [`Self::changed`], also when the state is the same.
    pub fn always(&mut self, state: &impl Message, given: Option<&[u8]>) {
        self.write(state.encode_to_vec(), given);
    }

    fn write(&mut self, state: Vec<u8>, given: Option<&[u8]>) {
        NOW.with_borrow(|now| {
            if let Some(now) = now {
                let mut access = now.clone();
                access.value.extend_from_slice(given.unwrap_or_default());
                self.answered.insert(access.processor, access);
            }
        });
        let answers: Vec<kept::Access> = self.answered.values().cloned().collect();
        let mut body = state.clone();
        prost::encoding::message::encode_repeated(self.tag, &answers, &mut body);
        self.record.put(&body);
        self.state = Some(state);
    }
}

/// What is to be done about the access a processor was in.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Again {
    /// Nothing: none was open, or the one that was is done.
    Done,
    /// The processor stands on the instruction and makes the access again:
    /// it is answered with these bytes, and the device is not touched for
    /// them. A string access may have parts beyond them.
    Recorded(Vec<u8>),
    /// The access was not carried out, and the processor makes it by itself.
    Ask,
    /// The access was carried out up to this part, and the processor is past
    /// it: the vmm carries out the rest.
    Make(usize),
    /// It cannot be told what was carried out.
    Refuse(&'static str),
}

const KVM_EXIT_UNKNOWN: u32 = 0;
const KVM_EXIT_IO: u32 = 2;
const KVM_EXIT_MMIO: u32 = 6;

/// Whether KVM can have left the access `exit` names so: its direction, its
/// lengths and its parts belong together. An exit that names none is whole.
pub fn whole(exit: &Exit) -> Result<(), &'static str> {
    let port = match exit.reason & !BEGUN {
        KVM_EXIT_IO => true,
        KVM_EXIT_MMIO => false,
        _ => return Ok(()),
    };
    if exit.port != port {
        return Err("an access that its reason does not name");
    }
    let bytes = u64::from(exit.size) * u64::from(exit.count);
    let fits = match port {
        true => matches!(exit.size, 1 | 2 | 4) && (1..=4096).contains(&bytes),
        false => (1..=8).contains(&exit.size) && exit.count == 1,
    };
    if !fits || port && exit.place > 0xffff {
        return Err("an access of a size or at a place that there is not");
    }
    let given = if exit.write { bytes } else { 0 };
    if exit.data.len() as u64 != given {
        return Err("an access without all of its bytes, or with too many");
    }
    // Once all parts are done KVM counts one more than the last.
    if exit.part > exit.parts || port && exit.parts != 0 {
        return Err("a part of an access that has no such part");
    }
    Ok(())
}

/// What is to be done about how a processor left KVM last. `numbers` are its
/// numbers in the file `access`, `recorded` the last of its accesses that
/// stands in a device's record.
///
/// What it rests on is KVM's own order (arch/x86/kvm/x86.c): it names an
/// access in kvm_run before it moves the processor past a write to memory or
/// a string of OUTs, and leaves it on every read and on a single OUT until
/// the next KVM_RUN has taken the answer, which it does before it clears the
/// exit reason (vcpu_run).
pub fn answer_again(
    [begun, finished, again]: [u64; 3],
    recorded: Option<&kept::Access>,
    exit: &Exit,
) -> Again {
    let recorded = recorded.filter(|access| access.number == begun);
    let reason = exit.reason & !BEGUN;
    let names = matches!(reason, KVM_EXIT_IO | KVM_EXIT_MMIO);
    let same = |access: &kept::Access| {
        access.port == exit.port
            && access.write == exit.write
            && access.place == exit.place
            && access.size == exit.size
            && access.count == exit.count
            && (!exit.write || exit.data.starts_with(&access.value))
    };
    if again != 0 {
        // The vmm that ended was itself carrying the access out again, with
        // no other instruction run since.
        if again & PAST != 0 && finished == again & !PAST {
            return Again::Done;
        }
        return match recorded {
            Some(access) if access.number != again & !PAST => {
                Again::Refuse("another access was made while one was carried out again")
            }
            Some(access) if again & PAST != 0 => {
                match access.value.len() >= access.size as usize * access.count as usize {
                    true => Again::Done,
                    false => Again::Refuse("a write that was carried out again is half done"),
                }
            }
            Some(access) if access.instruction == exit.instruction => {
                match names && !same(access) {
                    true => Again::Refuse(
                        "the access that was carried out again is not the one KVM holds",
                    ),
                    false => Again::Recorded(access.value.clone()),
                }
            }
            Some(_) => Again::Done,
            None => Again::Refuse("the access that was carried out again has no record"),
        };
    }
    if !names {
        return match (exit.open, exit.inside && reason == KVM_EXIT_UNKNOWN) {
            (false, _) => Again::Done,
            // KVM had not named the access yet: the processor is still on it.
            (true, true) => Again::Ask,
            (true, false) => Again::Refuse("KVM holds an access open that it gave to no vmm"),
        };
    }
    if exit.parts > 1 {
        return Again::Refuse("the access is one KVM split into parts");
    }
    // The processor stands on an instruction that reads, and on an OUT that
    // KVM holds open.
    let on = exit.open && (!exit.write || exit.port);
    if exit.reason & BEGUN != BEGUN {
        return match (on, exit.write, exit.inside) {
            (true, ..) => Again::Ask,
            (false, true, false) => Again::Make(0),
            (false, true, true) => Again::Refuse("KVM was still moving the processor past a write"),
            (false, false, _) => Again::Refuse("KVM does not wait for the access its exit names"),
        };
    }
    if finished != begun && !exit.write && !exit.open {
        return Again::Refuse("KVM does not wait for the read that was being carried out");
    }
    let Some(access) = recorded else {
        // It changed nothing, or was not carried out.
        return match on || !exit.write || finished == begun {
            true => Again::Ask,
            false => Again::Make(0),
        };
    };
    if !same(access) {
        return Again::Refuse("the recorded access is not the one KVM holds");
    }
    let still = access.instruction == exit.instruction;
    if finished != begun {
        let parts = access.value.len() / usize::try_from(exit.size).unwrap_or(1).max(1);
        return match (still, on) {
            (false, _) => Again::Refuse("the processor moved while its access was carried out"),
            (true, true) => Again::Recorded(access.value.clone()),
            (true, false) if parts >= exit.count as usize => Again::Done,
            (true, false) => Again::Make(parts),
        };
    }
    // Finished: the next KVM_RUN gives the answer to the processor, and then
    // moves it past its instruction.
    if !still && exit.open {
        return Again::Refuse("the processor moved while KVM waited for its access");
    }
    if !still || !(exit.open || exit.inside) {
        return Again::Done;
    }
    match (exit.inside, exit.write, exit.port) {
        (true, ..) if exit.count > 1 => {
            Again::Refuse("KVM was giving the answers of a string to the processor")
        }
        (_, false, _) => Again::Recorded(access.value.clone()),
        (_, true, true) if exit.open => Again::Recorded(access.value.clone()),
        (_, true, true) => Again::Refuse("KVM was moving the processor past an OUT"),
        (_, true, false) => Again::Done,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn read() -> Exit {
        Exit {
            processor: 0,
            reason: KVM_EXIT_IO,
            port: true,
            write: false,
            place: 0x3f8,
            size: 1,
            count: 1,
            open: true,
            instruction: 0x1000,
            ..Default::default()
        }
    }

    fn written(mmio: bool) -> Exit {
        Exit {
            reason: if mmio { KVM_EXIT_MMIO } else { KVM_EXIT_IO },
            port: !mmio,
            write: true,
            data: vec![7],
            open: true,
            ..read()
        }
    }

    fn begun(exit: Exit) -> Exit {
        Exit {
            reason: exit.reason | BEGUN,
            ..exit
        }
    }

    fn record(number: u64, exit: &Exit, value: &[u8]) -> kept::Access {
        kept::Access {
            processor: exit.processor,
            number,
            instruction: exit.instruction,
            port: exit.port,
            write: exit.write,
            place: exit.place,
            size: exit.size,
            count: exit.count,
            value: value.to_vec(),
        }
    }

    #[test]
    fn a_read_is_answered_with_what_was_recorded_and_no_other_read_is() {
        let exit = read();
        let a = record(5, &exit, b"A");
        // Taken, recorded, and KVM not entered again; and entered, but the
        // instruction not yet completed.
        for finished in [4, 5] {
            assert_eq!(
                answer_again([5, finished, 0], Some(&a), &begun(exit.clone())),
                Again::Recorded(b"A".to_vec())
            );
        }
        // The same instruction again: KVM gave the vmm its next access.
        assert_eq!(answer_again([5, 5, 0], Some(&a), &exit), Again::Ask);
        // That one begun, and not recorded.
        assert_eq!(
            answer_again([6, 5, 0], Some(&a), &begun(exit.clone())),
            Again::Ask
        );
        // KVM took the answer, and the processor went on.
        let gone = Exit {
            open: false,
            instruction: 0x1001,
            ..begun(exit)
        };
        assert_eq!(answer_again([5, 5, 0], Some(&a), &gone), Again::Done);
    }

    #[test]
    fn a_write_the_processor_is_past_is_made_once() {
        for mmio in [true, false] {
            // KVM carries an OUT out in its emulator without holding it open.
            let exit = Exit {
                open: mmio,
                ..written(mmio)
            };
            let done = record(5, &exit, &[7]);
            assert_eq!(answer_again([4, 4, 0], None, &exit), Again::Make(0));
            assert_eq!(
                answer_again([5, 4, 0], None, &begun(exit.clone())),
                Again::Make(0)
            );
            assert_eq!(
                answer_again([5, 4, 0], Some(&done), &begun(exit.clone())),
                Again::Done
            );
            assert_eq!(
                answer_again([5, 5, 0], Some(&done), &begun(exit.clone())),
                Again::Done
            );
            // Finished without a change: the processor is past it as well.
            assert_eq!(answer_again([5, 5, 0], None, &begun(exit)), Again::Ask);
        }
    }

    #[test]
    fn a_write_the_processor_stands_on_is_not_made_twice() {
        let exit = written(false);
        let done = record(5, &exit, &[7]);
        assert_eq!(answer_again([4, 4, 0], None, &exit), Again::Ask);
        for finished in [4, 5] {
            assert_eq!(
                answer_again([5, finished, 0], Some(&done), &begun(exit.clone())),
                Again::Recorded(vec![7])
            );
        }
    }

    #[test]
    fn a_string_write_goes_on_after_the_parts_that_are_done() {
        let exit = Exit {
            count: 4,
            data: b"wxyz".to_vec(),
            open: false,
            ..written(false)
        };
        let half = record(5, &exit, b"wx");
        assert_eq!(
            answer_again([5, 4, 0], Some(&half), &begun(exit.clone())),
            Again::Make(2)
        );
        let whole = record(5, &exit, b"wxyz");
        assert_eq!(
            answer_again([5, 4, 0], Some(&whole), &begun(exit)),
            Again::Done
        );
    }

    #[test]
    fn a_processor_with_nothing_open_is_left_alone() {
        let halted = Exit {
            reason: 5,
            ..Default::default()
        };
        assert_eq!(answer_again([9, 9, 0], None, &halted), Again::Done);
    }

    #[test]
    fn what_is_unclear_is_refused() {
        let exit = read();
        let a = record(5, &exit, b"A");
        let unclear = [
            (
                "another place",
                5,
                Exit {
                    place: 0x3f9,
                    ..begun(exit.clone())
                },
            ),
            (
                "another instruction",
                5,
                Exit {
                    instruction: 2,
                    ..begun(exit.clone())
                },
            ),
            (
                "another direction",
                5,
                Exit {
                    write: true,
                    ..begun(exit.clone())
                },
            ),
            (
                "another size",
                5,
                Exit {
                    size: 2,
                    ..begun(exit.clone())
                },
            ),
            (
                "another count",
                5,
                Exit {
                    count: 2,
                    ..begun(exit.clone())
                },
            ),
            (
                "a string inside KVM",
                5,
                Exit {
                    inside: true,
                    count: 2,
                    ..begun(exit.clone())
                },
            ),
            (
                "in parts",
                5,
                Exit {
                    parts: 2,
                    ..begun(exit.clone())
                },
            ),
            (
                "not waited for",
                5,
                Exit {
                    open: false,
                    ..exit.clone()
                },
            ),
            (
                "half carried out and not waited for",
                4,
                Exit {
                    open: false,
                    ..begun(exit.clone())
                },
            ),
            (
                "given to no vmm",
                5,
                Exit {
                    reason: 10,
                    ..exit.clone()
                },
            ),
            (
                "a write inside KVM",
                5,
                Exit {
                    inside: true,
                    ..written(true)
                },
            ),
            (
                "a string write inside KVM",
                5,
                Exit {
                    inside: true,
                    open: false,
                    ..written(false)
                },
            ),
        ];
        for (what, finished, exit) in unclear {
            let again = answer_again([5, finished, 0], Some(&a), &exit);
            assert!(matches!(again, Again::Refuse(_)), "{what}: {again:?}");
        }
    }

    /// KVM was stopped while it handed an access over or took its answer.
    #[test]
    fn a_processor_inside_kvm_is_told_by_where_it_stands() {
        let inside = |exit: Exit| Exit {
            inside: true,
            ..exit
        };
        let exit = read();
        let a = record(5, &exit, b"A");
        // Making the exit, before and after its reason is there.
        for reason in [0, KVM_EXIT_IO] {
            let making = inside(Exit {
                reason,
                ..exit.clone()
            });
            assert_eq!(answer_again([5, 5, 0], Some(&a), &making), Again::Ask);
        }
        // Taking the answer: still open; closed, with the processor not
        // moved yet; and moved.
        for open in [true, false] {
            let taking = inside(Exit {
                open,
                ..begun(exit.clone())
            });
            assert_eq!(
                answer_again([5, 5, 0], Some(&a), &taking),
                Again::Recorded(b"A".to_vec())
            );
        }
        let moved = inside(Exit {
            open: false,
            instruction: 0x1001,
            ..begun(exit)
        });
        assert_eq!(answer_again([5, 5, 0], Some(&a), &moved), Again::Done);
        // The same of an OUT, where a string of OUTs, which KVM is past and
        // does not hold open, looks as one half moved.
        let exit = written(false);
        let done = record(5, &exit, &[7]);
        assert_eq!(
            answer_again([5, 5, 0], Some(&done), &inside(begun(exit.clone()))),
            Again::Recorded(vec![7])
        );
        let closed = inside(Exit {
            open: false,
            ..begun(exit)
        });
        assert!(matches!(
            answer_again([5, 5, 0], Some(&done), &closed),
            Again::Refuse(_)
        ));
    }

    /// The vmm that answered an access again ended while it did: the answer
    /// is given once more, unless the instruction is done.
    #[test]
    fn an_access_answered_again_is_answered_again_once_more() {
        let exit = read();
        let a = record(5, &exit, b"A");
        for exit in [exit.clone(), begun(exit.clone())] {
            assert_eq!(
                answer_again([5, 5, 5], Some(&a), &exit),
                Again::Recorded(b"A".to_vec())
            );
            let other = Exit { place: 7, ..exit };
            assert!(matches!(
                answer_again([5, 5, 5], Some(&a), &other),
                Again::Refuse(_)
            ));
        }
        let gone = Exit {
            instruction: 0x1001,
            open: false,
            ..exit
        };
        assert_eq!(answer_again([5, 5, 5], Some(&a), &gone), Again::Done);
    }

    /// A vmm that carried an access out again may end before the machine runs.
    /// The next one is given the same exit: the access is not made once more.
    #[test]
    fn what_was_carried_out_again_is_not_made_a_third_time() {
        let directory = tempfile::tempdir().expect("a directory");
        for changes in [true, false] {
            let path = directory.path().join(format!("access-{changes}"));
            let numbers = Numbers::create(&path, 1).expect("made");
            let recorded = RefCell::new(None);
            let part = |_: &mut [u8]| {
                if changes {
                    *recorded.borrow_mut() = NOW.with_borrow(Clone::clone);
                }
            };
            // KVM gave it to no vmm before.
            let exit = Exit {
                count: 2,
                data: b"AB".to_vec(),
                open: false,
                ..written(false)
            };
            let ask = || {
                let numbers = numbers.read(0).expect("one processor");
                answer_again(numbers, recorded.borrow().as_ref(), &exit)
            };
            assert_eq!(ask(), Again::Make(0));
            let mut data = exit.data.clone();
            numbered_again(&numbers, &exit, true, &mut data, 0, part);
            finish_again(&numbers, 0);
            assert_eq!(ask(), Again::Done);
            numbers.go_on();
            assert_eq!(numbers.read(0), Some([1, 1, 0]));
        }
    }

    /// One instruction can read from a device and write what it read to
    /// another one. The read was answered again, and the vmm ended in the
    /// write: that has a number of its own, so it is not made a second time.
    #[test]
    fn a_write_made_with_an_answer_given_again_is_never_made_twice() {
        let of_the_read = record(5, &read(), b"A");
        let of_the_write = record(6, &written(true), b"A");
        for finished in [5, 6] {
            for recorded in [Some(&of_the_write), Some(&of_the_read), None] {
                for exit in [written(true), begun(written(true)), read()] {
                    let what = answer_again([6, finished, 5], recorded, &exit);
                    assert!(matches!(what, Again::Refuse(_)), "{what:?}");
                }
            }
        }
    }

    #[test]
    fn a_device_records_each_processors_last_answer_with_its_state() {
        let directory = tempfile::tempdir().expect("a directory");
        let path = directory.path().join("serial");
        let numbers = Numbers::create(&directory.path().join("access"), 2).expect("made");
        let record = Record::create(&path, 4096).expect("made");
        let mut answers = Answers::new(record, 2, Vec::new());
        let state = |scratch| kept::SerialPort {
            serial: Some(crate::proto::saved::Serial {
                scratch,
                ..Default::default()
            }),
            answered: Vec::new(),
        };
        let ask = |processor| kept::Access {
            processor,
            port: true,
            size: 1,
            count: 2,
            ..Default::default()
        };
        let read = || {
            let (_, body) = super::super::record::newest(&path)
                .expect("read")
                .expect("whole");
            kept::SerialPort::decode(&body[..]).expect("a port")
        };
        answers.changed(&state(1), None);
        assert!(read().answered.is_empty());

        let mut data = [0; 2];
        let mut turn = 0;
        numbered(
            &numbers,
            ask(1),
            || {},
            &mut data,
            |part| {
                turn += 1;
                part[0] = turn;
                answers.changed(&state(10 + u32::from(turn)), Some(part));
                let now = read();
                assert_eq!(now.serial.expect("a port").scratch, 10 + u32::from(turn));
                assert_eq!(now.answered[0].value, (1..=turn).collect::<Vec<u8>>());
                assert_eq!(now.answered[0].number, 1);
                assert_eq!(numbers.read(1), Some([1, 0, 0]));
            },
        );
        assert_eq!(data, [1, 2]);
        assert_eq!(numbers.read(1), Some([1, 1, 0]));

        // An access that changes nothing leaves the record as it is.
        numbered(
            &numbers,
            ask(1),
            || {},
            &mut data,
            |part| {
                answers.changed(&state(12), Some(part));
            },
        );
        assert_eq!(read().answered[0].number, 1);
        // Another processor's answer stands beside the first one's, and a
        // change no processor made leaves both.
        numbered(
            &numbers,
            ask(0),
            || {},
            &mut data,
            |part| {
                answers.always(&state(12), Some(part));
            },
        );
        answers.changed(&state(13), None);
        let now = read();
        let who: Vec<_> = now
            .answered
            .iter()
            .map(|access| (access.processor, access.number))
            .collect();
        assert_eq!(who, [(0, 1), (1, 1)]);
        assert_eq!(numbers.read(1), Some([2, 2, 0]));
    }

    /// Whoever comes after a vmm that ended in the device's part finds the
    /// mark, and does not make the access a second time.
    #[test]
    fn an_access_has_its_number_and_then_its_mark_before_the_device_has_it() {
        let directory = tempfile::tempdir().expect("a folder");
        let numbers = Numbers::create(&directory.path().join("access"), 1).expect("made");
        let access = kept::Access {
            port: true,
            write: true,
            size: 1,
            count: 2,
            ..Default::default()
        };
        let marked = std::cell::Cell::new(false);
        let mark = || {
            assert_eq!(numbers.read(0), Some([1, 0, 0]));
            marked.set(true);
        };
        let mut parts = 0;
        numbered(&numbers, access, mark, &mut [0; 2], |_| {
            assert!(marked.get(), "the device has it before it is marked");
            parts += 1;
        });
        assert_eq!(parts, 2);
    }
}
