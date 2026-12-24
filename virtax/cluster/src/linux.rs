// SPDX-License-Identifier: Apache-2.0
//! Which start of a server's Linux runs a strict machine.
//!
//! The rights of an owner belong to the Linux that has the machine in its memory. A worker that starts again on the same
//! Linux says the same number and keeps them. A Linux after a crash says another one, and has to claim the machine.
//!
//! The number is made from the id that the kernel draws when it starts. A second Linux knows the id of the one before
//! it from the order that loaded it, so it can name that Linux truthfully in a claim. A count of the starts on a disk
//! could not be used for that: a Linux that crashes early has not written it. The numbers have no order. Which of two
//! starts is the later one is known from the reports of the worker, and which owner is by the owner number.
use std::sync::OnceLock;

use sha2::{Digest, Sha256};

use crate::proto::{Change, Reported, RunsOn, change::Change as What};
use crate::state::{Linuxes, State};

const BOOT_ID: &str = "/proc/sys/kernel/random/boot_id";

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Start(std::num::NonZeroU64);

impl Start {
    /// The start that this program runs under. None where the kernel does not say it.
    pub fn here() -> Option<Self> {
        static HERE: OnceLock<Option<Start>> = OnceLock::new();
        *HERE.get_or_init(|| {
            let here = std::fs::read_to_string(BOOT_ID)
                .ok()
                .and_then(|id| Self::of(&id));
            if here.is_none() {
                tracing::error!("{BOOT_ID} says no start: strict machines cannot run here");
            }
            here
        })
    }

    /// The start with this id, written as the kernel writes it. For a second Linux: the id of the one that ended.
    pub fn of(boot_id: &str) -> Option<Self> {
        let id = boot_id.trim();
        let as_the_kernel_writes = id.len() == 36
            && id.bytes().enumerate().all(|(at, byte)| match at {
                8 | 13 | 18 | 23 => byte == b'-',
                _ => matches!(byte, b'0'..=b'9' | b'a'..=b'f'),
            });
        let digest = Sha256::digest(id);
        let number = u64::from_le_bytes(digest[..8].try_into().ok()?);
        as_the_kernel_writes
            .then(|| number.try_into().ok())
            .flatten()
            .map(Self)
    }

    pub fn number(self) -> u64 {
        self.0.get()
    }
}

/// What `node` has to have agreed before its own reports in `change`: the start of Linux under the program that makes
/// them. Nothing once the cluster knows it, and nothing from a program that has a later one after it.
pub(crate) fn to_say(state: &State, node: &str, change: &Change) -> Option<Change> {
    if !crate::rules::rescue(state) {
        return None;
    }
    let reports: &[Reported] = match change.change.as_ref()? {
        What::Reported(report) => std::slice::from_ref(report),
        What::ReportedMany(many) => &many.reports,
        _ => return None,
    };
    let incarnation = reports
        .iter()
        .filter(|report| report.by == node)
        .map(|report| report.incarnation)
        .max()
        .filter(|incarnation| *incarnation != 0)?;
    let known = state.table::<Linuxes>().get(&node.to_owned());
    if known.is_some_and(|known| known.incarnation >= incarnation) {
        return None;
    }
    Some(Change {
        change: Some(What::RunsOn(RunsOn {
            node: node.into(),
            incarnation,
            linux: Start::here()?.number(),
        })),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::proto;

    const FIRST: &str = "6a1b0c9e-52f3-4d7a-9f10-3b8c5d2e7a41";

    #[test]
    fn a_start_has_one_number_wherever_its_id_is_read() {
        let start = Start::of(FIRST).unwrap();
        assert_eq!(Start::of(&format!("{FIRST}\n")), Some(start));
        assert_ne!(Start::of(&FIRST.replace('6', "7")), Some(start));
        for wrong in [
            "",
            "6a1b0c9e",
            &FIRST.to_uppercase(),
            &FIRST.replace('-', "0"),
        ] {
            assert_eq!(Start::of(wrong), None, "{wrong:?}");
        }
    }

    #[test]
    fn a_program_says_its_linux_once_and_only_for_its_own_reports() {
        let report = |by: &str, incarnation| Reported {
            by: by.into(),
            incarnation,
            ..Default::default()
        };
        let many = |reports| Change {
            change: Some(What::ReportedMany(proto::ReportedMany { reports })),
        };
        let at = |rules| {
            State::from(proto::State {
                rules,
                ..Default::default()
            })
        };
        let mut state = at(crate::APPLIES.to);
        let change = many(vec![report("there", 9), report("here", 7)]);
        assert_eq!(to_say(&at(9), "here", &change), None, "before the raise");
        let said = to_say(&state, "here", &change).unwrap();
        let Some(What::RunsOn(row)) = said.change else {
            panic!("{said:?}")
        };
        let here = Start::here().unwrap().number();
        assert_eq!(
            (row.node.as_str(), row.incarnation, row.linux),
            ("here", 7, here)
        );
        let Ok(_) = state.put::<Linuxes>(row);
        for (change, why) in [
            (change, "known"),
            (many(vec![report("here", 6)]), "an ended program"),
            (many(vec![report("there", 9)]), "sent on for another"),
        ] {
            assert_eq!(to_say(&state, "here", &change), None, "{why}");
        }
        assert!(to_say(&state, "here", &many(vec![report("here", 8)])).is_some());
    }
}
