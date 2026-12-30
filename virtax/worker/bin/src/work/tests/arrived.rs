//! A machine switched to this worker is arriving in the cluster's view until
//! this worker says it runs it, or holds it paused, whatever phase the view
//! already has it in: a switch of a running machine changes no phase, and
//! the machine would stay arriving, its disks neither copied nor captured
//! and its hibernation waiting, for as long as nothing else changed it.

use super::raised::{BEFORE, NOW, soon};
use super::*;
use crate::work::raised::{Record, Records, Until};
use crate::work::runs::{self, Answer};

fn told(local: &Local, machine: &str) -> Vec<Phase> {
    let machine = MachineId::from(machine);
    local
        .registered()
        .into_iter()
        .filter_map(|change| match change {
            Change::Transition {
                machine: told, to, ..
            } if told == machine => Some(to),
            _ => None,
        })
        .collect()
}

fn arriving(local: &Local, machine: &str) -> Option<NodeName> {
    local.state().machines[&MachineId::from(machine)]
        .arriving
        .clone()
}

/// The view as a switch from worker-9 to this worker leaves it: the machine
/// on this worker, in the phase it had, arriving from worker-9.
fn switched_here(local: &Local, machine: &str) {
    local
        .change(|state| {
            let placed = state.machines.get_mut(&MachineId::from(machine)).unwrap();
            assert_eq!(placed.on, Some("worker-0".into()));
            placed.moving = None;
            placed.arriving = Some("worker-9".into());
        })
        .unwrap();
}

async fn no_longer_arriving(local: &Local, machine: &str) {
    tokio::time::timeout(Duration::from_secs(10), async {
        while arriving(local, machine).is_some() {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .expect("the machine is no longer arriving");
}

#[tokio::test]
async fn a_running_machine_switched_here_is_said_to_run_here_once_and_arrives() {
    let bench = Bench::new().await;
    bench.create("arrived-runs", "10.64.0.3").await;
    want(&bench.local, phase_of("arrived-runs", Phase::Running)).await;
    let before = told(&bench.local, "arrived-runs").len();
    switched_here(&bench.local, "arrived-runs");
    no_longer_arriving(&bench.local, "arrived-runs").await;
    tokio::time::sleep(Duration::from_millis(500)).await;
    assert_eq!(
        told(&bench.local, "arrived-runs")[before..],
        [Phase::Running],
        "the phase it has, said once"
    );
    assert_eq!(bench.phase("arrived-runs"), Phase::Running);
    bench.end().await;
}

#[tokio::test]
async fn a_paused_machine_switched_here_is_said_to_be_held_paused_here_and_arrives() {
    let bench = Bench::new().await;
    bench.create("arrived-paused", "10.64.0.4").await;
    want(&bench.local, phase_of("arrived-paused", Phase::Running)).await;
    want(
        &bench.local,
        Want::Want {
            machine: "arrived-paused".into(),
            phase: Phase::Paused,
        },
    )
    .await;
    want(&bench.local, phase_of("arrived-paused", Phase::Paused)).await;
    let before = told(&bench.local, "arrived-paused").len();
    switched_here(&bench.local, "arrived-paused");
    no_longer_arriving(&bench.local, "arrived-paused").await;
    tokio::time::sleep(Duration::from_millis(500)).await;
    assert_eq!(
        told(&bench.local, "arrived-paused")[before..],
        [Phase::Paused],
        "held paused, it says so, and nothing else"
    );
    assert_eq!(bench.phase("arrived-paused"), Phase::Paused);
    bench.end().await;
}

/// A leader that takes the phase the machine already has for a change of
/// nothing drops it: the machine stays arriving and runs on, as before this
/// worker said anything, and the phase is said again, not at once, for as
/// long as it stays arriving.
#[tokio::test]
async fn a_said_phase_the_cluster_drops_leaves_the_machine_running_and_arriving_as_before() {
    let bench = Bench::new().await;
    bench.create("arrived-dropped", "10.64.0.5").await;
    want(&bench.local, phase_of("arrived-dropped", Phase::Running)).await;
    let before = told(&bench.local, "arrived-dropped").len();
    bench.local.drop_transitions(true);
    switched_here(&bench.local, "arrived-dropped");
    tokio::time::timeout(Duration::from_secs(10), async {
        while told(&bench.local, "arrived-dropped").len() == before {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .expect("the phase is said");
    tokio::time::sleep(Duration::from_millis(1500)).await;
    assert_eq!(
        told(&bench.local, "arrived-dropped")[before..],
        [Phase::Running],
        "said once, and not again before a while"
    );
    tokio::time::timeout(Duration::from_secs(15), async {
        while told(&bench.local, "arrived-dropped").len() < before + 2 {
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    })
    .await
    .expect("said again while it stays arriving");
    assert_eq!(
        arriving(&bench.local, "arrived-dropped"),
        Some("worker-9".into())
    );
    assert_eq!(bench.phase("arrived-dropped"), Phase::Running);
    bench.end().await;
}

/// What `m` was when the worker ended, and what comes of it then.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Was {
    Running,
    Paused,
    /// It ran, and its owner paused it before the worker started again.
    ToBePaused,
    /// It was paused, and its owner let it run before the worker started again.
    ToRun,
    /// The same, and it ends by itself before the worker that lets it run has
    /// the answer to that: no look finds it running.
    ToRunAndEnd,
    /// It ran, and its owner stops it once the worker started again has found it.
    ToBeStopped,
    /// The same, but it ends by itself.
    EndsItself,
    /// It ran, and its owner stopped it before the worker started again.
    StoppedMeanwhile,
    /// It runs, and the cluster has not agreed yet to what this worker says of
    /// it. Only the worker's own view shows that.
    NotAgreed,
}

/// Why the worker started again. The second Linux leaves a file for each
/// machine that it brings back, and the worker takes such a machine for its own
/// only once it has looked at that file. So what is asked here of the one is
/// asked of the other as well.
#[derive(Debug, Clone, Copy, PartialEq)]
enum After {
    ItsOwnEnd,
    /// The server's Linux crashed, and the second one brought the machine back.
    ACrash,
    /// The same, but its file says that the machine did not come back. What runs
    /// here is not taken for it then.
    ACrashItIsLostIn,
}

const BOTH: [After; 2] = [After::ItsOwnEnd, After::ACrash];

/// What the worker started again hears of the disks of `m`.
#[derive(Clone, Copy, PartialEq)]
enum Disks {
    Open,
    /// That they are open, but late: the worker looked at the machine, ended
    /// and was started once more before.
    Late,
    /// That there are some, and never that they are open.
    Shut,
    /// Nothing: there is no storage server.
    Unheard,
}

/// The phases that the worker started again said of `m`, whether the view still
/// has it arriving, whether the file of this worker's own record still names
/// it, what the worker says to the one that `m` left, which asks it to run the
/// machine, and what it says when it is asked whether the machine runs here.
struct Found {
    said: Vec<Phase>,
    arriving: bool,
    kept: bool,
    told_to_run: Result<(), String>,
    runs: Answer,
}

/// Every machine that runs in a vmm ends by itself. Whether there was one.
fn ends_itself(processes: &FakeProcesses) -> bool {
    let mut ended = false;
    for (_, vmm) in processes.running.lock().unwrap().values() {
        if let Some((_, phase)) = &mut vmm.0.lock().unwrap().holding
            && *phase == i32::from(machine::Phase::Running)
        {
            *phase = machine::Phase::Stopped.into();
            ended = true;
        }
    }
    ended
}

/// What a worker started again finds of machine `m`, which ran here and `was`
/// what that says, with the view switched here meanwhile: `m` still arriving
/// from worker-9, and this worker's own record keeping it as on its way here
/// and never run here when `kept_arriving`. That record names one more machine
/// then, `n`, whose move here is called off once the worker had time to find
/// `m`: so the worker writes the record anew. Answers once `settle_s` seconds
/// passed or `m` is no longer arriving.
async fn started_again(
    after: After,
    was: Was,
    kept_arriving: bool,
    disks: Disks,
    settle_s: u64,
) -> Found {
    let directory = tempfile::tempdir().unwrap();
    let raised = directory.path().join("raised");
    std::fs::create_dir(&raised).unwrap();
    let records = |boot: &str| {
        (after != After::ItsOwnEnd).then(|| Records::new(raised.clone(), boot.into(), false))
    };
    let local = Arc::new(
        Local::open(
            "worker-0".into(),
            directory.path().join("record.json"),
            || State::new(64 * MIB, Vec::new()),
        )
        .unwrap(),
    );
    let serving_stop = CancellationToken::new();
    let link_at = directory.path().join("link.sock");
    let here: Arc<Mutex<Here>> = Arc::default();
    let serving = {
        let (at, stop, storage) = (
            link_at.clone(),
            serving_stop.clone(),
            FakeStorage {
                cluster: local.clone(),
                kept: Arc::default(),
                here: here.clone(),
                lives: Arc::default(),
            },
        );
        tokio::spawn(async move {
            virtax_program::serve_unix(
                tonic::transport::Server::builder().add_service(StorageLinkServer::new(storage)),
                &at,
                stop,
            )
            .await
        })
    };
    let memory = FakeMemory::default();
    let processes = Arc::new(FakeProcesses::default());
    let start = |boot: &str, sockets: Sockets| {
        let parts = Parts {
            cluster: local.clone(),
            link: Link::open(link_at.clone(), local.clone()),
            memory: Arc::new(memory.clone()),
            processes: processes.clone(),
            paths: Paths {
                vmm: "virtax-vmm".into(),
                vmms: directory.path().join("vmm"),
                blocks: directory.path().join("blocks.sock"),
                held: directory.path().join("held.json"),
                taps: "vx".into(),
            },
            spare: 1,
            sockets,
            maker: None,
            network: None,
            nets: nets(),
        };
        Worker::taking_back(records(boot), parts).unwrap()
    };
    want(
        &local,
        Want::Volume {
            volume: "m.root".into(),
            size: 64 * MIB,
            over: Vec::new(),
        },
    )
    .await;
    want(
        &local,
        Want::Create {
            machine: "m".into(),
            shape: Shape {
                cpus: 1,
                memory: 64 * MIB,
                boot: "root".into(),
                nets: Vec::new(),
            },
            boot: Boot::Kernel {
                kernel: "/kernel".into(),
                command_line: String::new(),
                assets: None,
            },
            disks: vec![Disk {
                name: "root".into(),
                volume: "m.root".into(),
            }],
            begin: None,
        },
    )
    .await;
    let stop = CancellationToken::new();
    let working = tokio::spawn(start(BEFORE, Sockets::default()).work(stop.clone()));
    want(&local, phase_of("m", Phase::Running)).await;
    let to_be = |phase| Want::Want {
        machine: "m".into(),
        phase,
    };
    if matches!(was, Was::Paused | Was::ToRun | Was::ToRunAndEnd) {
        want(&local, to_be(Phase::Paused)).await;
        want(&local, phase_of("m", Phase::Paused)).await;
    }
    stop.cancel();
    working.await.unwrap().unwrap();

    switched_here(&local, "m");
    let record = directory.path().join("arriving.json");
    let named =
        || -> Vec<String> { serde_json::from_slice(&std::fs::read(&record).unwrap()).unwrap() };
    if kept_arriving {
        std::fs::write(&record, br#"["m","n"]"#).unwrap();
        local
            .change(|state| {
                let mut other = state.machines[&MachineId::from("m")].clone();
                other.disks.clear();
                other.regions.clear();
                (other.on, other.arriving) = (Some("worker-9".into()), None);
                other.moving = Some("worker-0".into());
                state.machines.insert("n".into(), other);
            })
            .unwrap();
    }
    if after != After::ItsOwnEnd {
        let lost = after == After::ACrashItIsLostIn;
        let came_back = Record {
            machine: "m".into(),
            mode: "keep".into(),
            from: BEFORE.into(),
            boot: NOW.into(),
            owner: None,
            until: Until::Stop,
            why: lost.then(|| "processor 1 has no notes".into()),
            socket: None,
            handed_out: false,
        };
        let file = serde_json::to_vec(&came_back).unwrap();
        std::fs::write(raised.join("m.json"), file).unwrap();
    }
    let mut serving = Some(serving);
    if matches!(disks, Disks::Late | Disks::Shut) {
        here.lock().unwrap().warmed.clear();
    }
    if disks == Disks::Unheard {
        serving_stop.cancel();
        // ignored: how the server that is no more ended is not what is tested
        let _ = serving.take().unwrap().await;
    }
    let ordered = match was {
        Was::ToBePaused => Some(Phase::Paused),
        Was::ToRun | Was::ToRunAndEnd => Some(Phase::Running),
        Was::StoppedMeanwhile => Some(Phase::Stopped),
        Was::Running | Was::Paused | Was::ToBeStopped | Was::EndsItself | Was::NotAgreed => None,
    };
    if let Some(phase) = ordered {
        want(&local, to_be(phase)).await;
    }
    let before = told(&local, "m").len();
    local.drop_transitions(was == Was::NotAgreed);
    if was == Was::ToRunAndEnd {
        processes.starts.keeping.lock().unwrap().resume_takes = Duration::from_secs(3);
    }
    let begin = || {
        let sockets = Sockets::default();
        let stop = CancellationToken::new();
        let (asking, asked) = mpsc::channel(1);
        let guests = runs::Runs::default();
        let again = start(NOW, sockets.clone())
            .with_runs(guests.clone())
            .answering(asked);
        let working = tokio::spawn(again.work(stop.clone()));
        (sockets, stop, asking, guests, working)
    };
    // Whether it takes the machine for its own, and time to look at it then.
    let finds = async |sockets: &Sockets| {
        if was == Was::StoppedMeanwhile {
            return; // It can be gone before one sees that it was found.
        }
        let found = tokio::time::timeout(Duration::from_secs(10), async {
            while !sockets.read().unwrap().contains_key(&MachineId::from("m")) {
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        });
        assert_eq!(found.await.is_ok(), after != After::ACrashItIsLostIn);
        tokio::time::sleep(Duration::from_secs(1)).await;
    };
    let (sockets, mut stop, mut asking, mut guests, mut working) = begin();
    finds(&sockets).await;
    if kept_arriving {
        local
            .change(|state| {
                state
                    .machines
                    .get_mut(&MachineId::from("n"))
                    .unwrap()
                    .moving = None;
            })
            .unwrap();
        soon("the record is written without the other one", || {
            !named().contains(&String::from("n"))
        })
        .await;
    }
    match was {
        Was::ToBeStopped => {
            want(&local, to_be(Phase::Stopped)).await;
        }
        Was::EndsItself => assert!(ends_itself(&processes)),
        Was::ToRunAndEnd => {
            soon("it runs, and ends", || ends_itself(&processes)).await;
            assert_eq!(told(&local, "m").len(), before, "it is still being let run");
        }
        _ => {}
    }
    if was == Was::NotAgreed {
        assert_eq!(told(&local, "m")[before..], [Phase::Running]);
        local.says_itself(|state| {
            state
                .machines
                .get_mut(&MachineId::from("m"))
                .unwrap()
                .arriving = None;
        });
    }
    if disks == Disks::Late {
        stop.cancel();
        working.await.unwrap().unwrap();
        let sockets;
        (sockets, stop, asking, guests, working) = begin();
        finds(&sockets).await;
        assert_eq!(told(&local, "m").len(), before, "its disks are not open");
        let live = local.state().volumes[&VolumeName::from("m.root")]
            .live
            .clone();
        let open = wire::told::Told::Warm(wire::TellWarm {
            volume: "m.root".into(),
            live: live.map(|live| live.0).unwrap_or_default(),
            held: false,
        });
        let talking = here.lock().unwrap().talking.clone();
        talking
            .expect("the storage server talks to the worker")
            .send(super::told(open))
            .await
            .unwrap();
    }
    let _ = tokio::time::timeout(
        Duration::from_secs(settle_s),
        no_longer_arriving(&local, "m"),
    )
    .await;
    if was == Was::ToRunAndEnd {
        soon("it is said to have ended", || {
            told(&local, "m").last() == Some(&Phase::Stopped)
        })
        .await;
    }
    // The worker has seen by then what the cluster has.
    tokio::time::sleep(Duration::from_millis(500)).await;
    let said = told(&local, "m")[before..].to_vec();
    let still = arriving(&local, "m").is_some();
    let runs = runs::answer(&guests, &MachineId::from("m"), None, false);
    let (ran, told_to_run) = tokio::sync::oneshot::channel();
    // ignored: a run is answered in `ran`
    let (answer, _) = tokio::sync::oneshot::channel();
    let run = crate::peers::Asked::Run {
        machine: "m".into(),
        sends_again: false,
        ran,
    };
    asking
        .send(crate::peers::Asking {
            asked: run,
            answer,
            since: Instant::now(),
        })
        .await
        .unwrap();
    let told_to_run = tokio::time::timeout(Duration::from_secs(5), told_to_run)
        .await
        .map_err(|_| String::from("no answer yet"))
        .and_then(|told| told.unwrap().map(drop).map_err(|not| format!("{not:?}")));
    stop.cancel();
    working.await.unwrap().unwrap();
    serving_stop.cancel();
    if let Some(serving) = serving {
        let _ = serving.await;
    }
    let kept = kept_arriving && named().contains(&String::from("m"));
    Found {
        said,
        arriving: still,
        kept,
        told_to_run,
        runs,
    }
}

/// This worker started again after the machine ran here and before it said
/// so: the machine it finds running here, still arriving in the view, is
/// said to run here then.
#[tokio::test]
async fn a_machine_found_running_after_a_start_again_is_said_to_run_here_while_it_arrives() {
    for after in BOTH {
        let found = started_again(after, Was::Running, false, Disks::Open, 10).await;
        assert_eq!(
            (found.said, found.arriving),
            (vec![Phase::Running], false),
            "{after:?}"
        );
    }
}

/// A machine this worker keeps as on its way here and never run here, whose
/// vmm a start again finds holding it paused, as the view has it, is never
/// said to be held paused here: the worker it left holds it still, and it
/// stays arriving.
#[tokio::test]
async fn a_machine_kept_as_never_run_here_found_held_paused_after_a_start_again_is_never_said_here()
{
    for after in BOTH {
        let found = started_again(after, Was::Paused, true, Disks::Open, 3).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (Vec::new(), true, true),
            "{after:?}"
        );
        let not = found.told_to_run.unwrap_err();
        assert!(
            not.contains("making sure of its disks first"),
            "{after:?}: {not}"
        );
        assert_eq!(found.runs, Answer::CannotTell, "{after:?}");
    }
}

/// A server's Linux can end in the moment after the machine began to run here
/// and before this worker took it out of its own record of machines on their
/// way here. What runs here has run here: it is said so, and the record goes.
#[tokio::test]
async fn a_machine_that_runs_is_said_to_run_here_though_it_is_kept_as_never_run_here() {
    for after in BOTH {
        let found = started_again(after, Was::Running, true, Disks::Open, 10).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (vec![Phase::Running], false, false),
            "{after:?}"
        );
    }
}

/// The worker that it left asks this one to run it, and keeps its own copy
/// until the answer is that it runs.
#[tokio::test]
async fn the_worker_that_a_machine_left_is_answered_that_it_runs_though_it_was_kept_as_never_run() {
    for after in BOTH {
        let found = started_again(after, Was::Running, true, Disks::Open, 10).await;
        assert_eq!(
            (found.told_to_run, found.runs),
            (Ok(()), Answer::Runs),
            "{after:?}"
        );
    }
}

/// Once the cluster is told, the machine can be moved, captured and copied. So
/// it is not told while this worker does not hear that the disks are open.
/// Until then the file names the machine, for a worker started again, and the
/// worker it left is refused: it keeps its copy, for if this server ends for
/// good while the cluster does not know that the machine ran here.
#[tokio::test]
async fn a_machine_kept_as_never_run_here_is_not_said_to_run_here_before_its_disks_are_open() {
    for after in BOTH {
        let found = started_again(after, Was::Running, true, Disks::Unheard, 3).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (Vec::new(), true, true),
            "{after:?}"
        );
        let not = found.told_to_run.unwrap_err();
        assert!(
            not.contains("making sure of its disks first"),
            "{after:?}: {not}"
        );
        assert_eq!(found.runs, Answer::CannotTell, "{after:?}");
    }
}

/// This worker's own word that the machine runs here is not enough: the
/// cluster may never agree to it, when this server ends for good before.
#[tokio::test]
async fn the_worker_that_a_machine_left_is_refused_until_the_cluster_agreed_that_it_runs_here() {
    for after in BOTH {
        let found = started_again(after, Was::NotAgreed, true, Disks::Open, 3).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (vec![Phase::Running], false, true),
            "{after:?}"
        );
        let not = found.told_to_run.unwrap_err();
        assert!(
            not.contains("making sure of its disks first"),
            "{after:?}: {not}"
        );
        assert_eq!(found.runs, Answer::CannotTell, "{after:?}");
    }
}

/// Also by a worker that was started again once more after the one that found
/// it running: that one does not tell it before either.
#[tokio::test]
async fn a_machine_kept_as_never_run_here_is_said_to_run_here_once_its_disks_are_open() {
    for after in BOTH {
        let found = started_again(after, Was::Running, true, Disks::Late, 10).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (vec![Phase::Running], false, false),
            "{after:?}"
        );
    }
}

/// Its owner can pause it before its disks are open here. Told that it is
/// paused here, the cluster has it here, and nothing is told after that. It
/// ran here until then, so this worker's own record has lost it too.
#[tokio::test]
async fn a_machine_that_ran_and_is_paused_here_is_not_kept_as_never_run_here() {
    for after in BOTH {
        let found = started_again(after, Was::ToBePaused, true, Disks::Unheard, 10).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (vec![Phase::Paused], false, false),
            "{after:?}"
        );
        assert_eq!(
            (found.told_to_run, found.runs),
            (Ok(()), Answer::Runs),
            "{after:?}"
        );
    }
}

/// One that is held paused here may not have run here yet. Once its owner
/// lets it run it has, and the record goes.
#[tokio::test]
async fn a_machine_held_paused_here_that_is_let_run_is_not_kept_as_never_run_here() {
    for after in BOTH {
        let found = started_again(after, Was::ToRun, true, Disks::Open, 10).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (vec![Phase::Running], false, false),
            "{after:?}"
        );
        assert_eq!(
            (found.told_to_run, found.runs),
            (Ok(()), Answer::Runs),
            "{after:?}"
        );
    }
}

/// Also when it ends before a look finds it running.
#[tokio::test]
async fn a_machine_that_ends_as_it_is_let_run_is_not_taken_for_one_that_never_ran_here() {
    for after in BOTH {
        let found = started_again(after, Was::ToRunAndEnd, true, Disks::Open, 10).await;
        assert_eq!(
            (found.said, found.arriving, found.kept),
            (vec![Phase::Running, Phase::Stopped], false, false),
            "{after:?}"
        );
    }
}

/// It can end by itself, or be stopped, before its disks are open here. It ran
/// here, so it is told to be stopped, as any other.
#[tokio::test]
async fn a_machine_that_ran_and_ends_is_not_taken_for_one_that_never_ran_here() {
    for after in BOTH {
        for was in [Was::EndsItself, Was::ToBeStopped, Was::StoppedMeanwhile] {
            let found = started_again(after, was, true, Disks::Shut, 10).await;
            assert_eq!(
                (found.said, found.arriving, found.kept),
                (vec![Phase::Stopped], false, false),
                "{after:?}, {was:?}"
            );
        }
    }
}

/// One whose file says that it did not come back is not this worker's. What
/// runs here is left alone, and the worker that the machine left is refused.
#[tokio::test]
async fn a_machine_whose_file_says_that_it_is_lost_is_not_taken_for_one_that_ran_here() {
    let lost = After::ACrashItIsLostIn;
    let found = started_again(lost, Was::Running, true, Disks::Open, 3).await;
    assert_eq!(
        (found.said, found.arriving, found.kept),
        (Vec::new(), true, true)
    );
    assert!(found.told_to_run.is_err());
    assert_eq!(found.runs, Answer::CannotTell);
}
