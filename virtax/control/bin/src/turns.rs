//! Which machines and servers changed how they run, and how far the cluster
//! had agreed as they did. What a worker said of a machine is of the machine
//! as it was then: it says nothing of one that has been started again since,
//! or of a server that took the place of another under its name.

use std::collections::{BTreeSet, VecDeque};
use std::sync::{Mutex, MutexGuard, PoisonError};

use virtax_cluster::proto::{Member, Placed as Machine};
use virtax_cluster::state::{Machines, Members, Rows, Since, Wrote};
use virtax_machine::proto::Shape;

/// How many turns are kept. A word is asked about for as long as it is young,
/// so few of them are ever looked at.
const KEPT: usize = 10_000;

#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
enum Of {
    Machine(String),
    Server(String),
}

#[derive(Debug, Default)]
struct Kept {
    turns: VecDeque<(u64, Of)>,
    /// From where on every turn is known here; none before the first step.
    from: Option<u64>,
    upto: u64,
}

/// The turns that this control node saw, in the order they were agreed.
#[derive(Debug, Default)]
pub struct Turns(Mutex<Kept>);

/// What took a turn in a stretch of what was agreed.
#[derive(Debug, Default, PartialEq)]
pub struct Turned(BTreeSet<Of>);

impl Turned {
    pub fn has_machine(&self, id: &str) -> bool {
        self.0.contains(&Of::Machine(id.to_owned()))
    }

    pub fn has_server(&self, name: &str) -> bool {
        self.0.contains(&Of::Server(name.to_owned()))
    }
}

impl Turns {
    /// Nothing is known of what was agreed before `at`.
    pub fn begin(&self, at: u64) {
        *self.lock() = Kept {
            from: Some(at),
            upto: at,
            ..Kept::default()
        };
    }

    /// Takes in what was agreed up to `at`, which touched what `since` says,
    /// change by change: a machine that was stopped and started again runs as
    /// it did before, and took two turns. Without that it begins anew.
    pub fn step(&self, at: u64, since: Option<&Since>) {
        let Some(turned) = since.and_then(turned) else {
            return self.begin(at);
        };
        let mut kept = self.lock();
        kept.turns.extend(turned.into_iter().map(|of| (at, of)));
        let over = kept.turns.len().saturating_sub(KEPT);
        let dropped = kept.turns.drain(..over).next_back();
        if let Some((last, _)) = dropped {
            kept.from = Some(last);
        }
        kept.upto = at;
    }

    /// What took a turn after `after`, as far as `upto` at least; none when
    /// not every turn between the two is known here.
    pub fn between(&self, after: u64, upto: u64) -> Option<Turned> {
        let kept = self.lock();
        if kept.from.is_none_or(|from| after < from) || kept.upto < upto {
            return None;
        }
        let start = kept.turns.partition_point(|(at, _)| *at <= after);
        let turned = kept.turns.range(start..).map(|(_, of)| of.clone());
        Some(Turned(turned.collect()))
    }

    /// How far every turn is known here.
    pub fn upto(&self) -> u64 {
        self.lock().upto
    }

    fn lock(&self) -> MutexGuard<'_, Kept> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// What took a turn in the changes of `since`; none when one of them took all
/// machines or all servers in anew.
fn turned(since: &Since) -> Option<BTreeSet<Of>> {
    let mut turned = BTreeSet::new();
    for piece in since.pieces() {
        match piece.of::<Machines>() {
            None => {}
            Some(Rows::Whole) => return None,
            Some(Rows::Changed(rows)) => {
                let of = rows.iter().filter(|(_, wrote)| differs(wrote, runs));
                turned.extend(of.map(|(id, _)| Of::Machine(id.clone())));
            }
        }
        match piece.of::<Members>() {
            None => {}
            Some(Rows::Whole) => return None,
            Some(Rows::Changed(rows)) => {
                let of = rows.iter().filter(|(_, wrote)| differs(wrote, stands));
                turned.extend(of.map(|(name, _)| Of::Server(name.clone())));
            }
        }
    }
    Some(turned)
}

/// Whether what `part` reads of a row is not what it was. A row that is new or
/// gone differs.
fn differs<R, P: PartialEq>(wrote: &Wrote<R>, part: impl Fn(&R) -> P) -> bool {
    let [before, after] = [&wrote.before, &wrote.after].map(|row| row.as_ref());
    before.map(|row| part(&row.row)) != after.map(|row| part(&row.row))
}

/// Where and how a machine runs, whether it is still on its way there, and
/// what it is made of: a disk or a network that is plugged in has to be written
/// down too before the machine would go on with it.
fn runs(machine: &Machine) -> (Option<String>, i32, bool, Option<Shape>) {
    let coming = machine.arriving.is_some();
    let shape = machine.shape.clone();
    (machine.on.clone(), machine.phase, coming, shape)
}

/// Which server a member is, and whether it takes part. What it has free
/// changes all the time and is left out.
fn stands(member: &Member) -> (Option<virtax_cluster::proto::Learner>, i32, i32) {
    (member.node.clone(), member.membership, member.health)
}

#[cfg(test)]
pub(crate) mod tests;
