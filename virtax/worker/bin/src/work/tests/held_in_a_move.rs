//! A machine that this server's Linux held still for a move when it ended, and
//! that came back so. Its state was handed out, so it may run on the other
//! worker: only what the cluster agrees on lets it run here.

use super::raised::{self, Host, Working, soon};
use super::standing::{PAUSED, RUNNING};
use super::*;
use crate::state::CalledOff;
use crate::work::raised::Record;

const OTHER: &str = "worker-1";

/// The host with its machine back, held, and on its way to another worker.
async fn held(name: &str, wanted: Phase) -> Host {
    let host = Host::new(name).await;
    comes_back_held(&host, wanted).await;
    host
}

async fn comes_back_held(host: &Host, wanted: Phase) {
    host.write(&Record {
        handed_out: true,
        ..host.record()
    });
    host.pause().await;
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.moving = Some(OTHER.into());
            (machine.wanted, machine.phase) = (wanted, wanted);
        })
        .unwrap();
}

/// The other worker has the machine and its disk from now on.
fn moved(cluster: &Local, id: &MachineId) {
    cluster
        .change(|state| {
            let machine = state.machines.get_mut(id).unwrap();
            machine.on = Some(OTHER.into());
            (machine.moving, machine.called_off) = (None, CalledOff::Never);
            machine.arriving = Some("worker-0".into());
            let volume = machine.disks[0].volume.clone();
            let disk = state.volumes.get_mut(&volume).unwrap();
            disk.held = Some(OTHER.into());
            disk.open = Some(OTHER.into());
        })
        .unwrap();
}

/// How a machine that moved is this worker's again.
#[derive(Debug, Clone, Copy)]
enum Again {
    /// It was stopped or hibernated on the other worker, and is to start here.
    Over(Phase),
    /// The switch was undone.
    Undone,
    /// The same, and it was ordered to move once more.
    UndoneAndMoves,
    /// The other worker called a move of it off, and then the switch was undone.
    CalledOffThere,
}

fn came_round(cluster: &Local, id: &MachineId, again: Again) {
    moved(cluster, id);
    let undone = !matches!(again, Again::Over(_));
    cluster
        .change(|state| {
            let machine = state.machines.get_mut(id).unwrap();
            machine.on = Some("worker-0".into());
            machine.arriving = None;
            machine.called_off = match again {
                Again::Over(_) => CalledOff::Never,
                Again::Undone | Again::UndoneAndMoves => CalledOff::Unknown,
                Again::CalledOffThere => CalledOff::At(String::from("there")),
            };
            match again {
                Again::Over(rests) => (machine.wanted, machine.phase) = (Phase::Running, rests),
                Again::Undone | Again::CalledOffThere => {}
                Again::UndoneAndMoves => machine.moving = Some(OTHER.into()),
            }
            let volume = machine.disks[0].volume.clone();
            let disk = state.volumes.get_mut(&volume).unwrap();
            let at = undone.then(|| NodeName::from("worker-0"));
            (disk.held, disk.open) = (at.clone(), at);
        })
        .unwrap();
}

/// The phase that the machine's vmm has it in, if it has a vmm.
fn phase_in_vmm(host: &Host) -> Option<i32> {
    let running = host.processes.running.lock().unwrap();
    let (_, vmm) = running.values().next()?;
    let vmm = vmm.0.lock().unwrap();
    vmm.holding.as_ref().map(|(_, phase)| *phase)
}

/// The same of the vmm at `socket`.
fn phase_at(host: &Host, socket: &Path) -> Option<i32> {
    let running = host.processes.running.lock().unwrap();
    let (_, vmm) = running.get(socket)?;
    let vmm = vmm.0.lock().unwrap();
    vmm.holding.as_ref().map(|(_, phase)| *phase)
}

fn moves_to(host: &Host) -> Option<NodeName> {
    host.local.state().machines[&host.machine].moving.clone()
}

/// It comes to what its owner wants, running or paused. A paused one stays so.
async fn does_what_is_wanted(host: &Host, working: &Working, wanted: Phase, case: &str) {
    let phase = match wanted {
        Phase::Running => RUNNING,
        _ => PAUSED,
    };
    let so = || (phase_in_vmm(host), host.phase()) == (Some(phase), wanted);
    soon(&format!("{case}: it does what is wanted"), || {
        host.wake();
        so()
    })
    .await;
    if wanted == Phase::Paused {
        working.passes(5, host).await;
        assert!(so(), "{case}: it stays paused");
    }
}

/// One that is still to move starts here and is sent. It runs here for a few
/// milliseconds only, so what is waited for is that the other worker has it.
async fn starts_and_moves(host: &Host, case: &str) {
    soon(&format!("{case}: it moves"), || {
        host.wake();
        host.local.state().machines[&host.machine].on == Some(OTHER.into())
    })
    .await;
}

/// While this worker does not follow the cluster nothing is done. Then the move
/// is called off, also of one whose owner paused it, and only one that is
/// wanted running runs.
#[tokio::test]
async fn it_stands_until_the_cluster_agreed_that_its_move_is_called_off() {
    for wanted in [Phase::Running, Phase::Paused] {
        let host = held(&format!("held-{wanted:?}").to_lowercase(), wanted).await;
        host.local.behind(true);
        let working = host.work(raised::NOW);
        working.passes(10, &host).await;
        assert_eq!(host.is().await, PAUSED, "{wanted:?}: nothing is agreed");
        assert_eq!(moves_to(&host), Some(OTHER.into()));
        assert!(host.file().exists());

        host.local.behind(false);
        soon("its move is called off", || moves_to(&host).is_none()).await;
        soon(&format!("{wanted:?}: it is this worker's again"), || {
            host.wake();
            !host.file().exists()
        })
        .await;
        does_what_is_wanted(&host, &working, wanted, "called off").await;
        assert_eq!(host.starts(), 1);
        working.end().await;
        host.end();
    }
}

/// An order of its owner that the cluster agrees on beside the call-off holds,
/// though the worker began with what was wanted before.
#[tokio::test]
async fn what_its_owner_orders_beside_the_call_off_holds() {
    for ordered in [Phase::Paused, Phase::Stopped] {
        let name = format!("ordered-{ordered:?}").to_lowercase();
        let host = held(&name, Phase::Running).await;
        let id = host.machine.clone();
        host.local.agrees_first(move |cluster| {
            let orders = |state: &mut State| state.machines.get_mut(&id).unwrap().wanted = ordered;
            cluster.change(orders).unwrap();
        });
        let working = host.work(raised::NOW);
        match ordered {
            Phase::Paused => does_what_is_wanted(&host, &working, ordered, &name).await,
            _ => {
                soon("it is stopped", || {
                    host.wake();
                    host.phase() == Phase::Stopped && host.processes.count() == 0
                })
                .await;
            }
        }
        assert_eq!((moves_to(&host), host.starts()), (None, 1), "{name}");
        working.end().await;
        host.end();
    }
}

/// The move was agreed, before this worker looked or while it asked: the
/// machine never runs here again. It is ended and not sent, and nothing of its
/// disk is written. That its owner paused it is for the other worker: nothing
/// here changes it.
#[tokio::test]
async fn it_is_ended_when_its_move_was_agreed() {
    for (late, wanted) in [
        (false, Phase::Running),
        (true, Phase::Running),
        (false, Phase::Paused),
        (true, Phase::Paused),
    ] {
        let case = format!("late: {late}, {wanted:?}");
        let name = format!("moved-{late}-{wanted:?}").to_lowercase();
        let host = held(&name, wanted).await;
        let id = host.machine.clone();
        match late {
            false => moved(&host.local, &id),
            true => host.local.agrees_first(move |cluster| moved(cluster, &id)),
        }
        let working = host.work(raised::NOW);
        let ran = async {
            while host.processes.count() > 0 {
                if phase_in_vmm(&host) == Some(RUNNING) {
                    return true;
                }
                host.wake();
                tokio::time::sleep(Duration::from_millis(2)).await;
            }
            false
        };
        let ran = tokio::time::timeout(Duration::from_secs(10), ran).await;
        assert_eq!(ran, Ok(false), "{case}");
        assert_eq!(host.starts(), 1, "{case}");
        soon("its disk is given up", || {
            !host.pushed_and_not().1.is_empty()
        })
        .await;
        assert!(host.pushed_and_not().0.is_empty(), "{case}");
        let machine = host.local.state().machines[&host.machine].clone();
        let (on, there) = (machine.on, (machine.wanted, machine.phase));
        assert_eq!(
            (on, there),
            (Some(OTHER.into()), (wanted, wanted)),
            "{case}"
        );
        working.end().await;
        host.end();
    }
}

/// The machine moved and is this worker's again, before this worker looked or
/// while it asked for the call-off. What a second Linux brought back of it is
/// from before the crash: it is ended and never runs, and the machine starts
/// from its disks. One that its owner paused is paused then.
#[tokio::test]
async fn it_never_runs_when_the_machine_was_on_the_other_worker_and_is_here_again() {
    for (at, (late, again, wanted)) in [
        (false, Again::Over(Phase::Stopped), Phase::Running),
        (true, Again::Over(Phase::Stopped), Phase::Running),
        (false, Again::Over(Phase::Hibernated), Phase::Running),
        (false, Again::Undone, Phase::Running),
        (false, Again::Undone, Phase::Paused),
        (false, Again::UndoneAndMoves, Phase::Running),
        (false, Again::CalledOffThere, Phase::Running),
    ]
    .into_iter()
    .enumerate()
    {
        let case = format!("late: {late}, {again:?}, {wanted:?}");
        let host = held(&format!("again-{at}"), wanted).await;
        let (id, older) = (host.machine.clone(), host.socket());
        match late {
            false => came_round(&host.local, &id, again),
            true => host
                .local
                .agrees_first(move |cluster| came_round(cluster, &id, again)),
        }
        let working = host.work(raised::NOW);
        let ran = async {
            while host.starts() < 2 {
                if phase_at(&host, &older) == Some(RUNNING) {
                    return true;
                }
                host.wake();
                tokio::time::sleep(Duration::from_millis(2)).await;
            }
            false
        };
        let ran = tokio::time::timeout(Duration::from_secs(10), ran).await;
        assert_eq!(ran, Ok(false), "{case}");
        assert!(!host.file().exists(), "{case}");
        assert_ne!(host.socket(), older, "{case}");
        match again {
            Again::UndoneAndMoves => starts_and_moves(&host, &case).await,
            _ => does_what_is_wanted(&host, &working, wanted, &case).await,
        }
        working.end().await;
        host.end();
    }
}

/// The same machine when it did not come back, in this Linux or in one before
/// it: its file says why, and no vmm has it.
async fn down(name: &str) -> Host {
    let host = held(name, Phase::Running).await;
    host.lose_the_vmms();
    host.write(&Record {
        handed_out: true,
        ..host.refused("its tap is not there")
    });
    host
}

async fn starts_from_its_disks(host: &Host, case: &str) {
    soon(&format!("{case}: it starts from its disks"), || {
        host.wake();
        host.starts() == 2 && !host.file().exists()
    })
    .await;
}

/// It stands still, whichever worker looks, until a person stops it.
#[tokio::test]
async fn one_that_did_not_come_back_and_was_nowhere_else_waits_for_a_person() {
    let host = down("down").await;
    for _ in ["the worker after the crash", "one after that"] {
        let working = host.work(raised::NOW);
        host.is_told(&["its tap is not there", "not started from its disks"])
            .await;
        working.passes(10, &host).await;
        assert_eq!((host.starts(), host.file().exists()), (1, true));
        working.end().await;
    }
    let working = host.work(raised::NOW);
    host.wants(Phase::Stopped).await;
    soon("the file is gone", || {
        host.wake();
        !host.file().exists()
    })
    .await;
    assert_eq!(host.starts(), 1, "a stop starts nothing");
    host.wants(Phase::Running).await;
    starts_from_its_disks(&host, "stopped").await;
    working.end().await;
    host.end();
}

/// It may have been on the other worker since, so what was lost here is not
/// known to be its last state: nothing of it is a person's to give up.
#[tokio::test]
async fn one_that_did_not_come_back_starts_by_itself_when_it_may_have_been_elsewhere() {
    for (at, again) in [
        Again::Over(Phase::Stopped),
        Again::Undone,
        Again::CalledOffThere,
    ]
    .into_iter()
    .enumerate()
    {
        let case = format!("{again:?}");
        let host = down(&format!("down-again-{at}")).await;
        came_round(&host.local, &host.machine, again);
        let working = host.work(raised::NOW);
        starts_from_its_disks(&host, &case).await;
        does_what_is_wanted(&host, &working, Phase::Running, &case).await;
        working.end().await;
        host.end();
    }
}

/// Its move is called off while it is down. The worker that knew before that it
/// was nowhere else leaves it down. The next one cannot tell that call-off from
/// one that came after a switch.
#[tokio::test]
async fn one_that_did_not_come_back_starts_by_itself_after_a_later_call_off() {
    let host = down("down-called-off").await;
    let working = host.work(raised::NOW);
    host.is_told(&["its tap is not there"]).await;
    working.passes(5, &host).await;
    let id = host.machine.clone();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&id).unwrap();
            (machine.moving, machine.called_off) = (None, CalledOff::At("since".into()));
        })
        .unwrap();
    working.passes(10, &host).await;
    assert_eq!((host.starts(), host.file().exists()), (1, true));
    working.end().await;
    let working = host.work(raised::NOW);
    starts_from_its_disks(&host, "another worker").await;
    working.end().await;
    host.end();
}

/// A strict machine whose move was undone is not started without what it had in
/// its memory: that it was brought back is no word of a person for that. It
/// starts once it was stopped.
#[tokio::test]
async fn a_strict_one_whose_move_was_undone_stands_still_until_it_was_stopped() {
    let host = held("undone-strict", Phase::Running).await;
    host.local.label_strict(&host.machine, true);
    let older = host.socket();
    came_round(&host.local, &host.machine, Again::Undone);
    let working = host.work(raised::NOW);
    soon("what is here of it is ended", || {
        host.wake();
        !host.processes.running.lock().unwrap().contains_key(&older)
    })
    .await;
    working.passes(10, &host).await;
    assert_eq!(host.starts(), 1, "it is not started from its disks");
    working.end().await;
    host.end();
}

/// A move of it was called off before. This worker wrote that down while the
/// machine ran here, and the cluster has that one still: the machine was on no
/// other worker since, and goes on. With another one in its place it is ended.
#[tokio::test]
async fn it_goes_on_after_an_earlier_call_off_when_that_is_the_last_one_still() {
    let off = |host: &Host, at: &str| {
        let (id, at) = (host.machine.clone(), CalledOff::At(at.into()));
        let set = |state: &mut State| state.machines.get_mut(&id).unwrap().called_off = at;
        host.local.change(set).unwrap();
    };
    for (now, wanted, moves) in [
        ("before", Phase::Running, true),
        ("before", Phase::Paused, false),
        ("since", Phase::Running, true),
        ("since", Phase::Running, false),
    ] {
        let case = format!("{now}, {wanted:?}, moves: {moves}");
        let name = format!("off-{now}-{wanted:?}-{moves}").to_lowercase();
        let host = Host::new(&name).await;
        let written = host.directory.path().join("held.json");
        let writes = |at: &str| std::fs::read_to_string(&written).unwrap().contains(at);
        let working = host.work(raised::BEFORE);
        off(&host, "before");
        soon("the call-off is written down", || writes("\"before\"")).await;
        working.end().await;

        comes_back_held(&host, wanted).await;
        off(&host, now);
        if !moves {
            let id = host.machine.clone();
            let ends = |state: &mut State| state.machines.get_mut(&id).unwrap().moving = None;
            host.local.change(ends).unwrap();
        }
        let working = host.work(raised::NOW);
        soon(&format!("{case}: its file is gone"), || {
            host.wake();
            !host.file().exists()
        })
        .await;
        match (now, moves) {
            ("since", true) => starts_and_moves(&host, &case).await,
            _ => does_what_is_wanted(&host, &working, wanted, &case).await,
        }
        let starts = if now == "before" { 1 } else { 2 };
        assert_eq!(host.starts(), starts, "{case}");
        working.end().await;
        host.end();
    }
}

/// The crash came while its state was handed out for a hibernation. It was
/// nowhere else, so it is not ended: the hibernation goes on from it.
#[tokio::test]
async fn one_that_was_being_hibernated_is_not_ended() {
    let host = held("hibernated", Phase::Running).await;
    let set = |state: &mut State| {
        let machine = state.machines.get_mut(&host.machine).unwrap();
        (machine.wanted, machine.moving) = (Phase::Hibernated, None);
    };
    host.local.change(set).unwrap();
    let socket = host.socket();
    let working = host.work(raised::NOW);
    working.passes(5, &host).await;
    assert_eq!((host.socket(), host.starts()), (socket, 1));
    working.end().await;
    host.end();
}

/// The cluster may not have heard yet that a machine runs when its Linux ends.
/// One whose state was not handed out was nowhere else, and is taken back.
#[tokio::test]
async fn one_that_was_not_handed_out_is_taken_back_before_it_has_settled() {
    let host = Host::new("not-handed-out").await;
    host.write(&host.record());
    host.pause().await;
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.wanted, machine.phase) = (Phase::Running, Phase::Stopped);
        })
        .unwrap();
    let working = host.work(raised::NOW);
    does_what_is_wanted(&host, &working, Phase::Running, "taken back").await;
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}
