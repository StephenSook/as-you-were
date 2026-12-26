//! Whether an error of the hardware ended the Linux that died. The state of a processor or a piece of memory can be damaged
//! then, and so can a machine or the kept table of connections, without anybody seeing it. So none goes on: machines start
//! again from their disks, and connections are lost.
//!
//! A machine check has a count of its own in the dead kernel. The other ways in which Linux ends for the hardware have
//! only their words in its log. What is no error for Linux is none here either.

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
    if count? > 0 {
        return ended("machine check");
    }
    let why = match words.as_deref().map(end) {
        Ok(End::Hardware(how)) => return ended(how),
        Ok(End::Unclear(why)) => why.into(),
        Ok(End::Other) => return Ok(None),
        Err(error) => format!("its log cannot be read: {error}"),
    };
    Ok(Some(format!("what ended the dead Linux is not known: {why}")))
}

const PANIC: &str = "Kernel panic - not syncing: ";
/// How a panic for the hardware begins, in Linux 7.0.
const ENDS: [&str; 5] = [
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
/// An error on the bus ends it with the same words as an NMI that nobody knows. The line before says which it was
/// (arch/x86/kernel/nmi.c).
const NMI: &str = "NMI: Not continuing";
const BUS: &str = "NMI: PCI system error (SERR)";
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
    let Some(at) = words.iter().rposition(|word| word.text.starts_with(PANIC)) else {
        return End::Unclear("its log has no line of a panic");
    };
    let end = &words[at].text[PANIC.len()..];
    let bus = || words[..at].iter().any(|word| word.text.starts_with(BUS));
    match end {
        _ if ENDS.iter().any(|begin| end.starts_with(begin)) => End::Hardware(end),
        NMI if bus() => End::Hardware("PCI system error (SERR)"),
        _ if end == NMI || end.contains(CONTROLLER) => {
            End::Unclear("it ended for an NMI, which can be a person's order or an error of the hardware")
        }
        _ => End::Other,
    }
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

    #[test]
    fn an_error_that_did_not_end_it_is_no_reason() {
        let survived = "mce: [Hardware Error]: Machine check events logged";
        let firmware = "{1}[Hardware Error]: Hardware error from APEI Generic Hardware Error Source: 0";
        let panic = "Kernel panic - not syncing: Fatal exception in interrupt";
        assert_eq!(end(&said(&[survived, firmware, panic])), End::Other);
        for lines in [&[survived, firmware][..], &[]] {
            assert_eq!(end(&said(lines)), End::Unclear("its log has no line of a panic"));
        }
    }
}
