//! What the workers say with their usage of the second Linux that takes over
//! when their host's own one crashes: never agreed, never in the log. The
//! leader keeps each worker's last word with the term it came in, as it does
//! with the figures of the fabric; a control node that does not lead asks it.

use std::collections::BTreeMap;
use std::sync::{Mutex, PoisonError};
use std::time::SystemTime;

use crate::fabric::STALE;
use crate::proto::{Protection, ProtectionSeen};

#[derive(Debug, Clone)]
struct Heard {
    term: u64,
    said: SystemTime,
    protection: Protection,
}

#[derive(Debug, Default)]
pub struct SecondLinuxes(Mutex<BTreeMap<String, Heard>>);

impl SecondLinuxes {
    /// Keeps what `worker` said in `term`; one that says nothing has nothing
    /// kept of what it said before.
    pub fn heard(&self, worker: &str, term: u64, said: SystemTime, protection: Option<Protection>) {
        let mut heard = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        match protection {
            Some(protection) => {
                let one = Heard {
                    term,
                    said,
                    protection,
                };
                heard.insert(String::from(worker), one);
            }
            None => {
                heard.remove(worker);
            }
        }
    }

    /// What each worker of the cluster said in `term`, at `now`: nothing of
    /// one that has missed three of its reports or that `alive` does not say
    /// is an alive worker, for "protected" is no word to repeat unasked.
    pub fn seen(
        &self,
        term: u64,
        now: SystemTime,
        alive: impl Fn(&str) -> bool,
    ) -> Vec<ProtectionSeen> {
        let mut heard = self.0.lock().unwrap_or_else(PoisonError::into_inner);
        heard.retain(|worker, one| {
            one.term == term
                && now
                    .duration_since(one.said)
                    .is_ok_and(|since| since < STALE)
                && alive(worker)
        });
        heard
            .iter()
            .map(|(worker, one)| ProtectionSeen {
                node: worker.clone(),
                protection: Some(one.protection.clone()),
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, UNIX_EPOCH};

    fn word(protected: bool) -> Option<Protection> {
        Some(Protection {
            protected,
            why: Vec::new(),
        })
    }

    /// The nodes of which something is said, each with its yes or no.
    fn said(all: &[ProtectionSeen]) -> Vec<(&str, bool)> {
        all.iter()
            .map(|one| {
                let protection = one.protection.as_ref().expect("a word");
                (one.node.as_str(), protection.protected)
            })
            .collect()
    }

    #[test]
    fn the_last_word_of_an_alive_worker_counts_for_three_reports_and_in_one_term() {
        let start = UNIX_EPOCH + Duration::from_secs(1_800_000_000);
        let later = |seconds: u64| start + Duration::from_secs(seconds);
        let all = SecondLinuxes::default();
        all.heard("w-1", 3, start, word(true));
        all.heard("w-2", 3, start, word(true));
        all.heard("w-2", 3, later(10), word(false));
        all.heard("w-3", 2, later(10), word(true));
        all.heard("w-4", 3, later(10), word(true));
        all.heard("w-5", 3, start, word(true));
        all.heard("w-5", 3, later(10), None);
        assert_eq!(
            said(&all.seen(3, later(29), |worker| worker != "w-4")),
            [("w-1", true), ("w-2", false)]
        );
        assert_eq!(
            said(&all.seen(3, later(31), |_| true)),
            [("w-2", false)],
            "w-1 has missed three reports, and w-4 is gone since the look before"
        );
        assert_eq!(said(&all.seen(4, later(31), |_| true)), []);
    }
}
