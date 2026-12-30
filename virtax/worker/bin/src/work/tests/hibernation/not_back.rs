//! A machine that did not come back after its server's Linux ended, as anyone
//! who asks the cluster sees it: what `vx machine get` and `vx machine list`
//! show is the agreed state, so it is read on the control node here, never in
//! the worker. It is no crash: the worker and its storage server are stopped,
//! the vmm is taken away, and both are started again, told another boot id.

use super::super::raised::{BEFORE, NOW};
use super::*;
use crate::state::Change;
use crate::work::raised::{Record, Records, Until};

/// Why the program that brings machines back refused one, and what `vx machine
/// get` then showed of it, both as servers wrote them after a real crash.
const REFUSED: &str = "the machine is not protected: block boot: its storage server keeps no table of its requests in flight beside what is kept of the machine";
const SHOWN: &str = "it ran when this server's Linux ended and did not come back: the machine is not protected: block boot: its storage server keeps no table of its requests in flight beside what is kept of the machine. It is not started from its disks by itself; to give up what it had in its memory, stop it: after that it can be started from its disks";

/// Hands the cluster what the worker says of `machine`, in its order, as the
/// worker's program does (`waiting::report_with` in `main`): a process has one
/// place for that, which another test has.
fn tells(staged: &Staged, machine: &'static str) -> tokio::task::JoinHandle<()> {
    let real = Arc::clone(&staged.real);
    tokio::spawn(async move {
        let (machine, mut said) = (MachineId::from(machine), 0);
        loop {
            for why in crate::waiting::told(&machine).drain(..).skip(said) {
                said += 1;
                real.register(Change::Waiting {
                    machine: machine.clone(),
                    why,
                });
            }
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    })
}

/// Waits until the cluster shows `machine` so, and answers what it shows.
async fn shown(
    staged: &Staged,
    machine: &str,
    what: &str,
    is_so: impl Fn(&cluster::Placed) -> bool,
) -> cluster::Placed {
    tokio::time::timeout(PATIENCE, async {
        loop {
            if let Some(placed) = staged.placed(machine).filter(|placed| is_so(placed)) {
                return placed;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap_or_else(|_| panic!("{what}: {:?}", staged.placed(machine)))
}

#[tokio::test(flavor = "multi_thread")]
async fn a_machine_that_did_not_come_back_says_so_to_whoever_asks_the_cluster() {
    let mut staged = Staged::up(49).await;
    let machine = "mch-not-back";
    let telling = tells(&staged, machine);
    let folder = staged.directory.path().join("raised");
    std::fs::create_dir(&folder).unwrap();
    staged.records = Some(Records::new(folder.clone(), BEFORE.into(), false));
    staged.restart_worker().await;
    staged.machine(machine, SMALL).await;
    let before = staged.placed(machine).expect("it is there");
    assert_eq!(before.waiting, None, "nothing holds it back while it runs");

    staged.stop_worker().await;
    staged.stop_storage().await;
    let ended = std::mem::take(&mut *staged.processes.running.lock().unwrap());
    for (socket, (stop, _)) in ended {
        stop.cancel();
        let _ = std::fs::remove_file(socket);
    }
    let record = Record {
        machine: machine.into(),
        mode: "keep".into(),
        from: BEFORE.into(),
        boot: NOW.into(),
        owner: None,
        until: Until::Stop,
        why: Some(REFUSED.into()),
        socket: None,
        handed_out: false,
    };
    std::fs::write(
        folder.join(format!("{machine}.json")),
        serde_json::to_vec(&record).unwrap(),
    )
    .unwrap();
    staged.records = Some(Records::new(folder, NOW.into(), false));
    staged.start_storage(false);
    staged.start_worker();

    let placed = shown(&staged, machine, "it is told why", |placed| {
        placed.waiting.is_some()
    })
    .await;
    assert_eq!(placed.waiting.as_deref(), Some(SHOWN));
    assert_eq!(placed.on.as_deref(), Some("worker-0"));

    // The way out that it names, taken at once: a start that is asked for
    // right after the stop stands, whatever the worker says of the stop later.
    let starts = || staged.processes.starts.asked.load(Ordering::SeqCst);
    let started = starts();
    staged
        .propose(cluster::change::Change::StopMachine(cluster::StopMachine {
            machine: machine.into(),
            force: false,
            grace: 0,
        }))
        .await;
    shown(&staged, machine, "it stops and says no more", |placed| {
        placed.phase() == model::Phase::Stopped && placed.waiting.is_none()
    })
    .await;
    assert_eq!(starts(), started, "no start before it is asked for");
    staged
        .propose(cluster::change::Change::StartMachine(
            cluster::StartMachine {
                machine: machine.into(),
                on: String::new(),
            },
        ))
        .await;
    staged.until_phase(machine, model::Phase::Running).await;
    assert_eq!(starts(), started + 1, "it starts from its disks, once");
    assert_eq!(staged.placed(machine).and_then(|it| it.waiting), None);
    telling.abort();
    staged.down().await;
}
