//! What the cluster has written down of a worker whose host keeps a region
//! for its machines: three control nodes, and workers that report to them.

use std::sync::Mutex;

use virtax_cluster::NotProposed;
use virtax_cluster::apply::Outcome;
use virtax_cluster::proto::change::Change as Kind;
use virtax_cluster::proto::{self as cluster, Change, Member};
use virtax_machine::proto as model;

use super::*;
use crate::measure::{Kept, Region, with_region};

const MIB: u64 = 1 << 20;

/// Between two reports in these tests.
const EVERY: Duration = Duration::from_millis(50);

/// What virtax gives machines of a region of 1 GiB on a real server.
const GIB_FOR_MACHINES: u64 = 1_023_410_176;

/// A region as the module of a test's host has it.
#[derive(Clone)]
struct Module(Arc<Mutex<Region>>);

impl Module {
    fn new(pages: u64, free: u64) -> Self {
        Self(Arc::new(Mutex::new(Region { pages, free })))
    }

    fn has_free(&self, free: u64) {
        self.0.lock().unwrap().free = free;
    }

    fn said(&self) -> Region {
        *self.0.lock().unwrap()
    }
}

struct Reporting {
    real: Arc<Real>,
    learner: Learner,
    /// Ends what brings the cluster's state to this worker.
    following: CancellationToken,
}

struct Bench {
    keep: tempfile::TempDir,
    controls: Vec<Up>,
    /// Each time that the cluster wrote down the memory of a worker, as each
    /// control node heard it.
    written: Vec<Arc<Mutex<Vec<String>>>>,
    workers: Vec<Reporting>,
    stop: CancellationToken,
}

/// Keeps the name of each worker whose memory `cluster` agrees on.
fn listening(cluster: &virtax_cluster::Cluster) -> Arc<Mutex<Vec<String>>> {
    let written = Arc::new(Mutex::new(Vec::new()));
    let mut heard = cluster
        .repository()
        .subscribe()
        .expect("a copy of the state");
    let keeping = Arc::clone(&written);
    tokio::spawn(async move {
        while let Ok(agreed) = heard.recv().await {
            if let Some(Kind::Capacity(capacity)) = agreed.change.change {
                keeping.lock().unwrap().push(capacity.node);
            }
        }
    });
    written
}

impl Bench {
    /// Three control nodes at `first`, and `workers` workers after them.
    async fn up(first: u8, workers: u8) -> Self {
        let keep = tempfile::tempdir().unwrap();
        let common = common(first);
        let stop = CancellationToken::new();
        let mut controls = Vec::new();
        for n in 0..3 {
            controls.push(up(&common, n, keep.path()).await);
        }
        let written = controls.iter().map(|up| listening(&up.cluster)).collect();
        let mut bench = Self {
            keep,
            controls,
            written,
            workers: Vec::new(),
            stop,
        };
        for n in 0..workers {
            let (name, at) = (format!("worker-{n}"), at(first + 3 + n));
            let following = CancellationToken::new();
            let real = start_worker_named(&name, &common, at, bench.keep.path(), &following).await;
            let learner = worker_named(&name, at);
            joined_as(&*bench.leader().await, &learner, &real).await;
            bench
                .agree(Kind::Join(cluster::JoinNode {
                    name,
                    at: at.to_string(),
                    kind: cluster::NodeKind::Worker.into(),
                    applies: Some(virtax_cluster::APPLIES),
                    has: Some(model::Has {
                        architecture: model::Architecture::X8664 as i32,
                        interrupt_controllers: Vec::new(),
                    }),
                }))
                .await
                .expect("the worker joins");
            bench.workers.push(Reporting {
                real,
                learner,
                following,
            });
        }
        bench
    }

    async fn leader(&self) -> Arc<virtax_cluster::Cluster> {
        leading(&self.controls.iter().collect::<Vec<_>>()).await
    }

    /// Has the cluster agree on `kind`, or says why it refuses it. While one
    /// control node takes over from another there can be none that takes a
    /// change. Then it was not made, and is tried again.
    async fn agree(&self, kind: Kind) -> Result<(), String> {
        let change = Change { change: Some(kind) };
        let began = Instant::now();
        let outcome = loop {
            let leader = self.leader().await;
            match leader.proposer().propose(change.clone()).await {
                Err(NotProposed::NoLeader) if began.elapsed() < PATIENCE => {
                    tokio::time::sleep(EVERY).await;
                }
                proposed => break proposed.expect("the change is agreed").1,
            }
        };
        match outcome {
            Some(Outcome::Refused(refusal)) => Err(refusal.reason),
            _ => Ok(()),
        }
    }

    /// The host of worker `n` keeps the region of `module` from now on, and
    /// the worker reports as its program does, only more often.
    fn reports(&self, n: usize, module: &Module) {
        let module = module.clone();
        tokio::spawn(with_region(
            Arc::clone(&self.workers[n].real),
            self.stop.clone(),
            false,
            Arc::default(),
            EVERY,
            move || Kept::Region(module.said()),
        ));
    }

    async fn entry(&self, n: usize) -> Member {
        self.leader()
            .await
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Members>()
            .get(&format!("worker-{n}"))
            .cloned()
            .expect("the worker is a member")
    }

    /// Waits until the entry of worker `n` has the size and the use that its
    /// `module` says.
    async fn entry_follows(&self, n: usize, module: &Module) {
        let Region { pages, free } = module.said();
        let is = async {
            loop {
                let entry = self.entry(n).await;
                let now = (entry.memory_total, entry.memory_in_use);
                if now == (Some(pages), Some(pages - free)) {
                    return;
                }
                tokio::time::sleep(EVERY).await;
            }
        };
        if tokio::time::timeout(PATIENCE, is).await.is_err() {
            let entry = self.entry(n).await;
            panic!(
                "the entry of worker-{n} has {:?} of {:?} in use, and its host {} of {pages}",
                entry.memory_in_use,
                entry.memory_total,
                pages - free
            );
        }
    }

    /// Makes machine `id` with `memory` where the cluster finds room for it:
    /// the worker that it is on.
    async fn machine(&self, id: &str, memory: u64) -> String {
        let disk = format!("dsk-{id}");
        self.agree(Kind::CreateDisk(cluster::CreateDisk {
            id: disk.clone(),
            size: 1 << 30,
            live: format!("{disk}-live"),
            base: format!("{disk}-base"),
            ..Default::default()
        }))
        .await
        .expect("the disk is made");
        self.reported(cluster::reported::Reported::Ready(cluster::ReadyDisk {
            disk: disk.clone(),
            size: 0,
            says: None,
        }))
        .await;
        let made = Kind::CreateMachine(cluster::CreateMachine {
            id: id.to_owned(),
            start: Some(model::Start {
                from: Some(model::start::From::Efi(model::FromEfi {
                    architecture: None,
                    disk,
                    size: Some(model::Size {
                        cpus: 1,
                        memory,
                        most: None,
                    }),
                })),
            }),
            ..Default::default()
        });
        let began = Instant::now();
        while let Err(why) = self.agree(made.clone()).await {
            assert!(
                began.elapsed() < PATIENCE,
                "the cluster refuses {id} for {PATIENCE:?}: {why}; worker-0 has {:?} of {:?} in use there",
                self.entry(0).await.memory_in_use,
                self.entry(0).await.memory_total
            );
            tokio::time::sleep(EVERY).await;
        }
        let on = self
            .leader()
            .await
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Machines>()
            .get(&String::from(id))
            .and_then(|placed| placed.on.clone())
            .expect("the machine is on a worker");
        self.came_to(id, &on, model::Phase::Running).await;
        on
    }

    /// Stops the machine `id` on `worker` and removes it.
    async fn gone(&self, id: &str, worker: &str) {
        self.agree(Kind::StopMachine(cluster::StopMachine {
            machine: id.to_owned(),
            force: true,
            grace: 0,
        }))
        .await
        .expect("the machine is to stop");
        self.came_to(id, worker, model::Phase::Stopped).await;
        self.agree(Kind::RemoveMachine(cluster::RemoveMachine {
            machine: id.to_owned(),
        }))
        .await
        .expect("the machine is removed");
    }

    /// `worker` says that the machine `id` runs, or that it stopped.
    async fn came_to(&self, id: &str, worker: &str, phase: model::Phase) {
        self.reported(cluster::reported::Reported::Transition(
            cluster::Transition {
                machine: id.to_owned(),
                to: phase as i32,
                on: worker.to_owned(),
            },
        ))
        .await;
    }

    async fn reported(&self, reported: cluster::reported::Reported) {
        self.agree(Kind::Reported(cluster::Reported {
            reported: Some(reported),
            ..Default::default()
        }))
        .await
        .expect("the report is taken");
    }

    /// How often the memory of worker `n` was written down, as control node
    /// `control` heard it.
    fn written(&self, control: usize, n: usize) -> usize {
        let name = format!("worker-{n}");
        let written = self.written[control].lock().unwrap();
        written.iter().filter(|node| **node == name).count()
    }

    async fn over(self) {
        self.stop.cancel();
        for worker in &self.workers {
            worker.following.cancel();
        }
        for control in &self.controls {
            down(control).await;
        }
    }
}

/// What a worker told while virtax alone ran on its server.
fn whole_server() -> Usage {
    Usage {
        memory_total: 5_151_420_416,
        memory_in_use: Some(794_775_552),
        memory_reclaimable: Some(485_494_784),
        ..usage()
    }
}

/// Two servers that virtax ran on before ours was installed. The region of
/// one is empty and that of the other one full.
#[tokio::test(flavor = "multi_thread")]
async fn a_server_that_got_a_region_takes_a_machine_of_half_of_it_also_after_another_control_node_leads()
 {
    let mut bench = Bench::up(130, 2).await;
    for n in 0..2 {
        bench.workers[n].real.usage(whole_server()).await;
        let entry = bench.entry(n).await;
        assert_eq!(entry.memory_total, whole_server().memory_total.into());
        assert_eq!(entry.memory_in_use, whole_server().memory_in_use);
    }
    let empty = Module::new(GIB_FOR_MACHINES, GIB_FOR_MACHINES);
    let full = Module::new(GIB_FOR_MACHINES, 0);
    bench.reports(0, &empty);
    bench.reports(1, &full);
    assert_eq!(bench.machine("before", 512 * MIB).await, "worker-0");
    bench.entry_follows(0, &empty).await;
    bench.entry_follows(1, &full).await;
    assert_eq!(bench.entry(0).await.memory_reclaimable, Some(0));

    empty.has_free(GIB_FOR_MACHINES - 512 * MIB);
    bench.entry_follows(0, &empty).await;

    let gone = bench
        .controls
        .iter()
        .position(|up| up.cluster.is_leader())
        .expect("a control node leads");
    let gone = bench.controls.remove(gone);
    down(&gone).await;
    bench.gone("before", "worker-0").await;
    empty.has_free(GIB_FOR_MACHINES);
    bench.entry_follows(0, &empty).await;
    assert_eq!(bench.machine("after", 512 * MIB).await, "worker-0");
    bench.entry_follows(1, &full).await;
    for worker in &bench.workers {
        assert!(
            worker.real.cluster().leader().is_some(),
            "{:?}",
            worker.learner
        );
    }
    bench.over().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn the_room_of_a_machine_that_went_is_there_for_the_next_one_in_a_region_that_was_nearly_full()
 {
    let bench = Bench::up(136, 1).await;
    let pages = 4096 * MIB;
    let region = Module::new(pages, pages);
    bench.reports(0, &region);
    bench.machine("small", 900 * MIB).await;
    region.has_free(100 * MIB);
    bench.entry_follows(0, &region).await;
    bench.gone("small", "worker-0").await;
    region.has_free(1000 * MIB);
    assert_eq!(bench.machine("next", 900 * MIB).await, "worker-0");
    bench.over().await;
}

/// So long that a worker of these tests reports more than twenty times.
const MANY_REPORTS: Duration = Duration::from_millis(1500);

#[tokio::test(flavor = "multi_thread")]
async fn each_number_is_written_down_once_however_many_reports_say_it() {
    let bench = Bench::up(141, 1).await;
    let region = Module::new(GIB_FOR_MACHINES, GIB_FOR_MACHINES);
    bench.reports(0, &region);
    bench.entry_follows(0, &region).await;
    tokio::time::sleep(MANY_REPORTS).await;
    let settled = bench.written(0, 0);
    tokio::time::sleep(MANY_REPORTS).await;
    assert_eq!(bench.written(0, 0), settled, "nothing new was told");

    region.has_free(GIB_FOR_MACHINES - 300 * MIB);
    bench.entry_follows(0, &region).await;
    tokio::time::sleep(MANY_REPORTS).await;
    assert_eq!(bench.written(0, 0), settled + 1);

    // From here on the worker does not hear what the cluster agreed, so its
    // own copy says 300 MiB for ever.
    bench.workers[0].following.cancel();
    tokio::time::sleep(MANY_REPORTS).await;
    region.has_free(GIB_FOR_MACHINES - 600 * MIB);
    bench.entry_follows(0, &region).await;
    tokio::time::sleep(MANY_REPORTS).await;
    assert_eq!(
        bench.written(0, 0),
        settled + 2,
        "the cluster has it, though the worker does not see it"
    );
    bench.over().await;
}
