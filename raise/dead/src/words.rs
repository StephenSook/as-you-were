//! The last words of the Linux that died: the end of its log, read out of its memory.
//!
//! The dead kernel describes its log itself, for just such readers (vmcoreinfo, `kernel/printk/printk.c`). A line that
//! was being written when it died is not whole and is left out.

use crate::{Dead, Memory, Vmcore};

/// One line of the log.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Word {
    /// Nanoseconds on the dead kernel's own clock, which began with it.
    pub at: u64,
    pub text: String,
}

/// As much of the end of the log as is read.
pub const LINES: usize = 200;

/// The end of the log of the Linux that died before this one, the oldest line at the beginning. Only as long as none of
/// its memory was given away.
pub fn last() -> Result<Vec<Word>, String> {
    let (memory, told) = Vmcore::open()?;
    let dead = Dead::any(memory, &told)?;
    let words = read(&dead, &told, LINES)?;
    // What was given away meanwhile may hold anything.
    dead.is_untouched()?;
    Ok(words)
}

/// What it died of, in the kernel's own words: the line of the panic, and what led to it when that is another line.
///
/// An Oops has no line of a panic. Where it is to end the whole Linux, the kernel goes to the second one before it would
/// write that line (oops_end in arch/x86/kernel/dumpstack.c). So it is named here, with its first line.
pub fn reason(words: &[Word]) -> Option<String> {
    let last = |begin: &str| words.iter().rposition(|word| word.text.starts_with(begin));
    let one_of = |word: &Word, causes: &[&str]| causes.iter().any(|cause| word.text.starts_with(cause));
    let Some(panic) = last("Kernel panic - not syncing") else {
        // In nanoseconds. Of what is older than that Linux had not died.
        const TOGETHER: u64 = 1_000_000_000;
        let oops = last("Oops: ")?;
        let near = |word: &&Word| words[oops].at.saturating_sub(word.at) < TOGETHER;
        let first = words[..oops].iter().filter(near).rfind(|word| one_of(word, &["BUG: ", "kernel BUG at"]));
        return Some(format!("a fault of its own (Oops): {}", first.unwrap_or(&words[oops]).text));
    };
    let causes =
        ["BUG: ", "kernel BUG at", "Oops: ", "general protection fault", "watchdog: ", "mce: [Hardware Error]"];
    let led = words[..panic].iter().rfind(|word| one_of(word, &causes));
    Some(led.map_or_else(|| words[panic].text.clone(), |led| format!("{}; {}", led.text, words[panic].text)))
}

/// The last thing that the hardware reported as broken: the kernel marks such lines (HW_ERR, include/linux/printk.h).
pub fn hardware(words: &[Word]) -> Option<&str> {
    words.iter().rev().map(|word| word.text.as_str()).find(|text| text.contains("[Hardware Error]"))
}

fn read<M: Memory>(dead: &Dead<M>, told: &str, lines: usize) -> Result<Vec<Word>, String> {
    let word = |name: String| {
        let found = told.lines().find_map(|line| line.strip_prefix(&*name)?.strip_prefix('='));
        found.ok_or_else(|| format!("the dead kernel does not tell its {name}"))
    };
    let number = |name: String| word(name.clone())?.parse::<u64>().map_err(|error| format!("{name}: {error}"));
    let offset = |of: &str| number(format!("OFFSET({of})"));
    let size = |of: &str| number(format!("SIZE({of})"));
    let symbol = |of: &str| u64::from_str_radix(word(format!("SYMBOL({of})"))?, 16).map_err(|error| error.to_string());

    let ring = dead.u64(symbol("prb")?)?;
    let descriptions = ring + offset("printk_ringbuffer.desc_ring")?;
    let texts = ring + offset("printk_ringbuffer.text_data_ring")?;
    let counter = offset("atomic_long_t.counter")?;
    // The numbers of two powers, and no Linux has a log beyond these.
    let bits = |at: u64, most: u32| match dead.u32(at)? {
        bits if (1..=most).contains(&bits) => Ok(bits),
        bits => Err(format!("the dead kernel's log is damaged: 2^{bits} of something")),
    };
    let count = 1_u64 << bits(descriptions + offset("prb_desc_ring.count_bits")?, 26)?;
    let room = bits(texts + offset("prb_data_ring.size_bits")?, 31)?;
    let entries = dead.u64(descriptions + offset("prb_desc_ring.descs")?)?;
    let infos = dead.u64(descriptions + offset("prb_desc_ring.infos")?)?;
    let data = dead.u64(texts + offset("prb_data_ring.data")?)?;
    let newest = dead.u64(descriptions + offset("prb_desc_ring.head_id")? + counter)?;
    let oldest = dead.u64(descriptions + offset("prb_desc_ring.tail_id")? + counter)?;
    let (entry_size, info_size) = (size("prb_desc")?, size("printk_info")?);
    let state_at = offset("prb_desc.state_var")? + counter;
    let place = offset("prb_desc.text_blk_lpos")?;
    let (begin_at, next_at) = (place + offset("prb_data_blk_lpos.begin")?, place + offset("prb_data_blk_lpos.next")?);
    let (length_at, time_at) = (offset("printk_info.text_len")?, offset("printk_info.ts_nsec")?);

    /// The number of an entry is all but the two highest bits, which are its state.
    const NUMBER: u64 = u64::MAX >> 2;
    /// States in which the text is whole.
    const WHOLE: [u64; 2] = [1, 2];
    let mut words = Vec::new();
    let mut id = newest & NUMBER;
    for _ in 0..count {
        if words.len() == lines {
            break;
        }
        let entry = entries + id % count * entry_size;
        let state = dead.u64(entry + state_at)?;
        if state & NUMBER == id && WHOLE.contains(&(state >> 62)) {
            let info = infos + id % count * info_size;
            let (begin, next) = (dead.u64(entry + begin_at)?, dead.u64(entry + next_at)?);
            let length = u64::from(dead.u32(info + length_at)? & 0xffff);
            let text = text(begin, next, room, length).map(|(at, length)| {
                let mut text = vec![0; length];
                dead.read(data + at, &mut text).map(|()| String::from_utf8_lossy(&text).into_owned())
            });
            words.push(Word { at: dead.u64(info + time_at)?, text: text.transpose()?.unwrap_or_default() });
        }
        if id == oldest & NUMBER {
            break;
        }
        id = id.wrapping_sub(1) & NUMBER;
    }
    words.reverse();
    Ok(words)
}

/// Where in the ring of 2^`room` bytes a text lies, and how much of it is there. None when it has no bytes.
fn text(begin: u64, next: u64, room: u32, length: u64) -> Option<(u64, usize)> {
    // An odd number is the kernel's word for "no text".
    if begin & 1 != 0 || next <= begin {
        return None;
    }
    let inside = |position: u64| position & ((1 << room) - 1);
    // A text that does not fit before the end of the ring lies at its beginning.
    let (at, bytes) =
        if begin >> room == (next - 1) >> room { (inside(begin), next - begin) } else { (0, inside(next)) };
    // It begins with the number of its entry.
    let length = length.min(bytes.checked_sub(8)?).min(1 << room);
    Some((at + 8, usize::try_from(length).ok()?))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::made_up::{LARGE_AT, SMALL, SMALL_AT, TOLD, pages};

    const LOG: &str = "SYMBOL(prb)=ffffc90000003000\nOFFSET(printk_ringbuffer.desc_ring)=0\n\
        OFFSET(printk_ringbuffer.text_data_ring)=48\nOFFSET(atomic_long_t.counter)=0\n\
        OFFSET(prb_desc_ring.count_bits)=0\nOFFSET(prb_desc_ring.descs)=8\nOFFSET(prb_desc_ring.infos)=16\n\
        OFFSET(prb_desc_ring.head_id)=24\nOFFSET(prb_desc_ring.tail_id)=32\nOFFSET(prb_data_ring.size_bits)=0\n\
        OFFSET(prb_data_ring.data)=8\nSIZE(prb_desc)=24\nOFFSET(prb_desc.state_var)=0\nOFFSET(prb_desc.text_blk_lpos)=8\n\
        OFFSET(prb_data_blk_lpos.begin)=0\nOFFSET(prb_data_blk_lpos.next)=8\nSIZE(printk_info)=88\n\
        OFFSET(printk_info.text_len)=16\nOFFSET(printk_info.ts_nsec)=8\n";

    /// A log with room for four lines and 64 bytes. Of each line: its number, state, place, next place, and text.
    fn log(newest: u64, oldest: u64, lines: &[(u64, u64, u64, u64, &str)]) -> Result<Vec<Word>, String> {
        let pages = pages();
        pages.write(LARGE_AT, &[0; 4096]);
        let at = |place: u64, value: u64| pages.write(SMALL_AT + place, &value.to_ne_bytes());
        at(0, SMALL + 0x100);
        for (place, value) in [(0, 2), (8, SMALL + 0x200), (16, SMALL + 0x300), (24, newest), (32, oldest), (48, 6)] {
            at(0x100 + place, value);
        }
        at(0x100 + 56, SMALL + 0x800);
        for (id, state, begin, next, text) in lines {
            let entry = 0x200 + id % 4 * 24;
            at(entry, state << 62 | id);
            at(entry + 8, *begin);
            at(entry + 16, *next);
            let info = 0x300 + id % 4 * 88;
            at(info + 8, id * 1000);
            pages.write(SMALL_AT + info + 16, &u16::try_from(text.len()).expect("short").to_ne_bytes());
            let place = if begin >> 6 == (next - 1) >> 6 { begin % 64 } else { 0 };
            if begin & 1 == 0 {
                at(0x800 + place, *id);
                pages.write(SMALL_AT + 0x800 + place + 8, text.as_bytes());
            }
        }
        let told = format!("{TOLD}{LOG}");
        read(&Dead::any(&pages, &told).expect("a dead kernel"), &told, LINES)
    }

    fn texts(words: Result<Vec<Word>, String>) -> Vec<(u64, String)> {
        words.expect("a log").into_iter().map(|word| (word.at, word.text)).collect()
    }

    #[test]
    fn the_lines_come_in_the_order_in_which_they_were_written() {
        // The third one goes on to the ring's beginning, and the last one has no text.
        let lines = [(5, 2, 80, 104, "one"), (6, 2, 104, 120, "two"), (7, 2, 120, 144, "three"), (8, 1, 1, 1, "")];
        let read = texts(log(8, 5, &lines));
        assert_eq!(read, [(5000, "one".into()), (6000, "two".into()), (7000, "three".into()), (8000, String::new())]);
    }

    #[test]
    fn a_line_that_ends_with_the_ring_is_no_line_at_its_beginning() {
        assert_eq!(texts(log(1, 1, &[(1, 2, 32, 64, "last bytes")])), [(1000, "last bytes".into())]);
    }

    #[test]
    fn a_line_that_was_being_written_is_left_out() {
        let lines = [(1, 2, 0, 16, "whole"), (2, 0, 16, 32, "half"), (3, 3, 32, 48, "old")];
        assert_eq!(texts(log(3, 1, &lines)), [(1000, "whole".into())]);
        // The place is another line's by now.
        assert_eq!(texts(log(6, 5, &[(1, 2, 0, 16, "whole")])), []);
    }

    #[test]
    fn a_damaged_log_is_an_error_or_short_but_never_more_than_is_there() {
        // A text that says it is longer than its place.
        assert_eq!(texts(log(1, 1, &[(1, 2, 0, 16, "much longer than that")])), [(1000, "much lon".into())]);
        // No line is the oldest: it ends after one round.
        let lines = [(1, 2, 0, 16, "one"), (2, 2, 16, 32, "two")];
        assert_eq!(texts(log(2, 99, &lines)).len(), 2);
        for (begin, next) in [(8, 4), (u64::MAX - 1, 4)] {
            assert_eq!(text(begin, next, 6, 100), None);
        }
        let pages = pages();
        for missing in ["SYMBOL(prb)", "SIZE(prb_desc)", "OFFSET(printk_info.text_len)"] {
            let told = format!("{TOLD}{LOG}").replace(missing, "x");
            let why = read(&Dead::any(&pages, &told).expect("a dead kernel"), &told, 1).expect_err(missing);
            assert!(why.contains(missing) || why.contains("no address"), "{why}");
        }
        // A ring that leads nowhere.
        let told = format!("{TOLD}{LOG}");
        assert!(read(&Dead::any(&pages, &told).expect("a dead kernel"), &told, 1).is_err());
    }

    #[test]
    fn broken_hardware_is_heard() {
        let words = |lines: &[&str]| lines.iter().map(|text| Word { at: 1, text: (*text).into() }).collect::<Vec<_>>();
        let (memory, firmware) = (
            "mce: [Hardware Error]: CPU 3: Machine Check Exception: 5 Bank 9: bea0000000000108",
            "{1}[Hardware Error]: Hardware error from APEI Generic Hardware Error Source: 0",
        );
        let end = "Kernel panic - not syncing: Fatal machine check";
        assert_eq!(hardware(&words(&["one", firmware, memory, "two", end])), Some(memory));
        assert_eq!(hardware(&words(&[firmware, end])), Some(firmware));
        assert_eq!(hardware(&words(&["mce: CPU0: Thermal monitoring enabled (TM1)", end])), None);
    }

    #[test]
    fn the_reason_is_the_panic_and_what_led_to_it() {
        let words = |lines: &[&str]| -> Vec<Word> {
            lines.iter().map(|text| Word { at: 0, text: (*text).to_owned() }).collect()
        };
        let panic = "Kernel panic - not syncing: Fatal exception";
        let bug = "BUG: unable to handle page fault for address: 0000000000001000";
        assert_eq!(reason(&words(&["BUG: an older one", bug, "#PF: x", panic, "---[ end ]"])), {
            Some(format!("{bug}; {panic}"))
        });
        assert_eq!(reason(&words(&["one", panic])), Some(panic.into()));
        assert_eq!(reason(&words(&["one", bug])), None);
        assert_eq!(reason(&[]), None);
    }

    /// In the first case the lines are those of a Linux 7.0 that a planted write to address 0 ended.
    #[test]
    fn the_reason_can_be_an_oops_that_no_line_of_a_panic_follows() {
        let bug = "BUG: kernel NULL pointer dereference, address: 0000000000000000";
        let oops = "Oops: Oops: 0002 [#1] SMP NOPTI";
        let words = |lines: &[(u64, &str)]| -> Vec<Word> {
            lines.iter().map(|(at, text)| Word { at: at * 1_000_000_000, text: (*text).to_owned() }).collect()
        };
        let whole = [(14, bug), (14, "#PF: supervisor write access in kernel mode"), (14, oops), (14, "RIP: 0010:x")];
        assert_eq!(reason(&words(&whole)), Some(format!("a fault of its own (Oops): {bug}")));
        let fault =
            "Oops: general protection fault, probably for non-canonical address 0xdead000000000100: 0000 [#1] SMP";
        // Linux had gone on after the older one.
        assert_eq!(
            reason(&words(&[(3, bug), (14, fault), (14, "RIP: 0010:x")])),
            Some(format!("a fault of its own (Oops): {fault}"))
        );
        let panic = "Kernel panic - not syncing: Hard LOCKUP";
        assert_eq!(reason(&words(&[(14, oops), (90, panic)])), Some(format!("{oops}; {panic}")));
    }
}
