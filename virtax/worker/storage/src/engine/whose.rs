//! Whether this worker is the one that writes a layer to the pool.

use std::sync::Arc;
use std::sync::atomic::{AtomicU8, Ordering};

const OURS: u8 = 0;
/// Until the cluster has said whose it is.
const IN_DOUBT: u8 = 1;
const ANOTHERS: u8 = 2;
/// Its volume was removed.
const NO_ONES: u8 = 3;

/// Whose one layer is, in one word, so that no look falls between two. The
/// last two are for good.
#[derive(Debug, Clone, Default)]
pub(super) struct Whose(Arc<AtomicU8>);

impl PartialEq for Whose {
    fn eq(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.0, &other.0)
    }
}

impl Eq for Whose {}

impl Whose {
    fn now(&self) -> u8 {
        self.0.load(Ordering::Acquire)
    }

    pub(super) fn is_ours(&self) -> bool {
        self.now() == OURS
    }

    pub(super) fn is_in_doubt(&self) -> bool {
        self.now() == IN_DOUBT
    }

    pub(super) fn is_anothers(&self) -> bool {
        self.now() == ANOTHERS
    }

    pub(super) fn is_gone(&self) -> bool {
        matches!(self.now(), ANOTHERS | NO_ONES)
    }

    pub(super) fn goes_to_another(&self) {
        self.becomes(&[OURS, IN_DOUBT], ANOTHERS);
    }

    pub(super) fn ends(&self) {
        self.becomes(&[OURS, IN_DOUBT], NO_ONES);
    }

    /// Begins the doubt, or ends it for this worker.
    pub(super) fn doubt(&self, doubted: bool) {
        match doubted {
            true => self.becomes(&[OURS], IN_DOUBT),
            false => self.becomes(&[IN_DOUBT], OURS),
        }
    }

    fn becomes(&self, from: &[u8], to: u8) {
        let _ = self
            .0
            .try_update(Ordering::AcqRel, Ordering::Acquire, |now| {
                from.contains(&now).then_some(to)
            });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_layer_that_is_gone_never_comes_back() {
        for deleted in [false, true] {
            let whose = Whose::default();
            assert!(whose.is_ours());
            whose.doubt(true);
            assert!(whose.is_in_doubt() && !whose.is_ours() && !whose.is_gone());
            whose.doubt(false);
            assert!(whose.is_ours());
            whose.doubt(true);
            match deleted {
                true => whose.ends(),
                false => whose.goes_to_another(),
            }
            whose.doubt(true);
            whose.doubt(false);
            whose.goes_to_another();
            whose.ends();
            assert!(whose.is_gone() && !whose.is_ours() && !whose.is_in_doubt());
            assert_eq!(whose.is_anothers(), !deleted, "the first word stays");
        }
    }
}
