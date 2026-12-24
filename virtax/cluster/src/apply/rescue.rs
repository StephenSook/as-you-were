// SPDX-License-Identifier: Apache-2.0
//! The agreed record of a strict takeover. A reservation alone never opens a disk.
use prost::Message;
use sha2::{Digest, Sha256};

use super::{
    Answer, Applied, Change, MachineDisk, Machines, Phase, Points, Refusal, Reported, State,
    change_machine, disk_layer, machine_at, machine_of, malformed, model, place, proto, switch,
    volume, volumes_with, worker_at,
};
use crate::state::Linuxes;

pub(super) fn strict(by: &model::Described) -> bool {
    by.labels
        .as_ref()
        .and_then(|l| l.labels.get("recovery"))
        .is_some_and(|v| v == "strict")
}

pub(crate) const UPGRADE: &str =
    "upgrade every node and wait for the rescue rules before using recovery=strict";

pub(crate) fn needs_key(change: &proto::Change) -> bool {
    match &change.change {
        Some(Change::CreateMachine(c)) => c.described.as_ref().is_some_and(strict),
        Some(Change::UpdateMachine(c)) => c.described.as_ref().is_some_and(strict),
        Some(Change::ReserveRescue(_) | Change::TakeOverMachine(_) | Change::FinishRescue(_)) => {
            true
        }
        Some(Change::Health(h)) => h.found() == proto::Found::Crashed,
        _ => false,
    }
}

fn refused(machine: &str, why: &str) -> Refusal {
    proto::NotSwitched {
        machine: machine.into(),
        why: why.into(),
    }
    .into()
}

fn recovery(machine: &proto::Placed) -> Result<&proto::Recovery, Refusal> {
    machine
        .recovery
        .as_ref()
        .ok_or_else(|| refused(&machine.id, "recovery=strict is required"))
}

/// Whether another Linux of the same server has claimed a machine of this one.
/// It has ended then, and a word of it that comes late says nothing any more.
fn followed(state: &State, node: &str, linux: u64) -> bool {
    let after =
        |c: &proto::ReserveRescue| c.to == node && c.previous_boot == linux && c.boot != linux;
    state.derived().strict_machines != 0
        && state
            .table::<Machines>()
            .in_order()
            .filter_map(|m| m.recovery.as_ref()?.reservation.as_ref())
            .any(after)
}

/// A program that has ended does not take the place of the one after it.
pub(super) fn runs_on(state: &mut State, said: proto::RunsOn) -> Applied {
    worker_at(state, &said.node)?;
    if said.incarnation == 0 || said.linux == 0 {
        return Err(malformed("the program and the Linux under it"));
    }
    let known = state.table::<Linuxes>().get(&said.node);
    if known.is_none_or(|known| known.incarnation < said.incarnation)
        && !followed(state, &said.node, said.linux)
    {
        let Ok(_) = state.put::<Linuxes>(said);
    }
    super::noted()
}

// The local second Linux can claim before a worker on it has said anything.
fn destination_boot(state: &State, claim: &proto::ReserveRescue) -> Result<(), Refusal> {
    let seen = state.table::<Linuxes>().now(&claim.to);
    if claim.from != claim.to && seen != Some(claim.boot) {
        return Err(refused(
            &claim.machine,
            "destination boot changed or has not reported",
        ));
    }
    Ok(())
}

/// A claim ends when its server says another Linux than the one that claimed.
/// One that has said nothing since the claim may go on, as at the claim.
fn still_claimed(
    state: &State,
    r: &proto::Recovery,
    grant: &proto::ReserveRescue,
) -> Result<(), Refusal> {
    let now = state.table::<Linuxes>().now(&grant.to).unwrap_or(0);
    if now != grant.boot && now != r.said {
        return Err(refused(
            &grant.machine,
            "the destination has started another Linux since the claim",
        ));
    }
    Ok(())
}

/// The Linux that runs the machine is its owner until it says that the machine
/// no longer runs. Then nothing of that run may come back, and the next one
/// gets a new owner number, on whichever server and Linux it starts.
pub(super) fn owner_said(
    state: &mut State,
    t: &proto::Transition,
    by: &str,
    incarnation: u64,
) -> Result<(), Refusal> {
    if state.derived().strict_machines == 0 {
        return Ok(());
    }
    let Some(r) = machine_of(state, &t.machine).and_then(|m| m.recovery.as_ref()) else {
        return Ok(());
    };
    let (epoch, boot) = match t.to() {
        Phase::Running | Phase::Paused if r.boot == 0 => {
            let linux = state.table::<Linuxes>().under(by, incarnation);
            (Some(r.epoch), linux.unwrap_or(0))
        }
        Phase::Stopped | Phase::Hibernated if r.boot != 0 => (r.epoch.checked_add(1), 0),
        _ => return Ok(()),
    };
    let epoch = epoch.ok_or_else(|| refused(&t.machine, "owner number exhausted"))?;
    change_machine(state, &t.machine, |m| {
        if let Some(r) = &mut m.recovery {
            (r.epoch, r.boot) = (epoch, boot);
        }
    })
}

/// A wish that its server had not carried out yet, such as a stop, goes along: the next owner carries it out.
fn eligible(state: &State, m: &proto::Placed, from: &str, to: &str) -> Result<(), Refusal> {
    if m.on.as_deref() != Some(from)
        || !matches!(m.phase(), Phase::Running | Phase::Paused)
        || m.moving.is_some()
        || m.arriving.is_some()
        || m.from.is_some()
    {
        return Err(refused(&m.id, "source placement, phase or move changed"));
    }
    let member = worker_at(state, to)?;
    if !place::takes_machines(member) {
        return Err(refused(&m.id, "destination does not take machines"));
    }
    // The local door already has this machine's allocation.
    if from != to {
        place::check(state, to, place::Need::of_machine(state, m))?;
    }
    Ok(())
}

/// Whether the Linux that has this number runs on, as far as the cluster knows.
/// One that claimed the machine and has said nothing since counts too, until
/// its server says another one.
fn lives(state: &State, r: &proto::Recovery, node: &str, boot: u64) -> bool {
    let now = state.table::<Linuxes>().now(node).unwrap_or(0);
    let claims = |c: &proto::ReserveRescue| c.to == node && c.boot == boot;
    let silent = now == r.said && r.reservation.as_ref().is_some_and(claims);
    worker_at(state, node).is_ok_and(|w| w.health() == proto::Health::Alive)
        && (now == boot || silent)
}

/// A stop ends a rescue that did not come to its end. The machine is stopped
/// under a new owner number, so nothing of the rescue can go on, and it starts
/// from its disks. That is right only if it runs nowhere.
pub(super) fn give_up(state: &mut State, id: &str) -> Option<Applied> {
    let m = machine_of(state, id)?;
    let r = m.recovery.as_ref().filter(|r| r.restore_required)?;
    let grant = r.reservation.as_ref()?;
    if lives(state, r, &grant.from, grant.previous_boot) {
        return Some(Err(refused(id, "the server that had the machine is alive")));
    }
    if r.takeover_digest.is_some() && lives(state, r, &grant.to, grant.boot) {
        return Some(Err(refused(
            id,
            "the server that takes the machine over is alive and may run it",
        )));
    }
    let Some(epoch) = r.epoch.checked_add(1) else {
        return Some(Err(refused(id, "owner number exhausted")));
    };
    let ended = change_machine(state, id, |m| {
        m.set_wanted(Phase::Stopped);
        if let Some(r) = &mut m.recovery {
            (r.epoch, r.boot) = (epoch, 0);
            (r.reservation, r.takeover_digest) = (None, None);
            r.restore_required = false;
        }
    });
    let stopped = proto::Transition {
        machine: id.into(),
        on: String::new(),
        to: Phase::Stopped as i32,
    };
    Some(ended.and_then(|()| super::transitioned(state, stopped)))
}

/// Whose a machine is that a server has in its memory, as the cluster agreed.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Whose {
    /// Not a strict machine: no vote decides on it, and this says nothing.
    Ordinary,
    /// It belongs to the Linux that asks, which may let it run.
    Ours,
    /// This server has it now. What the asker has must not run any more.
    Anothers(String),
    /// It was stopped, given up or removed. What the asker has must not run
    /// any more either.
    Over,
    /// It stands still until this changes. Why.
    NotDecided(&'static str),
}

/// Both doors are to ask this and nothing else before a strict machine runs: the
/// second Linux of the server that had it, and the neighbour that took it over.
/// `linux` is the start of Linux on `node` that asks. The answer is as new as
/// `state` is, so the asker has to follow the cluster.
pub fn whose(state: &State, id: &str, node: &str, linux: u64, epoch: u64) -> Whose {
    let Some(m) = machine_of(state, id) else {
        return Whose::Over;
    };
    let Some(r) = &m.recovery else {
        return Whose::Ordinary;
    };
    let runs = matches!(m.phase(), Phase::Running | Phase::Paused);
    match &m.on {
        _ if r.restore_required && r.takeover_digest.is_none() => {
            Whose::NotDecided("a rescue of it was begun, and its vote has not ended")
        }
        _ if r.boot == 0 && !runs => Whose::Over,
        Some(on) if on != node => Whose::Anothers(on.clone()),
        // An asker that does not know its own Linux has the number 0, and so has a record that names none.
        Some(_) if r.boot != linux || linux == 0 => Whose::NotDecided(
            "the Linux of this server that had it has ended, and no vote gave it to this one",
        ),
        Some(_) if r.epoch != epoch => {
            // The asker holds a copy of an owner number that a rescue has moved past: its run is over.
            Whose::Over
        }
        Some(_) if r.restore_required => {
            Whose::NotDecided("this server won it, and has not said yet that it opened its disks")
        }
        Some(_) => Whose::Ours,
        None => Whose::NotDecided("the cluster's record names no server for it"),
    }
}

// Claim (Back as well): compare with the latest reservation, even if its
// writer stopped before Start. Replacing it invalidates both later commands.
pub(super) fn reserve(state: &mut State, c: proto::ReserveRescue) -> Applied {
    let m = machine_at(state, &c.machine)?;
    let r = recovery(m)?;
    if r.reservation.as_ref() == Some(&c) {
        return Ok(Answer::of(m));
    }
    if c.operation.is_empty()
        || r.reservation
            .as_ref()
            .is_some_and(|last| last.operation == c.operation)
        || r.epoch != c.expected_epoch
        || c.boot == 0
        || r.boot == 0
        || r.boot != c.previous_boot
        || (c.from == c.to && c.boot == r.boot && !r.restore_required)
    {
        return Err(refused(
            &m.id,
            "stale or competing rescue operation, epoch or boot",
        ));
    }
    eligible(state, m, &c.from, &c.to)?;
    destination_boot(state, &c)?;
    if c.from != c.to && lives(state, r, &c.from, r.boot) {
        return Err(refused(&m.id, "the server that has the machine is alive"));
    }
    let epoch = r
        .epoch
        .checked_add(1)
        .ok_or_else(|| refused(&m.id, "owner number exhausted"))?;
    let id = c.machine.clone();
    let said = state.table::<Linuxes>().now(&c.to).unwrap_or(0);
    change_machine(state, &id, |m| {
        if let Some(r) = &mut m.recovery {
            r.epoch = epoch;
            r.said = said;
            r.reservation = Some(c);
            r.takeover_digest = None;
            r.restore_required = true;
        }
        Answer::of(&*m)
    })
}

fn reservation<'a>(
    m: &'a proto::Placed,
    op: &str,
    epoch: u64,
    boot: u64,
) -> Result<&'a proto::ReserveRescue, Refusal> {
    let r = recovery(m)?;
    r.reservation
        .as_ref()
        .filter(|v| v.operation == op && r.epoch == epoch && v.boot == boot)
        .ok_or_else(|| refused(&m.id, "wrong rescue operation, epoch or boot"))
}

// Restore and PutDisk: record the chosen disks together after the drained floor.
pub(super) fn take_over(state: &mut State, c: proto::TakeOverMachine) -> Applied {
    let m = machine_at(state, &c.machine)?;
    let r = recovery(m)?;
    let grant = reservation(m, &c.operation, c.epoch, c.boot)?;
    let digest = Sha256::digest(c.encode_to_vec()).to_vec();
    if r.takeover_digest.as_ref() == Some(&digest) {
        return Ok(Answer::of(m));
    }
    if !r.restore_required || r.takeover_digest.is_some() || c.fenced != r.epoch || c.save < r.save
    {
        return Err(refused(
            &m.id,
            "missing fence, old save or different takeover",
        ));
    }
    eligible(state, m, &grant.from, &grant.to)?;
    still_claimed(state, r, grant)?;
    let carry = proto::Switch {
        machine: m.id.clone(),
        from: grant.from.clone(),
        to: grant.to.clone(),
        volumes: c.volumes.clone(),
        ..Default::default()
    };
    switch::disks_expected(state, m, &carry).map_err(|why| refused(&m.id, why))?;
    for disk in &carry.volumes {
        if volume(state, &disk.volume)
            .and_then(|v| v.held.as_ref())
            .is_some_and(|holder| holder != &carry.from)
            || state.segments().on_layer(&disk_layer(&disk.live)).any(
                |(_, s)| !matches!(&s.r#use, Some(proto::segment::Use::Held(h)) if h.by == carry.from),
            )
        {
            return Err(refused(&m.id, "live layer has another holder"));
        }
    }
    let answer = change_machine(state, &carry.machine, |m| {
        m.on = Some(carry.to.clone());
        m.waiting = None;
        m.called_off = None;
        if let Some(r) = &mut m.recovery {
            r.boot = c.boot;
            r.save = c.save;
            r.takeover_digest = Some(digest);
        }
        Answer::of(&*m)
    })?;
    switch::carry(state, &carry);
    super::forget_regions(state, &carry.machine);
    super::settle_drains(state);
    Ok(answer)
}

// Start and Open: record the receiver check at disk open after acceptance.
pub(super) fn finish(state: &mut State, c: proto::FinishRescue) -> Applied {
    let m = machine_at(state, &c.machine)?;
    let grant = reservation(m, &c.operation, c.epoch, c.boot)?;
    let r = recovery(m)?;
    if c.opened != r.epoch || r.takeover_digest.is_none() || m.on.as_ref() != Some(&grant.to) {
        return Err(refused(&m.id, "missing takeover or stale disk open"));
    }
    if !r.restore_required {
        return Ok(Answer::of(m));
    }
    still_claimed(state, r, grant)?;
    change_machine(state, &c.machine, |m| {
        if let Some(r) = &mut m.recovery {
            r.restore_required = false;
        }
        Answer::of(&*m)
    })
}

/// A machine that has the label from before the rules of a rescue is not
/// strict, and neither is its run of today: that one has to end first.
fn adoptable(m: &proto::Placed) -> Result<(), Refusal> {
    if m.phase() == Phase::Stopped && m.wanted() == Phase::Stopped {
        return Ok(());
    }
    let mut labels: Vec<_> = m.labels.iter().collect();
    labels.sort_unstable();
    let id = &m.id;
    // A label value is the operator's own text. It never goes into the command unquoted, and when a value has a
    // character that a terminal acts on, the command would be unsafe to print, so then the labels are left out.
    let printable = labels
        .iter()
        .flat_map(|(n, v)| n.bytes().chain(v.bytes()))
        .all(|b| b >= 0x20 && b != 0x7f);
    let how = if printable {
        let shown: String = labels
            .iter()
            .map(|(name, value)| format!(" --label {}", quote(&format!("{name}={value}"))))
            .collect();
        format!("make it strict with: vx machine update {id}{shown}")
    } else {
        format!(
            "make it strict with vx machine update {id}, repeating the machine's labels and adding --label recovery=strict"
        )
    };
    Err(super::recovery_refusal(&format!(
        "the machine has its label recovery=strict from before the cluster knew it, and it is not strict. Stop it with: vx machine stop {id}. Once it is stopped, {how}"
    )))
}

/// A string as one shell word in single quotes, safe whatever printable text it holds.
fn quote(word: &str) -> String {
    format!("'{}'", word.replace('\'', "'\\''"))
}

/// The update of the labels that `competing` let through makes the record.
pub(super) fn adopt(m: &mut proto::Placed) {
    m.recovery.get_or_insert_with(|| proto::Recovery {
        epoch: 1,
        ..Default::default()
    });
}

pub(super) fn competing(state: &State, c: &Change) -> Result<(), Refusal> {
    if state.derived().strict_machines == 0
        && !matches!(c, Change::UpdateMachine(x) if x.described.as_ref().is_some_and(strict))
    {
        return Ok(());
    }
    let id = match c {
        Change::UpdateMachine(x) => {
            if let Some(m) = machine_of(state, &x.machine)
                && let Some(by) = &x.described
                && by.labels.is_some()
                && strict(by) != m.recovery.is_some()
            {
                // Adopting is the one allowed change: a machine with no record and the label from before the rules.
                // A machine that is already strict never loses the label, not even stopped.
                let legacy = m.labels.get("recovery").map(String::as_str) == Some("strict");
                if strict(by) && m.recovery.is_none() && legacy {
                    adoptable(m)?;
                } else {
                    return Err(malformed("recovery mode is fixed at creation"));
                }
            }
            &x.machine
        }
        Change::MoveMachine(x) => &x.machine,
        Change::Switch(x) => &x.machine,
        Change::BringBack(x) => &x.machine,
        Change::RemoveMachine(x) => &x.machine,
        Change::StartMachine(x) => &x.machine,
        Change::StopMachine(x) => &x.machine,
        Change::PauseMachine(x) => &x.machine,
        Change::ResumeMachine(x) => &x.machine,
        Change::HibernateMachine(x) => &x.machine,
        Change::WakeMachine(x) => &x.machine,
        Change::WakeForHost(x) => &x.machine,
        Change::ResizeMachine(x) => &x.machine,
        Change::CaptureMachine(x) => &x.machine,
        Change::PlugDevice(x) => &x.machine,
        Change::UnplugDevice(x) => &x.machine,
        Change::SetEgress(x) => &x.machine,
        Change::SetNames(x) => &x.machine,
        Change::SetEnvironment(x) => &x.machine,
        Change::SetServices(x) => &x.machine,
        Change::GrowDisk(x) => return check_disk(state, &x.disk, None),
        _ => return Ok(()),
    };
    if let Some(r) = machine_of(state, id).and_then(|m| m.recovery.as_ref())
        && (r.restore_required && !matches!(c, Change::StopMachine(_))
            || matches!(
                c,
                Change::MoveMachine(_) | Change::Switch(_) | Change::BringBack(_)
            ))
    {
        return Err(refused(id, "strict machine requires a completed rescue"));
    }
    Ok(())
}

/// A person asked for a stop, and the Linux that had the machine has ended: its
/// server says one that is not the owner, and not the one from before a claim.
/// Then the program there now says that the machine is stopped and that its
/// disks are let go. No run is left that could say it.
fn stopped_after(m: &proto::Placed, r: &proto::Recovery, linux: u64, v: &proto::Reported) -> bool {
    m.wanted() == Phase::Stopped
        && linux != r.said
        && match &v.reported {
            Some(Reported::Transition(t)) => t.to() == Phase::Stopped,
            Some(Reported::Dropped(_)) => true,
            _ => false,
        }
}

fn check_owner(
    state: &State,
    m: &proto::Placed,
    report: Option<&proto::Reported>,
) -> Result<(), Refusal> {
    // Without an owner the usual rules say who may report: the disk of a machine
    // that was stopped is still let go by the server that had it.
    if let Some(r) = &m.recovery && (r.restore_required || report.is_some_and(|v| {
        let linux = state.table::<Linuxes>().under(&v.by, v.incarnation);
        linux.is_none()
            || m.on.as_ref().is_some_and(|on| *on != v.by)
            || (m.on.is_none() && matches!(&v.reported, Some(Reported::Transition(t)) if t.to() != Phase::Stopped))
            || linux.is_some_and(|linux| r.boot != 0 && r.boot != linux && !stopped_after(m, r, linux, v))
            || matches!(&v.reported, Some(Reported::Transition(t)) if !t.on.is_empty() && t.on != v.by)
            || matches!(&v.reported, Some(Reported::Moved(_)))
            || matches!(&v.reported, Some(Reported::Stayed(s)) if s.doing() != proto::Doing::Hibernation)
    })) {
        return Err(refused(
            &m.id,
            "report is not from the active owner and boot",
        ));
    }
    Ok(())
}

fn check_disk(state: &State, disk: &str, report: Option<&proto::Reported>) -> Result<(), Refusal> {
    for m in state
        .table::<Machines>()
        .on::<MachineDisk>(&disk.to_owned())
    {
        check_owner(state, m, report)?;
    }
    Ok(())
}

fn check_layer(
    state: &State,
    layer: Option<&proto::StoredLayerName>,
    report: &proto::Reported,
    by: &str,
) -> Result<(), Refusal> {
    if let Some(proto::stored_layer_name::Name::Disk(name)) = layer.and_then(|l| l.name.as_ref()) {
        for v in volumes_with(state, name) {
            if v.chain.last().is_some_and(|l| l.layer == *name) {
                check_disk(state, &v.name, Some(report))?;
                if by != report.by {
                    check_disk_sender(state, &v.name)?;
                }
            }
        }
    }
    Ok(())
}

fn check_disk_sender(state: &State, disk: &str) -> Result<(), Refusal> {
    if state
        .table::<Machines>()
        .on::<MachineDisk>(&disk.to_owned())
        .any(|m| m.recovery.is_some())
    {
        return Err(malformed("strict disk sender differs from reporter"));
    }
    Ok(())
}

/// A late ask can come after the server let the disk go. The place would stay
/// with that server, and no other one could take the machine over again.
fn check_holder(
    state: &State,
    layer: Option<&proto::StoredLayerName>,
    by: &str,
) -> Result<(), Refusal> {
    let Some(proto::stored_layer_name::Name::Disk(name)) = layer.and_then(|l| l.name.as_ref())
    else {
        return Ok(());
    };
    for v in volumes_with(state, name) {
        for m in state.table::<Machines>().on::<MachineDisk>(&v.name) {
            if m.recovery.is_some() && m.on.is_none() && v.held.as_deref() != Some(by) {
                return Err(refused(&m.id, "the server does not have the disk"));
            }
        }
    }
    Ok(())
}

/// While a hibernation is asked for, a hidden point becomes the state that the
/// machine starts from (`Taken` in `super::reported`), and what is said again of
/// that point replaces it. So only the owner says it.
fn check_point(
    state: &State,
    v: &proto::TakenHere,
    report: &proto::Reported,
) -> Result<(), Refusal> {
    let of = match v.point.split_once('.') {
        Some((machine, _)) if v.machine.is_empty() => machine,
        _ => &v.machine,
    };
    let starts = |m: &&proto::Placed| {
        m.wanted() == Phase::Hibernated && m.from.as_ref().is_none_or(|from| *from == v.point)
    };
    match machine_of(state, of).filter(starts) {
        Some(m) if state.table::<Points>().get(&v.point).is_none() => {
            check_owner(state, m, Some(report))
        }
        _ => Ok(()),
    }
}

pub(super) fn check_report(state: &State, r: &proto::Reported) -> Result<(), Refusal> {
    if state.derived().strict_machines == 0 {
        return Ok(());
    }
    let id = match &r.reported {
        Some(Reported::Transition(v)) => &v.machine,
        Some(Reported::Ended(v)) => &v.machine,
        Some(Reported::Regions(v)) => &v.machine,
        Some(Reported::Moved(v)) => &v.machine,
        Some(Reported::Stayed(v)) => &v.machine,
        Some(Reported::Waiting(v)) => &v.machine,
        Some(Reported::Frozen(v)) => return check_disk(state, &v.frozen, Some(r)),
        Some(Reported::DiskWaiting(v)) => return check_disk(state, &v.disk, Some(r)),
        Some(Reported::Granted(v)) if r.by.is_empty() => {
            // A worker asks for places past its reports in order, so the ask names a server and no program. It is
            // taken for one of the program that the server said last.
            let known = state.table::<Linuxes>().get(&v.by);
            let asked = proto::Reported {
                by: v.by.clone(),
                incarnation: known.map_or(0, |known| known.incarnation),
                ..Default::default()
            };
            check_layer(state, v.to.as_ref(), &asked, &v.by)?;
            return check_holder(state, v.to.as_ref(), &v.by);
        }
        Some(Reported::Granted(v)) => return check_layer(state, v.to.as_ref(), r, &v.by),
        Some(Reported::Taken(v)) => return check_point(state, v, r),
        Some(Reported::GivenBack(v)) => return check_layer(state, v.layer.as_ref(), r, &v.node),
        Some(Reported::Whole(v)) => return check_layer(state, Some(v), r, &r.by),
        Some(Reported::Dropped(v)) => {
            for disk in &v.volumes {
                check_disk(state, disk, Some(r))?;
                if v.node != r.by {
                    check_disk_sender(state, disk)?;
                }
            }
            return Ok(());
        }
        _ => return Ok(()),
    };
    if let Some(m) = machine_of(state, id) {
        check_owner(state, m, Some(r))?;
    }
    Ok(())
}
