//! A machine that did not come back after its server's Linux ended, as anyone
//! who asks the cluster sees it: what `vx machine get` and `vx machine list`
//! show is the agreed state, so it is read on the control node here, never in
//! the worker. It is no crash: the worker and its storage server are stopped,
//! the vmm is taken away, and both are started again, told another boot id.
//! The worker of that boot is then ended at each step of giving the machine
//! up, with its part in the cluster, and both are started again.

use std::path::Path;

use super::super::raised::{BEFORE, NOW};
use super::*;
use crate::state::Change;
use crate::work::durable::{self, Steps};
use crate::work::raised::{Record, Records, Until};

/// Why the program that brings machines back refused one, as a server wrote it
/// after a real crash, and what `vx machine get` is to show of it.
const REFUSED: &str = "the machine is not protected: block boot: its storage server keeps no table of its requests in flight beside what is kept of the machine";
const SHOWN: &str = "it ran on worker-0 when the Linux of that server ended, and it did not come back: the machine is not protected: block boot: its storage server keeps no table of its requests in flight beside what is kept of the machine. What it had in its memory is lost. It is not started by itself; a start is one from its disks";

/// Has the cluster told what the worker says of `machine` from now on, at the
/// moment it says it, as the worker's program does (`waiting::report_with` in
/// `main`): a process has one place for that, which another test has.
fn tells(staged: &Staged, machine: &str) {
    let real = Arc::clone(&staged.real);
    crate::waiting::tell_also(
        &MachineId::from(machine),
        Some(Box::new(move |machine, why| {
            real.register(Change::Waiting {
                machine: machine.clone(),
                why,
            });
        })),
    );
}

fn tells_no_more(machine: &str) {
    crate::waiting::tell_also(&MachineId::from(machine), None);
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
    .unwrap_or_else(|_| {
        let kept = staged.kept(machine);
        panic!("{what}: {:?}, {kept:?}", staged.placed(machine))
    })
}

/// What there is yet of a machine that did not come back.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Kept {
    /// Its file, whole or on its way out.
    file: bool,
    /// Whether the worker's record says that it did not come back.
    noted: bool,
    /// Whether the worker's record has its memory and its disk.
    held: bool,
    /// The regions of its memory in the module.
    regions: usize,
    /// The worker that has its disk, as the cluster has it.
    disk: Option<String>,
}

impl Kept {
    fn all() -> Self {
        Self {
            file: true,
            noted: true,
            held: true,
            regions: 1,
            disk: Some("worker-0".into()),
        }
    }

    fn nothing() -> Self {
        Self {
            file: false,
            noted: false,
            held: false,
            regions: 0,
            disk: None,
        }
    }
}

fn refused(machine: &str, until: Until, why: &str) -> Vec<u8> {
    let record = Record {
        machine: machine.into(),
        mode: "keep".into(),
        from: BEFORE.into(),
        boot: NOW.into(),
        owner: None,
        until,
        why: Some(why.into()),
        socket: None,
    };
    serde_json::to_vec(&record).unwrap()
}

impl Staged {
    fn folder(&self) -> PathBuf {
        self.directory.path().join("raised")
    }

    fn file(&self, machine: &str) -> PathBuf {
        self.folder().join(format!("{machine}.json"))
    }

    fn starts(&self) -> usize {
        self.processes.starts.asked.load(Ordering::SeqCst)
    }

    /// How many vmms have a machine: a spare one has none.
    fn vmms(&self) -> usize {
        let running = self.processes.running.lock().unwrap();
        let has = |vmm: &FakeVmm| vmm.0.lock().unwrap().holding.is_some();
        running.values().filter(|(_, vmm)| has(vmm)).count()
    }

    /// A machine that ran as its server's Linux ended and was refused in the
    /// one after it, whose worker is not started yet.
    async fn lost(&mut self, machine: &str) {
        let folder = self.folder();
        std::fs::create_dir(&folder).unwrap();
        self.records = Some(Records::new(folder.clone(), BEFORE.into(), false));
        self.restart_worker().await;
        self.machine(machine, SMALL).await;
        let before = self.placed(machine).expect("it is there");
        assert_eq!(before.waiting, None, "nothing holds it back while it runs");
        self.stop_worker().await;
        self.stop_storage().await;
        assert_eq!((self.starts(), self.vmms()), (1, 1));
        let ended = std::mem::take(&mut *self.processes.running.lock().unwrap());
        for (socket, (stop, _)) in ended {
            stop.cancel();
            let _ = std::fs::remove_file(socket);
        }
        std::fs::write(self.file(machine), refused(machine, Until::Stop, REFUSED)).unwrap();
        self.records = Some(Records::new(folder, NOW.into(), false));
        self.start_storage(false);
    }

    fn kept(&self, machine: &str) -> Kept {
        let has = |name: &str, of: &str| {
            let text = std::fs::read(self.directory.path().join(name)).unwrap_or_default();
            let all: serde_json::Value = serde_json::from_slice(&text).unwrap_or_default();
            all.pointer(of)
                .is_some_and(|rows| rows.get(machine).is_some())
        };
        let (_, agreed) = self.control.repository().agreed();
        let disk = agreed
            .table::<virtax_cluster::state::Volumes>()
            .get(&format!("dsk-{machine}"))
            .and_then(|volume| volume.held.clone());
        Kept {
            file: self.file(machine).exists() || self.aside(machine).exists(),
            noted: has("ended.json", "/ended"),
            held: has("held.json", ""),
            regions: self.memories.kept.lock().unwrap().regions.len(),
            disk,
        }
    }

    fn aside(&self, machine: &str) -> PathBuf {
        self.folder().join(format!("{machine}.taking"))
    }

    /// The worker's program ends at once, with its part in the cluster.
    async fn killed(&mut self, machine: &str) {
        self.kill_worker().await;
        tells_no_more(machine);
        crate::waiting::forget(&MachineId::from(machine));
        self.steps = None;
    }

    /// Another server is in the cluster. No worker answers there.
    async fn another_joins(&self) {
        self.propose(cluster::change::Change::Join(cluster::JoinNode {
            name: "worker-1".into(),
            at: "127.0.0.1".into(),
            kind: cluster::NodeKind::Worker as i32,
            applies: Some(virtax_cluster::APPLIES),
            has: Some(virtax_machine::proto::Has {
                architecture: virtax_machine::proto::Architecture::X8664 as i32,
                interrupt_controllers: Vec::new(),
            }),
        }))
        .await;
    }

    async fn start(&self, machine: &str, on: &str) {
        self.propose(cluster::change::Change::StartMachine(
            cluster::StartMachine {
                machine: machine.into(),
                on: on.into(),
            },
        ))
        .await;
    }

    /// The last report of the worker that the cluster applied.
    fn reported(&self) -> (u64, u64) {
        let (_, agreed) = self.control.repository().agreed();
        let told = agreed
            .table::<virtax_cluster::state::ReportedUpTo>()
            .told("worker-0");
        told.expect("the worker reported")
    }

    /// Has the stop of `machine` that the worker of `incarnation` sent as its
    /// `sequence`th report arrive now, and answers what the cluster says.
    async fn arrives(
        &self,
        machine: &str,
        (incarnation, sequence): (u64, u64),
    ) -> virtax_cluster::apply::Outcome {
        let proposed = change(cluster::change::Change::Reported(stop_of(
            machine,
            "worker-0",
            (incarnation, sequence),
        )));
        let (_, outcome) = self.control.proposer().propose(proposed).await.unwrap();
        outcome.expect("an outcome")
    }
}

/// A worker's word that `machine` is stopped.
fn stop_of(machine: &str, by: &str, (incarnation, sequence): (u64, u64)) -> cluster::Reported {
    cluster::Reported {
        reported: Some(cluster::reported::Reported::Transition(
            cluster::Transition {
                machine: machine.into(),
                to: model::Phase::Stopped as i32,
                on: by.into(),
            },
        )),
        by: by.into(),
        incarnation,
        sequence,
        made_of: None,
    }
}

/// Whether the cluster took a stop: its answer is then the machine. Where it
/// passed over the report that is a bare note, and of a server that remembers
/// its answers the word that the report is repeated.
fn is_taken(outcome: &virtax_cluster::apply::Outcome) -> bool {
    match outcome {
        virtax_cluster::apply::Outcome::Done(answer) => {
            assert!(
                [
                    "virtax.cluster.Noted",
                    "virtax.cluster.Placed",
                    "virtax.cluster.Repeated"
                ]
                .contains(&answer.type_name.as_str()),
                "{answer:?}"
            );
            answer.type_name == "virtax.cluster.Placed"
        }
        virtax_cluster::apply::Outcome::Refused(refusal) => panic!("{refusal:?}"),
    }
}

/// A step of giving a machine up at which its worker is ended.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum At {
    /// It is written down that the machine is said to be stopped.
    Noted,
    /// That is on its way to the cluster.
    Sent,
    /// The cluster has the machine stopped, and not why.
    Applied,
    /// The cluster has the reason, and the worker saw it.
    Seen,
    /// The machine's file has another name.
    Aside,
    /// It is gone.
    FileGone,
    /// The worker's record says no more that the machine did not come back.
    EntryGone,
}

/// Does `then` at one step, on the thread that does the step.
struct Watched {
    at: At,
    machine: &'static str,
    file: PathBuf,
    aside: PathBuf,
    done: CancellationToken,
    then: Box<dyn Fn() + Send + Sync>,
}

impl Watched {
    fn meets(&self, at: At) {
        if at == self.at && !self.done.is_cancelled() {
            self.done.cancel();
            (self.then)();
        }
    }
}

impl Steps for Watched {
    fn write(&self, path: &Path, bytes: &[u8]) -> std::io::Result<()> {
        durable::Disk.write(path, bytes)
    }

    fn sync(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.sync(path)
    }

    fn rename(&self, from: &Path, to: &Path) -> std::io::Result<()> {
        let text = match to.ends_with("ended.json") {
            true => std::fs::read_to_string(from)?,
            false => String::new(),
        };
        if from == self.file {
            self.meets(At::Seen);
        }
        durable::Disk.rename(from, to)?;
        if from == self.file {
            self.meets(At::Aside);
        }
        if text.contains("\"said\":true") {
            self.meets(At::Noted);
        } else if !text.is_empty() && !text.contains(self.machine) && !self.file.exists() {
            self.meets(At::EntryGone);
        }
        Ok(())
    }

    fn remove(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.remove(path)?;
        if path == self.aside {
            self.meets(At::FileGone);
        }
        Ok(())
    }
}

impl Staged {
    /// Has `then` done as the worker that is started next comes to `at`.
    fn watch(
        &mut self,
        at: At,
        machine: &'static str,
        then: impl Fn() + Send + Sync + 'static,
    ) -> CancellationToken {
        let done = CancellationToken::new();
        self.steps = Some(Arc::new(Watched {
            at,
            machine,
            file: self.file(machine),
            aside: self.aside(machine),
            done: done.clone(),
            then: Box::new(then),
        }));
        done
    }

    /// Starts the worker of the Linux in which `machine` did not come back, and
    /// ends it `at` a step of giving it up.
    async fn ended_at(&mut self, machine: &'static str, at: At) {
        match at {
            At::Sent => {
                let real = Arc::clone(&self.real);
                let done = self.watch(At::Noted, machine, move || real.hold_reports_back(true));
                self.start_worker();
                reached(at, &done).await;
                soon("the worker sent the stop", || {
                    let state = self.real.state();
                    let machine = state.machines.get(&MachineId::from(machine));
                    machine.is_some_and(|it| it.phase == crate::state::Phase::Stopped)
                })
                .await;
                self.killed(machine).await;
            }
            At::Applied => {
                self.start_worker();
                shown(self, machine, "the cluster has it stopped", |placed| {
                    placed.phase() == model::Phase::Stopped
                })
                .await;
                self.killed(machine).await;
            }
            _ => {
                let done = self.watch(at, machine, || panic!("the worker is ended here"));
                tells(self, machine);
                self.start_worker();
                reached(at, &done).await;
                self.killed(machine).await;
            }
        }
    }
}

async fn reached(at: At, done: &CancellationToken) {
    tokio::time::timeout(PATIENCE, done.cancelled())
        .await
        .unwrap_or_else(|_| panic!("the worker comes to {at:?}"));
}

async fn soon(what: &str, is_so: impl Fn() -> bool) {
    tokio::time::timeout(PATIENCE, async {
        while !is_so() {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap_or_else(|_| panic!("in time: {what}"));
}

/// The cluster is told that it is stopped, and why, and nothing starts it but
/// a person.
#[tokio::test(flavor = "multi_thread")]
async fn a_machine_that_did_not_come_back_says_so_to_whoever_asks_the_cluster() {
    let mut staged = Staged::up(49).await;
    let machine = "mch-not-back";
    staged.lost(machine).await;
    tells(&staged, machine);
    staged.start_worker();
    given_up(&staged, machine).await;
    tells_no_more(machine);
    staged.down().await;
}

/// The end of every way to give `machine` up: the cluster has it stopped on no
/// worker, and why; nothing is kept of it; no worker started it, and a person
/// can.
async fn given_up(staged: &Staged, machine: &str) {
    let placed = shown(
        staged,
        machine,
        "it is stopped, with the reason",
        |placed| {
            let said = placed.waiting.as_deref();
            let stopped = placed.phase() == model::Phase::Stopped;
            assert!(
                !stopped || said.is_none_or(|said| said == SHOWN),
                "{said:?}"
            );
            stopped && said.is_some()
        },
    )
    .await;
    assert_eq!((placed.wanted(), placed.on), (model::Phase::Stopped, None));
    soon("nothing is kept of it", || {
        staged.kept(machine) == Kept::nothing()
    })
    .await;
    tokio::time::sleep(Duration::from_secs(1)).await;
    assert_eq!(
        (staged.starts(), staged.vmms()),
        (1, 0),
        "nothing starts it"
    );
    let placed = staged.placed(machine).unwrap();
    assert_eq!(placed.waiting.as_deref(), Some(SHOWN), "the reason stays");

    // The way out that it names.
    staged.start(machine, "").await;
    staged.until_phase(machine, model::Phase::Running).await;
    assert_eq!(
        (staged.starts(), staged.vmms()),
        (2, 1),
        "once, by a person"
    );
    assert_eq!(staged.placed(machine).and_then(|it| it.waiting), None);
}

/// The worker is ended `at` a step. What is on disk and in the cluster then is
/// `kept`, and the worker that is started after it brings the rest to its end.
async fn ended_and_started(place: u8, machine: &'static str, at: At, kept: Kept) -> Staged {
    let mut staged = Staged::up(place).await;
    staged.lost(machine).await;
    staged.ended_at(machine, at).await;
    assert_eq!(staged.kept(machine), kept, "{at:?}");
    assert_eq!((staged.starts(), staged.vmms()), (1, 0), "{at:?}");
    let placed = staged.placed(machine).unwrap();
    let agreed = !matches!(at, At::Noted | At::Sent);
    let told = !matches!(at, At::Noted | At::Sent | At::Applied);
    let shows = (placed.phase(), placed.waiting.as_deref());
    assert_eq!(
        shows.0 == model::Phase::Stopped,
        agreed,
        "{at:?}: {shows:?}"
    );
    assert_eq!(shows.1 == Some(SHOWN), told, "{at:?}: {shows:?}");

    staged.start_node().await;
    tells(&staged, machine);
    staged.start_worker();
    given_up(&staged, machine).await;
    tells_no_more(machine);
    staged
}

#[tokio::test(flavor = "multi_thread")]
async fn ended_before_the_stop_was_sent_the_next_worker_sends_it() {
    let staged = ended_and_started(50, "mch-noted", At::Noted, Kept::all()).await;
    staged.down().await;
}

/// The stop it sent is lost with it. Once it arrives after all, after the next
/// worker has spoken, the cluster passes over it.
#[tokio::test(flavor = "multi_thread")]
async fn a_stop_that_was_sent_and_lost_is_sent_again_and_passed_over_when_it_arrives() {
    let machine = "mch-sent";
    let mut staged = Staged::up(51).await;
    staged.lost(machine).await;
    staged.ended_at(machine, At::Sent).await;
    assert_eq!(staged.kept(machine), Kept::all());
    assert_eq!(
        staged.placed(machine).unwrap().phase(),
        model::Phase::Running
    );
    let (incarnation, sequence) = staged.reported();

    staged.start_node().await;
    tells(&staged, machine);
    staged.start_worker();
    given_up(&staged, machine).await;
    assert!(staged.reported().0 > incarnation, "another worker spoke");
    let outcome = staged.arrives(machine, (incarnation, sequence + 1)).await;
    assert!(!is_taken(&outcome), "{outcome:?}");
    tokio::time::sleep(Duration::from_secs(1)).await;
    let placed = staged.placed(machine).unwrap();
    assert_eq!(placed.phase(), model::Phase::Running, "it runs on");
    assert_eq!((staged.starts(), staged.vmms()), (2, 1));
    tells_no_more(machine);
    staged.down().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn ended_before_the_reason_was_told_the_next_worker_tells_it() {
    let staged = ended_and_started(52, "mch-applied", At::Applied, Kept::all()).await;
    staged.down().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn ended_once_the_reason_was_seen_the_next_worker_gives_it_up() {
    let staged = ended_and_started(53, "mch-seen", At::Seen, Kept::all()).await;
    staged.down().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn ended_while_the_file_goes_the_next_worker_gives_it_up() {
    let staged = ended_and_started(54, "mch-aside", At::Aside, Kept::all()).await;
    staged.down().await;
    let without = Kept {
        file: false,
        ..Kept::all()
    };
    let staged = ended_and_started(55, "mch-file-gone", At::FileGone, without).await;
    staged.down().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn ended_once_the_record_was_cleared_the_next_worker_lets_go_of_the_rest() {
    let without = Kept {
        file: false,
        noted: false,
        ..Kept::all()
    };
    let staged = ended_and_started(56, "mch-entry-gone", At::EntryGone, without).await;
    staged.down().await;
}

/// The stop of the worker before arrives only once the next one is up, and
/// before that one has said anything; then a person starts the machine on
/// another server. The worker here finds its note and a machine that runs in
/// the view it has at that time. It starts nothing and gives nothing up until
/// its view follows the cluster, and never sees the machine as it was stopped.
#[tokio::test(flavor = "multi_thread")]
async fn a_stop_that_arrives_late_leaves_nothing_of_a_machine_that_was_started_elsewhere_since() {
    let machine = "mch-late";
    let mut staged = Staged::up(57).await;
    staged.another_joins().await;
    staged.lost(machine).await;
    staged.ended_at(machine, At::Sent).await;
    let (incarnation, sequence) = staged.reported();

    staged.start_node().await;
    staged.real.hold_reports_back(true);
    tells(&staged, machine);
    staged.start_worker();
    let stands = async |staged: &Staged, when: &str| {
        tokio::time::sleep(Duration::from_secs(2)).await;
        assert_eq!(staged.kept(machine), Kept::all(), "{when}");
        assert_eq!((staged.starts(), staged.vmms()), (1, 0), "{when}");
    };
    stands(&staged, "before the stop arrives").await;
    let outcome = staged.arrives(machine, (incarnation, sequence + 1)).await;
    assert!(is_taken(&outcome), "{outcome:?}");
    let placed = staged.placed(machine).unwrap();
    assert_eq!((placed.phase(), placed.on), (model::Phase::Stopped, None));
    stands(&staged, "once it arrived").await;
    staged.start(machine, "worker-1").await;
    stands(&staged, "once it is to start elsewhere").await;
    let placed = staged.placed(machine).unwrap();
    assert_eq!(placed.on, None, "not while this worker has its disk");

    staged.real.hold_reports_back(false);
    let placed = shown(&staged, machine, "it goes to the other server", |placed| {
        placed.on.as_deref() == Some("worker-1")
    })
    .await;
    assert_eq!(placed.wanted(), model::Phase::Running);
    soon("nothing is kept of it here", || {
        staged.kept(machine) == Kept::nothing()
    })
    .await;
    tokio::time::sleep(Duration::from_secs(1)).await;
    assert_eq!(
        (staged.starts(), staged.vmms()),
        (1, 0),
        "nothing runs here"
    );
    let placed = staged.placed(machine).unwrap();
    assert_eq!(placed.on.as_deref(), Some("worker-1"));
    assert_eq!(placed.waiting, None, "it is not said to be lost any more");
    tells_no_more(machine);
    staged.down().await;
}

/// A move that can no longer happen ends with its reason, and whoever waits for
/// it reads that reason before the machine is said to be stopped.
#[tokio::test(flavor = "multi_thread")]
async fn a_move_of_a_machine_that_did_not_come_back_ends_with_its_reason_first() {
    let machine = "mch-was-moving";
    let mut staged = Staged::up(58).await;
    staged.another_joins().await;
    staged.lost(machine).await;
    staged
        .propose(cluster::change::Change::MoveMachine(cluster::MoveMachine {
            machine: machine.into(),
            to: "worker-1".into(),
            held_still_at_most: None,
            draining: String::new(),
        }))
        .await;
    let placed = staged.placed(machine).unwrap();
    assert_eq!(placed.moving.as_deref(), Some("worker-1"));
    // The worker has its own copy of what was agreed, a moment later.
    soon("its worker has the move too", || {
        let agreed = staged.real.agreed();
        let its = agreed.machines.get(&MachineId::from(machine));
        its.is_some_and(|it| it.moving.is_some())
    })
    .await;

    tells(&staged, machine);
    staged.start_worker();
    let placed = shown(&staged, machine, "its move is called off", |placed| {
        placed.moving.is_none()
    })
    .await;
    let off = placed.called_off.expect("the move says why it ended");
    let ends = |doing, why: &str| {
        doing == cluster::Doing::Move && why.contains("did not come back") && why.contains(REFUSED)
    };
    assert!(ends(off.doing(), &off.why), "{off:?}");
    assert_eq!(placed.phase, model::Phase::Running as i32);
    assert_eq!(placed.on.as_deref(), Some("worker-0"), "it is still here");
    assert_eq!(staged.kept(machine).disk.as_deref(), Some("worker-0"));

    let (told, off) = (Instant::now(), staged.said_called_off(machine));
    assert_eq!(off.expect("it is told").times, 1, "it is called off once");
    shown(&staged, machine, "it is stopped after that", |placed| {
        placed.phase() == model::Phase::Stopped
    })
    .await;
    // The stop takes the move's reason away.
    let read = told.elapsed();
    assert!(read > Duration::from_secs(3), "to be read for {read:?}");
    given_up(&staged, machine).await;
    tells_no_more(machine);
    staged.down().await;
}

/// What the order of the steps rests on, asked of the cluster's own rules: once
/// a report of a worker was applied, one that is not newer changes nothing; the
/// stop of a machine that another server has is refused; and a stop that is
/// said twice does not take back what a person ordered in between.
#[test]
fn a_late_stop_changes_nothing_that_was_ordered_since() {
    use virtax_cluster::apply::{Outcome, apply_to};
    let placed = |on: &str| cluster::Placed {
        id: "m1".into(),
        on: Some(on.into()),
        phase: model::Phase::Running as i32,
        wanted: model::Phase::Running as i32,
        ..Default::default()
    };
    let one = |state: &virtax_cluster::state::State| {
        let machines = state.table::<virtax_cluster::state::Machines>();
        machines.get(&String::from("m1")).cloned().unwrap()
    };
    let stop = |state: &mut _, by: &str, told| {
        apply_to(
            state,
            change(cluster::change::Change::Reported(stop_of("m1", by, told))),
        )
    };
    let of = |on| crate::machines_held::with(cluster::State::default(), vec![placed(on)]);

    // In time it is taken.
    let mut state = of("worker-0");
    assert!(is_taken(&stop(&mut state, "worker-0", (1, 7))));
    let stopped = one(&state);
    assert_eq!(
        (stopped.phase(), stopped.wanted(), &stopped.on),
        (model::Phase::Stopped, model::Phase::Stopped, &None)
    );

    // Not once a report of the next worker of that server was applied.
    let mut state = of("worker-0");
    let other = change(cluster::change::Change::Reported(cluster::Reported {
        reported: Some(cluster::reported::Reported::Waiting(
            cluster::reported::Waiting {
                machine: "m1".into(),
                why: None,
            },
        )),
        by: "worker-0".into(),
        incarnation: 2,
        sequence: 1,
        made_of: None,
    }));
    assert!(matches!(apply_to(&mut state, other), Outcome::Done(_)));
    for told in [(1, 7), (1, u64::MAX), (2, 1)] {
        assert!(!is_taken(&stop(&mut state, "worker-0", told)), "{told:?}");
        assert_eq!(one(&state), placed("worker-0"), "{told:?}");
    }

    // Not of a machine that another server has.
    let mut state = of("worker-1");
    let outcome = stop(&mut state, "worker-0", (1, 7));
    assert!(
        matches!(&outcome, Outcome::Refused(refusal)
            if refusal.detail_type == "virtax.cluster.NotItsWorker"),
        "{outcome:?}"
    );
    assert_eq!(one(&state), placed("worker-1"));

    // Said again after a person's start, it leaves the start as it was ordered.
    let mut state = of("worker-0");
    stop(&mut state, "worker-0", (1, 7));
    crate::machines_held::put(
        &mut state,
        cluster::Placed {
            phase: model::Phase::Stopped as i32,
            ..placed("worker-0")
        },
    );
    assert!(is_taken(&stop(&mut state, "worker-0", (1, 8))));
    let again = one(&state);
    assert_eq!(
        (again.phase(), again.wanted(), again.on.as_deref()),
        (
            model::Phase::Stopped,
            model::Phase::Running,
            Some("worker-0")
        )
    );
}
