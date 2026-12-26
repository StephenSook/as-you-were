//! A worker a machine is moving to started again after the machine's last
//! came, while the vmm built ahead for it holds what was sent and the machine
//! has never run here: the gate's restart of a move's destination.

use super::prepared::{prepared, vmms};
use super::*;

fn built() -> vmm::AsBuilt {
    vmm::AsBuilt {
        memory: 64 * MIB,
        room_cpus: 1,
        room_memory: 64 * MIB,
        queues: 1,
        present: vec![0],
        ..Default::default()
    }
}

/// The worker started again over the same vmms, files, cluster and storage
/// server's record of what was ordered.
struct Restarted {
    stop: CancellationToken,
    working: tokio::task::JoinHandle<anyhow::Result<()>>,
    client: crate::proto::workers_client::WorkersClient<tonic::transport::Channel>,
}

impl Restarted {
    async fn end(self) {
        self.stop.cancel();
        let _ = self.working.await;
    }
}

/// What a worker that starts after `coming`'s finds here.
fn parts(coming: &Coming, link: std::path::PathBuf) -> Parts<Local, FakeProcesses> {
    let directory = coming._directory.path();
    Parts {
        cluster: coming.local.clone(),
        link: Link::open(link, coming.local.clone()),
        memory: Arc::new(coming.memory.clone()),
        processes: coming.processes.clone(),
        paths: Paths {
            vmm: "virtax-vmm".into(),
            vmms: directory.join("vmm"),
            blocks: directory.join("blocks.sock"),
            held: directory.join("held.json"),
            taps: "vx".into(),
        },
        spare: 0,
        sockets: Sockets::default(),
        maker: None,
        network: None,
        nets: nets(),
    }
}

/// Stops `coming`'s worker and starts it again; `before_start` sees it with no
/// worker running, so what it changes is found by the restarted worker's first
/// pass and by no pass of the one before.
async fn restart(coming: &mut Coming, before_start: impl FnOnce(&Coming)) -> Restarted {
    restart_keeping(coming, BTreeMap::new(), before_start).await
}

/// The same with a storage server that has the state of these points.
async fn restart_keeping(
    coming: &mut Coming,
    kept: BTreeMap<String, Vec<u8>>,
    before_start: impl FnOnce(&Coming),
) -> Restarted {
    coming.stop.cancel();
    (&mut coming.working).await.unwrap().unwrap();
    let directory = coming._directory.path().to_owned();
    before_start(coming);
    let stop = CancellationToken::new();
    let storage = FakeStorage {
        cluster: coming.local.clone(),
        kept: Arc::new(Mutex::new(kept)),
        here: coming.here.clone(),
        lives: Arc::default(),
    };
    let link = directory.join("link-again.sock");
    {
        let (at, stop) = (link.clone(), stop.clone());
        tokio::spawn(async move {
            virtax_program::serve_unix(
                tonic::transport::Server::builder().add_service(StorageLinkServer::new(storage)),
                &at,
                stop,
            )
            .await
        });
    }
    let (peers, asked) = crate::peers::peers();
    let at = directory.join("workers-again.sock");
    {
        let (at, stop) = (at.clone(), stop.clone());
        tokio::spawn(async move {
            virtax_program::serve_unix(
                tonic::transport::Server::builder()
                    .add_service(crate::proto::workers_server::WorkersServer::new(peers)),
                &at,
                stop,
            )
            .await
        });
    }
    let worker = Worker::taking_back(coming.raised.clone(), parts(coming, link))
        .unwrap()
        .answering(asked)
        .with_runs(crate::work::runs::Runs::default())
        .unwrap();
    let working = tokio::spawn(worker.work(stop.clone()));
    tokio::time::timeout(Duration::from_secs(10), async {
        while std::os::unix::net::UnixStream::connect(&at).is_err() {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    })
    .await
    .expect("the workers' socket listens");
    Restarted {
        stop,
        working,
        client: crate::proto::workers_client::WorkersClient::new(virtax_program::unix_channel(at)),
    }
}

/// The switch is agreed: the machine is on this worker, arriving from
/// worker-0, its disk open here, as the cluster's second rules have it.
pub(super) fn switched(coming: &Coming) {
    coming
        .local
        .change(|state| {
            if let Some(m) = state.machines.get_mut(&MachineId::from("m")) {
                m.on = Some("worker-1".into());
                m.moving = None;
                m.from = None;
                m.phase = Phase::Running;
                m.wanted = Phase::Running;
                m.arriving = Some("worker-0".into());
            }
            if let Some(volume) = state.volumes.get_mut(&VolumeName::from("m.root")) {
                volume.open = Some("worker-1".into());
                volume.held = Some("worker-1".into());
            }
        })
        .unwrap();
}

/// The machine's tap here.
fn tap() -> String {
    crate::vmm::tap_name("vx", "m", "eth0")
}

/// How the worker found what it found after it started again.
#[derive(Clone, Copy)]
struct Found {
    /// The switch was agreed before its first pass, not after it.
    agreed_first: bool,
    /// What it holds of the machine names its disk, as once a start began.
    disk_held: bool,
    /// The vmm built ahead does not say so, as a vmm of a build before.
    prepared_unsaid: bool,
}

/// What it holds of the machine, as it kept it, naming the machine's disk.
fn naming_the_disk(directory: &std::path::Path) {
    let path = directory.join("held.json");
    let mut held: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&path).unwrap_or_else(|_| b"{}".to_vec()))
            .expect("what the worker holds");
    let entry = held
        .as_object_mut()
        .expect("machines by name")
        .entry("m")
        .or_insert_with(|| serde_json::json!({"regions": [], "taps": []}));
    entry["volumes"] = serde_json::json!(["m.root"]);
    std::fs::write(&path, serde_json::to_vec(&held).unwrap()).expect("written");
}

/// The gate's case: what was sent came, the vmm kept for the machine is built
/// ahead, and this worker starts again before the machine runs here.
async fn the_gates_restart(found: Found) {
    let Found {
        agreed_first,
        disk_held,
        prepared_unsaid,
    } = found;
    let mut coming = coming_built(Some(built())).await;
    coming
        .local
        .change(|state| {
            if let Some(m) = state.machines.get_mut(&MachineId::from("m")) {
                m.wanted = Phase::Running;
            }
        })
        .unwrap();
    coming.sent().await;
    prepared(&coming.processes).await;
    assert!(coming.processes.taps.lock().unwrap().contains(&tap()));
    assert!(
        !coming.memory.0.lock().unwrap().regions.is_empty(),
        "what was sent is in a region before the restart"
    );
    let mut restarted = restart(&mut coming, |stopped| {
        if agreed_first {
            switched(stopped);
        }
        stopped
            .processes
            .prepared_unsaid
            .store(prepared_unsaid, std::sync::atomic::Ordering::SeqCst);
        if disk_held {
            naming_the_disk(stopped._directory.path());
        }
    })
    .await;
    tokio::time::sleep(Duration::from_millis(500)).await;
    if !agreed_first {
        switched(&coming);
    }
    let volume = String::from("m.root");
    let said = tokio::time::timeout(Duration::from_secs(10), async {
        loop {
            let told = restarted
                .client
                .run(crate::proto::RunRequest {
                    machine: "m".into(),
                    at: coming.local.position(),
                    ..Default::default()
                })
                .await;
            match told {
                Err(status) if status.message().contains("not here any more") => {
                    return status.message().to_owned();
                }
                Ok(_) => panic!("it never says that it runs the machine"),
                Err(_) => tokio::time::sleep(Duration::from_millis(20)).await,
            }
        }
    })
    .await
    .expect("asked to run it, it says what was sent is gone");
    let _ended = tokio::time::timeout(Duration::from_secs(10), async {
        while !(vmms(&coming.processes).is_empty()
            && !coming.processes.taps.lock().unwrap().contains(&tap())
            && coming.memory.0.lock().unwrap().regions.is_empty())
        {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await;
    let machine = coming.local.state().machines[&MachineId::from("m")].clone();
    assert_eq!(
        (machine.phase, machine.wanted, machine.on.clone()),
        (Phase::Running, Phase::Running, Some("worker-1".into())),
        "never reported stopped: {said}"
    );
    {
        let here = coming.here.lock().unwrap();
        // Given up here it may be (a GiveUp of what this worker's storage
        // server does not hold touches nothing, and is how a worker started
        // again makes sure no TakeOver of an earlier run of it is still
        // running), never dropped, taken over or resumed.
        assert!(
            !here.dropped.contains(&volume)
                && !here
                    .disks
                    .iter()
                    .any(|(what, of)| { matches!(*what, "take over" | "resume") && *of == volume }),
            "its disk is neither dropped, taken over nor resumed here: {:?} {:?}",
            here.dropped,
            here.disks
        );
    }
    assert!(
        vmms(&coming.processes).is_empty(),
        "the vmm built ahead is ended: {:?}",
        vmms(&coming.processes)
    );
    assert!(
        !coming.processes.taps.lock().unwrap().contains(&tap()),
        "nothing of it stays on the host: its tap is removed"
    );
    assert!(
        std::fs::read_to_string(coming._directory.path().join("arriving.json"))
            .unwrap_or_default()
            .contains("\"m\""),
        "it is still kept as arriving here"
    );
    let regions: Vec<RegionName> = coming
        .memory
        .0
        .lock()
        .unwrap()
        .regions
        .keys()
        .cloned()
        .collect();
    assert_eq!(regions, Vec::<RegionName>::new(), "nor its regions");
    #[allow(
        clippy::needless_update,
        reason = "the request names only what this test means; fields added later stay at their defaults"
    )]
    let again = crate::proto::ExpectRequest {
        attempt: "again".into(),
        machine: "m".into(),
        from: "worker-0".into(),
        built: Some(built()),
        ..Default::default()
    };
    restarted
        .client
        .expect(again)
        .await
        .expect("sent again, it is expected again");
    restarted
        .client
        .pages(tokio_stream::iter(vec![page(0, 0xab)]))
        .await
        .expect("the pages are held");
    restarted
        .client
        .last(tokio_stream::iter(last(&[9, 9], 4096, 0xcd)))
        .await
        .expect("the last is taken");
    let ran = tokio::time::timeout(
        Duration::from_secs(20),
        restarted.client.run(crate::proto::RunRequest {
            machine: "m".into(),
            at: coming.local.position(),
            ..Default::default()
        }),
    )
    .await
    .expect("the run is answered");
    assert!(ran.is_ok(), "sent again, it runs here: {ran:?}");
    restarted.end().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_destination_started_again_after_the_last_with_the_switch_agreed_never_stops_the_machine()
{
    the_gates_restart(Found {
        agreed_first: true,
        disk_held: false,
        prepared_unsaid: false,
    })
    .await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_destination_started_again_after_the_last_before_the_switch_never_stops_the_machine() {
    the_gates_restart(Found {
        agreed_first: false,
        disk_held: false,
        prepared_unsaid: false,
    })
    .await;
}

/// Let go before the switch is agreed, what it holds of a machine on its way
/// here that never ran here orders no drop of its disks, even when it names
/// them: the arm an upgrade can still meet.
#[tokio::test(flavor = "multi_thread")]
async fn a_machine_on_its_way_here_let_go_at_a_start_again_never_has_its_disks_dropped() {
    the_gates_restart(Found {
        agreed_first: false,
        disk_held: true,
        prepared_unsaid: false,
    })
    .await;
}

/// A vmm built ahead of a build that does not say so reads as a machine
/// stopped here: it is ended all the same, never reported stopped, its disks
/// never let go here.
#[tokio::test(flavor = "multi_thread")]
async fn a_vmm_built_ahead_that_does_not_say_so_never_stops_the_machine() {
    the_gates_restart(Found {
        agreed_first: true,
        disk_held: false,
        prepared_unsaid: true,
    })
    .await;
}

/// The same, let go before the switch is agreed, its held disk named.
#[tokio::test(flavor = "multi_thread")]
async fn a_vmm_built_ahead_that_does_not_say_so_let_go_before_the_switch_never_drops_its_disks() {
    the_gates_restart(Found {
        agreed_first: false,
        disk_held: true,
        prepared_unsaid: true,
    })
    .await;
}

/// The worker said that it does not run a machine which moved here by a point,
/// and the worker that the machine left has it brought back on that word. The
/// file of that word does not read when the next worker starts: it does not
/// start then, and one that brings machines back has read it before it does
/// anything for them. It starts once the file reads, and keeps to its word.
/// Without the file it never said so, and the machine is started.
#[tokio::test]
async fn no_worker_starts_while_what_it_said_not_to_run_does_not_read() {
    for raises in [true, false] {
        for said in [true, false] {
            let mut coming = coming_to(None, |_| {}, None, raises).await;
            let file = coming._directory.path().join("said-not.json");
            let kept = BTreeMap::from([("m.moved".to_owned(), vec![4, 2])]);
            let restarted = restart_keeping(&mut coming, kept, |stopped| {
                placed_with_its_point(stopped);
                let starts = || {
                    let link = stopped._directory.path().join("none.sock");
                    let runs = crate::work::runs::Runs::default();
                    Worker::taking_back(stopped.raised.clone(), parts(stopped, link))
                        .and_then(|worker| worker.with_runs(runs))
                        .map(drop)
                };
                let whole = format!("{{\"m\":{{\"at\":{}}}}}", stopped.local.position());
                for broken in ["", &whole[..5], "[]", "7", "null"] {
                    std::fs::write(&file, broken).unwrap();
                    let why = starts().err().map(|error| format!("{error:#}"));
                    let why = why.expect(broken);
                    assert!(why.contains(&*file.to_string_lossy()), "{why}");
                }
                std::fs::remove_file(&file).unwrap();
                starts().expect("without the file it promised nothing");
                if said {
                    std::fs::write(&file, &whole).unwrap();
                    let link = stopped._directory.path().join("none.sock");
                    let worker =
                        Worker::taking_back(stopped.raised.clone(), parts(stopped, link)).unwrap();
                    std::fs::write(&file, "{}").unwrap();
                    let runs = crate::work::runs::Runs::default();
                    drop(worker.with_runs(Arc::clone(&runs)).unwrap());
                    let takes = crate::work::runs::takes(&runs, &MachineId::from("m"));
                    assert_eq!(takes.is_err(), raises, "as it read when it began");
                    std::fs::write(&file, whole).unwrap();
                }
            })
            .await;
            let it_runs = || coming.processes.ran() > 0;
            if said {
                super::super::raised::soon("it says why it is not started", || {
                    crate::waiting::reason(&MachineId::from("m"), crate::waiting::Source::Worker)
                        .is_some_and(|why| why.contains("said it does not run the machine"))
                })
                .await;
                assert!(!it_runs());
            } else {
                super::super::raised::soon("it is started from its point", it_runs).await;
            }
            restarted.end().await;
        }
    }
}

/// The machine is placed here with the point that it came with, and has not run
/// here yet.
fn placed_with_its_point(stopped: &Coming) {
    stopped.agreed(Phase::Running);
    let change = |state: &mut State| {
        let point = state.points.get_mut(&PointId::from("m.moved")).unwrap();
        (point.ready, point.kept_in_pool) = (true, true);
        for layer in ["m.base", "m.last"] {
            let whole = crate::state::MemoryLayer {
                size: 64 * MIB,
                segments: Vec::new(),
                whole: true,
                here: BTreeSet::new(),
            };
            state.memory.insert(MemoryLayerName::from(layer), whole);
        }
        let its = state.machines.get_mut(&MachineId::from("m")).unwrap();
        (its.phase, its.arriving) = (Phase::Running, Some("worker-0".into()));
        let volume = state.volumes.get_mut(&VolumeName::from("m.root")).unwrap();
        (volume.open, volume.held) = (Some("worker-1".into()), Some("worker-1".into()));
    };
    stopped.local.change(change).unwrap();
}

/// A machine was switched here with no point, and the worker ended before it
/// ran. The list that names it does not read when the next worker starts: it
/// does not start then, whether it brings machines back or not, since the
/// machine could be started from its disks while the worker it left has its
/// memory. It starts once the list reads, and does not run what it lost.
#[tokio::test]
async fn no_worker_starts_while_the_list_of_what_came_does_not_read() {
    for raises in [true, false] {
        for built in [None, Some(built())] {
            let prepares = built.is_some();
            let wanted = |state: &mut State| {
                let its = state.machines.get_mut(&MachineId::from("m")).unwrap();
                its.wanted = Phase::Running;
            };
            let mut coming = coming_to(built, wanted, None, raises).await;
            coming.sent().await;
            if prepares {
                prepared(&coming.processes).await;
            }
            let list = coming._directory.path().join("arriving.json");
            let mut restarted = restart(&mut coming, |stopped| {
                switched(stopped);
                let whole = std::fs::read(&list).unwrap();
                assert_eq!(whole, b"[\"m\"]");
                let starts = || {
                    let link = stopped._directory.path().join("none.sock");
                    Worker::taking_back(stopped.raised.clone(), parts(stopped, link)).map(drop)
                };
                for broken in ["", "[\"m", "{}", "[1]"] {
                    std::fs::write(&list, broken).unwrap();
                    let said = starts().err().map(|error| format!("{error:#}"));
                    let said = said.expect(broken);
                    assert!(said.contains(&*list.to_string_lossy()), "{said}");
                }
                std::fs::remove_file(&list).unwrap();
                std::fs::create_dir(&list).unwrap();
                assert!(starts().is_err(), "a folder");
                std::fs::remove_dir(&list).unwrap();
                starts().expect("no list is an empty one");
                std::fs::write(&list, whole).unwrap();
            })
            .await;
            let lost = said_lost(&mut restarted.client, coming.local.position()).await;
            assert_eq!(lost.code(), tonic::Code::NotFound, "{}", lost.message());
            assert_eq!(coming.processes.ran(), 0);
            restarted.end().await;
        }
    }
}
