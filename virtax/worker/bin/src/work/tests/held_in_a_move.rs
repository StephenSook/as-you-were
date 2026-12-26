//! A machine that this server's Linux held still for a move when it ended, and
//! that came back so. Its state was handed out, so it may run on the other
//! worker: only what the cluster agrees on lets it run here.

use super::raised::{self, Host, Working, soon};
use super::standing::{PAUSED, RUNNING};
use super::*;

const OTHER: &str = "worker-1";

/// The host with its machine back, held, and on its way to another worker.
async fn held(name: &str, wanted: Phase) -> Host {
    let host = Host::new(name).await;
    host.write(&host.record());
    host.pause().await;
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.moving = Some(OTHER.into());
            (machine.wanted, machine.phase) = (wanted, wanted);
        })
        .unwrap();
    host
}

/// The other worker has the machine and its disk from now on.
fn moved(cluster: &Local, id: &MachineId) {
    cluster
        .change(|state| {
            let machine = state.machines.get_mut(id).unwrap();
            machine.on = Some(OTHER.into());
            machine.moving = None;
            machine.arriving = Some("worker-0".into());
            let volume = machine.disks[0].volume.clone();
            let disk = state.volumes.get_mut(&volume).unwrap();
            disk.held = Some(OTHER.into());
            disk.open = Some(OTHER.into());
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
