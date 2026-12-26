//! Whether every processor of the dead kernel has stopped, on a server without virtax's module. Linux counts that itself
//! in its crash path (nmi_shootdown_cpus in arch/x86/kernel/reboot.c): before the stop it writes down how many processors
//! have to answer, and each takes itself off that number when it stands still for good. A number that is not 0 when this
//! Linux looks is a processor that may still write. The module's own answers say more: which one it is, and when.

use std::fmt;

use raise_dead::{Dead, Memory};

/// The variables of the kernel that are needed, and the beginning of its code, which tells one start from another.
pub const NAMES: [&str; 4] = ["_stext", "crash_ipi_issued", "waiting_for_crash_ipi", "__num_online_cpus"];

/// Where variables of a kernel are: `<build id> <address of each of the names>`
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Places<const COUNT: usize = { NAMES.len() }> {
    pub build: String,
    pub at: [u64; COUNT],
}

impl<const COUNT: usize> Places<COUNT> {
    pub fn read(text: &str, names: [&str; COUNT]) -> Result<Self, String> {
        let wrong = || format!("these are not a build and the places of {}: {text}", names.join(", "));
        let (build, places) = text.trim().split_once(' ').ok_or_else(wrong)?;
        let hex = |word: &str| word.strip_prefix("0x").and_then(|word| u64::from_str_radix(word, 16).ok());
        let at: Option<Vec<u64>> = places.split(' ').map(hex).collect();
        let at = at.and_then(|at| at.try_into().ok()).ok_or_else(wrong)?;
        Ok(Self { build: build.into(), at })
    }
}

impl<const COUNT: usize> fmt::Display for Places<COUNT> {
    fn fmt(&self, to: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(to, "{}", self.build)?;
        self.at.iter().try_for_each(|at| write!(to, " {at:#x}"))
    }
}

/// How many processors the dead kernel had, when all of them have stopped. `told` is what it left for its readers.
pub fn judge<M: Memory>(memory: M, told: &str, places: &Places) -> Result<usize, String> {
    let [beginning, asked, left, online] = places.at;
    let dead = Dead::new(memory, told, &places.build, beginning)?;
    if dead.u32(asked)? != 1 {
        return Err("the dead kernel never told its processors to stop".into());
    }
    match (dead.u32(left)?, dead.u32(online)?) {
        (_, 0) => Err("the dead kernel had no processor, which cannot be".into()),
        (0, online) => Ok(online as usize),
        (left, online) if left < online => Err(format!("{left} of {online} processors did not answer the stop")),
        (left, online) => {
            Err(format!("{left} answers to the stop are missing from {online} processors, which cannot be"))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    use raise_dead::made_up::{BEGINS, BUILD, SMALL, SMALL_AT, TOLD, pages};

    fn places() -> Places {
        Places { build: BUILD.into(), at: [BEGINS, SMALL, SMALL + 4, SMALL + 8] }
    }

    fn judged(asked: u32, left: i32, online: u32) -> Result<usize, String> {
        let pages = pages();
        for (at, value) in [asked, left.cast_unsigned(), online].into_iter().enumerate() {
            pages.write(SMALL_AT + 4 * at as u64, &value.to_ne_bytes());
        }
        judge(&pages, TOLD, &places())
    }

    #[test]
    fn only_a_whole_stop_counts() {
        assert_eq!(judged(1, 0, 4), Ok(4));
        assert_eq!(judged(1, 0, 1), Ok(1));
        for (asked, left, online, reason) in [
            (0, 0, 4, "never told"),
            (1, 1, 4, "1 of 4 processors did not answer the stop"),
            (1, 3, 4, "3 of 4"),
            (1, 4, 4, "cannot be"),
            (1, -1, 4, "cannot be"),
            (1, 0, 0, "no processor"),
        ] {
            let error = judged(asked, left, online).expect_err(reason);
            assert!(error.contains(reason), "{error}");
        }
    }

    #[test]
    fn another_start_says_nothing() {
        let pages = pages();
        pages.write(SMALL_AT, &1u32.to_ne_bytes());
        let mut places = places();
        places.at[0] += 4096;
        assert!(judge(&pages, TOLD, &places).expect_err("another start").contains("another start"));
    }

    #[test]
    fn what_is_written_is_read() {
        let text = places().to_string();
        assert!(text.starts_with("ab 0xffffffff81000000 0x"), "{text}");
        assert_eq!(Places::read(&text, NAMES), Ok(places()));
        for wrong in ["", "ab", "ab 0x1 0x2 0x3", "ab 0x1 0x2 0x3 0x4 0x5", "ab 1 2 3 4"] {
            assert!(Places::read(wrong, NAMES).is_err(), "{wrong}");
        }
    }
}
