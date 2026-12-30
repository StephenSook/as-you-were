//! Whether an error of the hardware ended the Linux that died. The state of a processor or a piece of memory can be damaged
//! then, and so can a machine or the kept table of connections, without anybody seeing it. So none goes on: machines start
//! again from their disks, and connections are lost.
//!
//! A machine check has a count of its own in the dead kernel. The other ways in which Linux ends for the hardware have
//! only their words in its log. What is no error for Linux is none here either. And what cannot be read is no error: then
//! all goes on, and a person is told to look at the hardware.

use raise_dead::words::Word;
use raise_dead::{Dead, Memory};

use crate::counted::Places;

/// The beginning of the kernel's code, and where it counts the processors that end it for a machine check (mce_panic in
/// arch/x86/kernel/cpu/mce/core.c).
pub const NAMES: [&str; 2] = ["_stext", "mce_panicked"];

/// That count. `told` is what the dead kernel left for its readers.
pub fn checks<M: Memory>(memory: M, told: &str, places: &Places<{ NAMES.len() }>) -> Result<u32, String> {
    let [beginning, count] = places.at;
    Dead::new(memory, told, &places.build, beginning)?.u32(count)
}

/// Whether anything may go on after that count and with that end of the log. The error is the reason why not. Else there
/// can be a word for a person: why nothing says what ended the dead Linux.
pub fn judge(count: Result<u32, String>, words: Result<Vec<Word>, String>) -> Result<Option<String>, String> {
    let ended = |how: &str| Err(format!("an error of the hardware ended the dead Linux ({how})"));
    if count.as_ref().is_ok_and(|count| *count > 0) {
        return ended("machine check");
    }
    let mut why = Vec::new();
    match words.as_deref().map(end) {
        Ok(End::Hardware(how)) => return ended(how),
        Ok(End::Unclear(it)) => why.push(it.into()),
        Ok(End::Other) => {}
        Err(error) => why.push(format!("its log cannot be read: {error}")),
    }
    why.extend(count.err().map(|error| format!("its count of machine checks cannot be read: {error}")));
    Ok((!why.is_empty()).then(|| format!("what ended the dead Linux is not known: {}", why.join("; "))))
}

const PANIC: &str = "Kernel panic - not syncing: ";
/// The other line that can be the last one: Linux may end at an Oops, and then it writes no line of a panic
/// (arch/x86/kernel/dumpstack.c).
const OOPS: &str = "Oops: ";
/// A machine check says so itself, but for three of its ends (arch/x86/kernel/cpu/mce/core.c).
const CHECK: &str = "achine check";
/// How the other panics for the hardware begin, in Linux 7.0.
const ENDS: [&str; 8] = [
    "Timeout: Not all CPUs entered broadcast exception handler",
    "Failed kernel mode recovery",
    "MCA architectural violation",
    // The firmware found an error and calls it fatal (drivers/acpi/apei/ghes.c).
    "GHES: Fatal hardware error",
    // The chipset reports one, and kernel.panic_on_io_nmi is set (arch/x86/kernel/nmi.c).
    "NMI IOCK error",
    // Memory or another part has one that cannot be repaired, and edac was told to end Linux then (drivers/edac).
    "UE ",
    "EDAC",
    // Linux was told not to go on without a broken page (vm.memory_failure_recovery, mm/memory-failure.c).
    "Memory failure on page",
];
/// An error on the bus ends it with the same words as an NMI that nobody knows. The line before says which it was, and
/// after an NMI that did not end it there is a line that says so (arch/x86/kernel/nmi.c).
const NMI: &str = "NMI: Not continuing";
const BUS: &str = "NMI: PCI system error (SERR)";
const UNKNOWN: &str = "Uhhuh. NMI received";
const SURVIVED: &str = "Dazed and confused";
/// So does hpwdt, for every NMI that the server's own controller makes (drivers/watchdog/hpwdt.c).
const CONTROLLER: &str = ": An NMI occurred. Depending on your system";

/// What the log of the dead Linux says of its end.
#[derive(Debug, PartialEq, Eq)]
pub enum End<'a> {
    /// An error of the hardware, in these words.
    Hardware(&'a str),
    /// It can have been one, and why nothing says so.
    Unclear(&'static str),
    Other,
}

pub fn end(words: &[Word]) -> End<'_> {
    // Linux survives no panic. So each one in its log is about its end, also when it fell once more while it ended.
    let mut panics =
        words.iter().enumerate().filter_map(|(at, word)| Some((&words[..at], word.text.strip_prefix(PANIC)?)));
    if let Some(how) = panics.find_map(|(before, end)| hardware(before, end)) {
        return End::Hardware(how);
    }
    match words.iter().rfind(|word| [PANIC, OOPS].iter().any(|begin| word.text.starts_with(begin))) {
        None => End::Unclear("its log has no line of its end"),
        Some(last) if last.text.ends_with(NMI) || last.text.contains(CONTROLLER) => {
            End::Unclear("it ended for an NMI, which can be a person's order or an error of the hardware")
        }
        Some(_) => End::Other,
    }
}

/// Which error of the hardware a panic is about, when it is about one. `before` is the log up to it.
fn hardware<'a>(before: &[Word], end: &'a str) -> Option<&'a str> {
    let nmis = [BUS, UNKNOWN, SURVIVED];
    let newest = || before.iter().rev().find_map(|word| nmis.into_iter().find(|begin| word.text.starts_with(begin)));
    if end == NMI && newest() == Some(BUS) {
        return Some("PCI system error (SERR)");
    }
    (end.contains(CHECK) || ENDS.iter().any(|begin| end.starts_with(begin))).then_some(end)
}

#[cfg(test)]
mod tests {
    use super::*;

    use raise_dead::made_up::{BEGINS, BUILD, SMALL, SMALL_AT, TOLD, pages};

    #[test]
    fn each_processor_that_ends_it_for_a_machine_check_is_counted() {
        let (pages, places) = (pages(), Places { build: BUILD.into(), at: [BEGINS, SMALL + 4] });
        assert_eq!(checks(&pages, TOLD, &places), Ok(0));
        for count in [1, 2, u32::MAX] {
            pages.write(SMALL_AT + 4, &count.to_ne_bytes());
            assert_eq!(checks(&pages, TOLD, &places), Ok(count));
        }
        let other = Places { at: [BEGINS + 4096, SMALL + 4], ..places };
        assert!(checks(&pages, TOLD, &other).expect_err("another start").contains("another start"));
    }

    fn said(lines: &[&str]) -> Vec<Word> {
        lines.iter().map(|text| Word { at: 1, text: (*text).into() }).collect()
    }

    /// The lines are those of the format strings of Linux 7.0. No server of ours wrote them.
    #[test]
    fn the_words_of_the_hardware_are_known() {
        for words in [
            "GHES: Fatal hardware error",
            "NMI IOCK error: Not continuing",
            "UE memory read error on DIMM_A1 (channel:0 slot:0 page:0x1234 offset:0x0 grain:64)",
            "EDAC MC: UE instance: 0 block 0 count: 1 'L2'",
            "EDAC: PCI Parity Error",
            "Memory failure on page 1234",
            // The ends of a machine check, each with its count in the dead kernel too.
            "Panicing machine check CPU died",
            "MCA architectural violation!",
            "Fatal machine check",
            "Fatal machine check from unknown source",
            "Timeout: Not all CPUs entered broadcast exception handler",
            "Timeout: Subject CPUs unable to finish machine check processing",
            "Timeout: Monarch CPU unable to finish machine check processing",
            "Timeout: Monarch CPU did not finish machine check processing",
            "Too many consecutive machine checks while accessing user data",
            "Consecutive machine checks to different user pages",
            "Fatal local machine check",
            "Fatal machine check on current CPU",
            "Local fatal machine check!",
            "Failed kernel mode recovery",
        ] {
            let line = format!("Kernel panic - not syncing: {words}");
            assert_eq!(end(&said(&["one", &line, "CPU: 1 UID: 0 PID: 0 Comm: swapper/1"])), End::Hardware(words));
        }
    }

    #[test]
    fn an_nmi_can_be_an_order_or_an_error() {
        let panic = "Kernel panic - not syncing: NMI: Not continuing";
        let bus = "NMI: PCI system error (SERR) for reason a1 on CPU 0.";
        let unknown = "Uhhuh. NMI received for unknown reason 20 on CPU 0.";
        assert_eq!(end(&said(&[bus, panic])), End::Hardware("PCI system error (SERR)"));
        let hpwdt = "Kernel panic - not syncing: 02: An NMI occurred. Depending on your system the reason for the NMI";
        for lines in [&[unknown, panic][..], &[hpwdt]] {
            assert!(matches!(end(&said(lines)), End::Unclear(why) if why.contains("a person's order")), "{lines:?}");
        }
        // Linux went on after that one, and ended for something else.
        assert_eq!(end(&said(&[bus, "Kernel panic - not syncing: sysrq triggered crash"])), End::Other);
    }

    /// Our installer has Linux end at an Oops, and then it starts the second one before it writes a line of a panic
    /// (oops_end in arch/x86/kernel/dumpstack.c). These are the lines of our own rounds of 26 December.
    #[test]
    fn an_oops_is_an_end_that_is_known() {
        let null = "BUG: kernel NULL pointer dereference, address: 0000000000000000";
        let oops = "Oops: Oops: 0002 [#1] SMP NOPTI";
        let full =
            "BUG: TASK stack guard page was hit at ffffc9002121ff98 (stack is ffffc90021220000..ffffc90021224000)";
        for lines in [[null, oops, "CPU: 1"], [full, "Oops: stack guard page: 0000 [#1] SMP NOPTI", "CPU: 1"]] {
            assert_eq!(end(&said(&lines)), End::Other, "{lines:?}");
        }
        // It went on after that one, and ended for the hardware or for an NMI later. Or it fell once more while it ended.
        let (nmi, check) = (
            "Kernel panic - not syncing: NMI: Not continuing",
            "Kernel panic - not syncing: Fatal local machine check",
        );
        assert!(matches!(end(&said(&[oops, nmi])), End::Unclear(_)));
        for lines in [[oops, check], [check, oops]] {
            assert_eq!(end(&said(&lines)), End::Hardware("Fatal local machine check"), "{lines:?}");
        }
    }

    /// The words are those of mce_panic in Linux 7.0. They say it too when the count cannot be read.
    #[test]
    fn what_cannot_be_read_ends_no_machine() {
        let other = || Ok(said(&["Oops: Oops: 0002 [#1] SMP NOPTI"]));
        let check = || Ok(said(&["Kernel panic - not syncing: Fatal machine check from unknown source"]));
        assert_eq!(judge(Ok(0), other()), Ok(None));
        for words in [other(), check(), Err("no log".into())] {
            let why = judge(Ok(1), words).expect_err("a machine check");
            assert_eq!(why, "an error of the hardware ended the dead Linux (machine check)");
        }
        let why = judge(Err("no count".into()), check()).expect_err("its own words");
        assert_eq!(why, "an error of the hardware ended the dead Linux (Fatal machine check from unknown source)");
        let begins = "what ended the dead Linux is not known: ";
        let no_count = "its count of machine checks cannot be read: no count";
        let no_log = "its log cannot be read: no log";
        for (count, words, why) in [
            (Err("no count".into()), other(), no_count.to_owned()),
            (Ok(0), Err("no log".into()), no_log.to_owned()),
            (Err("no count".into()), Err("no log".into()), format!("{no_log}; {no_count}")),
        ] {
            assert_eq!(judge(count, words), Ok(Some(format!("{begins}{why}"))));
        }
    }

    #[test]
    fn an_error_on_the_bus_that_it_survived_is_not_its_end() {
        let panic = "Kernel panic - not syncing: NMI: Not continuing";
        let bus = "NMI: PCI system error (SERR) for reason a1 on CPU 0.";
        let on = "Dazed and confused, but trying to continue";
        let unknown = "Uhhuh. NMI received for unknown reason 20 on CPU 0.";
        // The last line but one can be missing: Linux writes only some of them when there are many.
        for lines in [&[bus, on, unknown, panic][..], &[bus, unknown, panic], &[bus, on, "eth0: link is up", panic]] {
            assert!(matches!(end(&said(lines)), End::Unclear(_)), "{lines:?}");
        }
        assert_eq!(end(&said(&[unknown, on, bus, panic])), End::Hardware("PCI system error (SERR)"));
    }

    #[test]
    fn an_error_that_did_not_end_it_is_no_reason() {
        let survived = "mce: [Hardware Error]: Machine check events logged";
        let firmware = "{1}[Hardware Error]: Hardware error from APEI Generic Hardware Error Source: 0";
        let panic = "Kernel panic - not syncing: Fatal exception in interrupt";
        assert_eq!(end(&said(&[survived, firmware, panic])), End::Other);
        for lines in [&[survived, firmware][..], &[]] {
            assert_eq!(end(&said(lines)), End::Unclear("its log has no line of its end"));
        }
    }
}
