//! Which rules the cluster applies changes by, and how far they can be
//! raised: the spec's upgrade.

use crate::proto::{self, Applies};
use crate::state::{ControlApplies, ControlBuilds, Members, State, member_name};

/// A node that holds a raise back, with what its build applies when it has
/// said; one that is down has not.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Waiting {
    pub node: String,
    pub applies: Option<Applies>,
}

/// A raise some node's build is ready for and others hold back.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Raise {
    pub to: u32,
    pub waits_for: Vec<Waiting>,
}

/// Whether `state` is a new cluster's, before the change that raises it to
/// the newest rules its first leader's build applies: it names no rules, as
/// no state a build of numbered rules keeps does. Nothing but that raise is
/// agreed while it is.
pub fn founding(state: &crate::state::State) -> bool {
    state.rules() == 0
}

/// The rules of a rescue are a flag beside the number of virtax's own rules,
/// so that virtax's number goes on by itself.
const WITH_RESCUE: u32 = 1 << 31;
pub const RESCUE: u32 = WITH_RESCUE | NINTH;

/// The number of virtax's own rules in `rules`, and whether those of a
/// rescue are with them.
fn apart(rules: u32) -> (u32, bool) {
    (rules & !WITH_RESCUE, rules & WITH_RESCUE != 0)
}

/// Whether every rule of `fewer` holds at `rules` too. As plain numbers they
/// cannot be compared: the flag alone is higher than each number of virtax.
pub(crate) fn hold(rules: u32, fewer: u32) -> bool {
    let (base, rescue) = apart(rules);
    let (least, needs_rescue) = apart(fewer);
    base >= least && (rescue || !needs_rescue)
}

/// The newest rules that hold at both.
fn common(one: u32, other: u32) -> u32 {
    let base = apart(one).0.min(apart(other).0);
    match hold(one, RESCUE) && hold(other, RESCUE) {
        true => base | WITH_RESCUE,
        false => base,
    }
}

/// Whether a raise from `agreed` to `to` takes no rule away and adds one.
pub(crate) fn newer(to: u32, agreed: u32) -> bool {
    to != agreed && hold(to, agreed)
}

/// Whether `state` applies changes by the fifth rules or newer: the one
/// question every part of the fifth rules asks ([`fifth`]).
pub fn fifth(state: &crate::state::State) -> bool {
    fifth_number(crate::rules_of(state))
}

/// [`fifth`] for a number of rules that no state taken in holds yet (a
/// log's, a header's, a rest's not taken in), 0 read as the first rules.
pub fn fifth_number(rules: u32) -> bool {
    hold(rules, fifth::RULES)
}

/// The number of the sixth rules: the cluster's id, its license, and the
/// size of every node.
pub const SIXTH: u32 = 6;

/// Whether `state` applies changes by the sixth rules or newer: the cluster
/// keeps its id, its license and the sizes of its control and ingress nodes
/// only from them on.
pub fn sixth(state: &crate::state::State) -> bool {
    sixth_number(crate::rules_of(state))
}

/// [`sixth`] for a number of rules that no state holds yet (a log made for
/// those rules).
pub fn sixth_number(rules: u32) -> bool {
    hold(rules, SIXTH)
}

/// The number of the seventh rules: networks connected to a fabric, a
/// worker's endpoint, and addresses that are one net's within a scope.
pub const SEVENTH: u32 = 7;

/// Whether `state` applies changes by the seventh rules or newer.
pub fn seventh(state: &crate::state::State) -> bool {
    seventh_number(crate::rules_of(state))
}

/// [`seventh`] for a number of rules that no state holds yet.
pub fn seventh_number(rules: u32) -> bool {
    hold(rules, SEVENTH)
}

/// The number of the eighth rules: hosts of more than one architecture, what
/// a node's host has and what a machine needs of a worker. It is the gate
/// for what else must wait for one raise before the rules are released:
/// whatever joins it asks [`eighth`] as these do, and says so here.
pub const EIGHTH: u32 = 8;

/// Whether `state` applies changes by the eighth rules or newer: only then
/// does the cluster keep what a node's host has, what a machine needs, and
/// a disk's architecture, and place a machine only on a worker that covers
/// it.
pub fn eighth(state: &crate::state::State) -> bool {
    eighth_number(crate::rules_of(state))
}

/// [`eighth`] for a number of rules that no state holds yet.
pub fn eighth_number(rules: u32) -> bool {
    hold(rules, EIGHTH)
}

/// The number of the ninth rules: a disk or a point pinned, kept whole on
/// every worker of its architecture.
pub const NINTH: u32 = 9;

/// Whether `state` applies changes by the ninth rules or newer: only then
/// can a disk or a point be pinned.
pub fn ninth(state: &crate::state::State) -> bool {
    ninth_number(crate::rules_of(state))
}

/// [`ninth`] for a number of rules that no state holds yet.
pub fn ninth_number(rules: u32) -> bool {
    hold(rules, NINTH)
}

/// A build without the rules of a rescue stops at the raise to them, also when
/// it arrives in a snapshot.
pub fn rescue(state: &State) -> bool {
    rescue_number(crate::rules_of(state))
}

pub fn rescue_number(rules: u32) -> bool {
    hold(rules, RESCUE)
}

/// A raise can also name an older rule in a historical log.
pub(crate) fn known_number(rules: u32) -> bool {
    can(
        Some(Applies {
            from: 0,
            ..crate::APPLIES
        }),
        rules,
    )
}

/// Whether a node whose build said `applies` can apply `rules`: one that
/// said nothing cannot.
pub fn can(applies: Option<Applies>, rules: u32) -> bool {
    // The rules of a rescue need the ninth of virtax under them.
    applies.is_some_and(|a| hold(rules, a.from) && hold(a.to, rules))
        && (!apart(rules).1 || hold(rules, RESCUE))
}

/// What every node has said its build applies, by name, as the state has
/// it: each control node that has said its build, and each member, which
/// holds a raise back while it is down as one that has said nothing does.
/// The leader judges a raise by it, and every node judges the raise again by
/// it as it applies it, so that the two can never disagree.
fn said(state: &State) -> Vec<(String, Option<Applies>)> {
    let members = state.table::<Members>().in_order().filter_map(|member| {
        let name = String::from(member_name(member)?);
        let alive = member.health() == proto::Health::Alive;
        Some((name, member.applies.filter(|_| alive)))
    });
    let applies = state.table::<ControlApplies>();
    state
        .table::<ControlBuilds>()
        .in_order()
        .map(|known| {
            (
                known.node.clone(),
                applies.get(&known.node).map(|said| *said.applies()),
            )
        })
        .chain(members)
        .collect()
}

/// What every node has said, with each configured control node that has not
/// said its build yet, as one that has said nothing.
fn said_by_all(state: &State, controls: &[String]) -> Vec<(String, Option<Applies>)> {
    let mut nodes = said(state);
    for name in controls {
        if !nodes.iter().any(|(known, _)| known == name) {
            nodes.push((name.clone(), None));
        }
    }
    nodes
}

/// The newest rules some node's build applies, when they are newer than the
/// agreed ones and some node holds a raise to them back: none when no node
/// applies newer rules, or every node can follow. `controls` are the control
/// nodes the configuration names.
pub fn raise(state: &State, controls: &[String]) -> Option<Raise> {
    let nodes = said_by_all(state, controls);
    let agreed = crate::rules_of(state);
    let to = nodes
        .iter()
        .filter_map(|(_, applies)| applies.map(|applies| applies.to))
        .filter(|to| newer(*to, agreed))
        .max()?;
    let waits_for: Vec<Waiting> = nodes
        .into_iter()
        .filter(|(_, applies)| !can(*applies, to))
        .map(|(node, applies)| Waiting { node, applies })
        .collect();
    (!waits_for.is_empty()).then_some(Raise { to, waits_for })
}

/// The newest rules every node can apply, when they are newer than the
/// agreed ones: what the leader raises the cluster's rules to. It asks what
/// every node applies as the raise's own apply judges it (`all_can`), and
/// more: every control node the configuration names must have said it, so
/// that the leader never proposes a raise the apply would refuse, nor one
/// past a control node that has not said its build yet. Never past what
/// this build applies, whatever the nodes said: a leader does not propose
/// rules it would be held at.
pub fn raisable(state: &State, controls: &[String]) -> Option<u32> {
    let agreed = crate::rules_of(state);
    let nodes = said_by_all(state, controls);
    let newest = nodes
        .iter()
        .map(|(_, applies)| applies.map(|applies| applies.to))
        .reduce(|one, other| Some(common(one?, other?)))??;
    let newest = common(newest, crate::APPLIES.to);
    (newer(newest, agreed)
        && nodes.iter().all(|(_, applies)| can(*applies, newest))
        && all_can(state, newest))
    .then_some(newest)
}

/// Whether every node the state knows can apply `rules`, judged from the
/// state alone, as each node does when it applies a raise and as the leader
/// does before it proposes one.
pub fn all_can(state: &State, rules: u32) -> bool {
    said(state).iter().all(|(_, applies)| can(*applies, rules))
}

pub mod fifth;

#[cfg(test)]
mod tests;
