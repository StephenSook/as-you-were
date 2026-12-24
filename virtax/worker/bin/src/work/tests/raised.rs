//! A worker started again after its host's Linux ended, whose machines were
//! to go on without a start. None of these is a crash: the worker is stopped
//! and started again in one process, told another boot id. A machine that
//! came back is a vmm that ran on, as one started by another program looks to
//! the worker; one that did not come back has no vmm.

use super::*;
use crate::second_linux::SecondLinux;
use crate::waiting::Source;
use crate::work::raised::{Record, Records, Until};

pub(super) const BEFORE: &str = "11111111-1111-4111-8111-111111111111";
pub(super) const NOW: &str = "22222222-2222-4222-8222-222222222222";
const LATER: &str = "33333333-3333-4333-8333-333333333333";

/// One host with one machine, whose worker is started again and again over
/// the same files, cluster, storage server, vmms and memory.
pub(super) struct Host {
    pub(super) machine: MachineId,
    pub(super) directory: tempfile::TempDir,
    pub(super) local: Arc<Local>,
    pub(super) processes: Arc<FakeProcesses>,
    pub(super) memory: FakeMemory,
    pub(super) here: Arc<Mutex<Here>>,
    pub(super) serving: CancellationToken,
    /// How its workers write to the disk, where a test says it.
    pub(super) steps: Option<Arc<dyn durable::Steps>>,
    /// How long a strict machine has at its start.
    pub(super) within: Duration,
    /// Whether the host's Linux is the one that a crash started.
    pub(super) after_a_crash: bool,
    /// The network of its workers from now on, where a test has a real one.
    pub(super) network: Option<Arc<Mutex<virtax_network::Network>>>,
    /// Its workers ask the host what it lacks itself.
    pub(super) host_says: bool,
}

pub(super) struct Working {
    stop: CancellationToken,
    working: tokio::task::JoinHandle<anyhow::Result<()>>,
    passes: Arc<std::sync::atomic::AtomicUsize>,
    pub(super) sockets: Sockets,
    runs: crate::work::runs::Runs,
    pub(super) shared: Arc<crate::work::Shared<Local, FakeProcesses>>,
}

impl Working {
    pub(super) async fn end(self) {
        self.stop.cancel();
        self.working.await.unwrap().unwrap();
    }

    pub(super) fn is_reached(&self, host: &Host) -> bool {
        self.sockets.read().unwrap().contains_key(&host.machine)
    }

    /// What it answers to whoever asks whether the machine runs here.
    pub(super) fn says_that_it_runs(&self, host: &Host) -> bool {
        use crate::work::runs::{Answer, answer};
        answer(&self.runs, &host.machine, None, true) != Answer::CannotTell
    }

    /// Waits until the worker has made `passes` more, each a look at every
    /// machine: `wake` makes the next one come at once.
    pub(super) async fn passes(&self, passes: usize, host: &Host) {
        let from = self.passes.load(std::sync::atomic::Ordering::SeqCst);
        tokio::time::timeout(Duration::from_secs(20), async {
            while self.passes.load(std::sync::atomic::Ordering::SeqCst) < from + passes {
                host.wake();
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        })
        .await
        .expect("the worker goes on looking at its machines");
    }
}

pub(super) async fn soon(what: &str, is_so: impl Fn() -> bool) {
    tokio::time::timeout(Duration::from_secs(10), async {
        while !is_so() {
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap_or_else(|_| panic!("in time: {what}"));
}

fn open(directory: &Path) -> Arc<Local> {
    Arc::new(
        Local::open("worker-0".into(), directory.join("record.json"), || {
            State::new(64 * MIB, Vec::new())
        })
        .unwrap(),
    )
}

impl Host {
    /// A host whose machine runs, and whose worker is then stopped.
    pub(super) async fn new(machine: &str) -> Self {
        let directory = tempfile::tempdir().unwrap();
        std::fs::create_dir(directory.path().join("raised")).unwrap();
        let local = open(directory.path());
        let (serving, here) = (CancellationToken::new(), Arc::<Mutex<Here>>::default());
        let storage = FakeStorage {
            cluster: local.clone(),
            kept: Arc::default(),
            here: here.clone(),
            lives: Arc::default(),
        };
        let (at, stop) = (directory.path().join("link.sock"), serving.clone());
        tokio::spawn(async move {
            virtax_program::serve_unix(
                tonic::transport::Server::builder().add_service(StorageLinkServer::new(storage)),
                &at,
                stop,
            )
            .await
        });
        let host = Self {
            machine: machine.into(),
            directory,
            local,
            processes: Arc::new(FakeProcesses::default()),
            memory: FakeMemory::default(),
            here,
            serving,
            steps: None,
            within: Duration::from_millis(600),
            after_a_crash: false,
            network: None,
            host_says: false,
        };
        let working = host.work(BEFORE);
        host.create(machine, "10.64.0.3").await;
        assert_eq!(host.starts(), 1, "the machine was started once");
        working.end().await;
        host
    }

    pub(super) async fn create(&self, machine: &str, address: &str) {
        let volume = format!("{machine}.root");
        want(
            &self.local,
            Want::Volume {
                volume: volume.as_str().into(),
                size: 64 * MIB,
                over: Vec::new(),
            },
        )
        .await;
        want(
            &self.local,
            Want::Create {
                machine: machine.into(),
                shape: Shape {
                    cpus: 1,
                    memory: 64 * MIB,
                    boot: "root".into(),
                    nets: eth0(address),
                },
                boot: Boot::Kernel {
                    kernel: "/kernel".into(),
                    command_line: String::new(),
                    assets: None,
                },
                disks: vec![Disk {
                    name: "root".into(),
                    volume: volume.as_str().into(),
                }],
                begin: None,
            },
        )
        .await;
        want(&self.local, phase_of(machine, Phase::Running)).await;
    }

    /// The worker, in the Linux of this boot, which is not known to come
    /// after a reset.
    pub(super) fn work(&self, boot: &str) -> Working {
        self.work_with(Some(self.records(boot, false)), &self.local)
    }

    pub(super) fn records(&self, boot: &str, reset: bool) -> Records {
        Records::new(self.folder(), boot.into(), reset)
    }

    pub(super) fn work_with(&self, records: Option<Records>, cluster: &Arc<Local>) -> Working {
        self.work_asked(records, cluster, None)
    }

    /// The same, for other workers that ask something of it.
    pub(super) fn work_asked(
        &self,
        records: Option<Records>,
        cluster: &Arc<Local>,
        asked: Option<mpsc::Receiver<crate::peers::Asking>>,
    ) -> Working {
        let sockets = Sockets::default();
        let runs = crate::work::runs::Runs::default();
        let worker = self
            .worker(cluster, &sockets, records.clone())
            .with_runs(runs.clone())
            .with_keeps(records.map(|_| self.keeps()));
        let worker = match asked {
            Some(asked) => worker.answering(asked),
            None => worker,
        };
        let (passes, shared) = (worker.passes(), worker.shared());
        let stop = CancellationToken::new();
        let working = tokio::spawn(worker.work(stop.clone()));
        Working {
            stop,
            working,
            passes,
            sockets,
            runs,
            shared,
        }
    }

    pub(super) fn worker(
        &self,
        cluster: &Arc<Local>,
        sockets: &Sockets,
        records: Option<Records>,
    ) -> crate::work::Worker<Local, FakeProcesses> {
        let path = self.directory.path();
        let worker = Worker::taking_back(
            records,
            Parts {
                cluster: cluster.clone(),
                link: Link::open(path.join("link.sock"), cluster.clone()),
                memory: Arc::new(self.memory.clone()),
                processes: self.processes.clone(),
                paths: Paths {
                    vmm: "virtax-vmm".into(),
                    vmms: path.join("vmm"),
                    blocks: path.join("blocks.sock"),
                    held: path.join("held.json"),
                    taps: "vx".into(),
                },
                spare: 0,
                sockets: sockets.clone(),
                maker: None,
                network: self.network.clone(),
                nets: nets(),
            },
        )
        .unwrap();
        match &self.steps {
            Some(steps) => worker.with_steps(steps.clone()),
            None => worker,
        }
    }

    pub(super) fn keeps(&self) -> crate::work::protection::Keeps {
        let (steady, every) = (Duration::from_millis(200), Duration::from_millis(100));
        crate::work::protection::Keeps::new(
            self.directory.path().join("keep"),
            self.within,
            steady,
            every,
        )
        .after_a_crash(self.after_a_crash)
        .with_second_linux(self.host_says.then(|| self.second_linux()))
    }

    /// What a worker wrote down before it ended: the machine is over for good.
    pub(super) fn over_for_good(&self, why: &str) {
        let file = self.directory.path().join("ended.json");
        let mut past: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
        past["ended"][&self.machine.0] = serde_json::json!({
            "why": why, "strict": false, "stopped": false, "for_good": true, "came": false
        });
        std::fs::write(file, past.to_string()).unwrap();
    }

    /// Why nothing is done for the machine, or why what was done failed.
    fn is_not_done(&self) -> String {
        let why = [Source::Worker, Source::Unknown]
            .map(|source| crate::waiting::reason(&self.machine, source).unwrap_or_default());
        why.concat()
    }

    /// Has every vmm say otherwise from now on how it keeps its machine.
    pub(super) fn keeping(&self, change: impl FnOnce(&mut FakeKeeping)) {
        change(&mut self.processes.starts.keeping.lock().unwrap());
    }

    pub(super) fn folder(&self) -> PathBuf {
        self.directory.path().join("raised")
    }

    pub(super) fn file(&self) -> PathBuf {
        self.folder().join(format!("{}.json", self.machine))
    }

    /// The machine's file as whoever brings it back in the boot [`NOW`]
    /// writes it.
    pub(super) fn record(&self) -> Record {
        Record {
            machine: self.machine.0.clone(),
            mode: "keep".into(),
            from: BEFORE.into(),
            boot: NOW.into(),
            owner: None,
            until: Until::Stop,
            why: None,
            socket: None,
        }
    }

    pub(super) fn write(&self, record: &Record) {
        std::fs::write(self.file(), serde_json::to_vec(record).unwrap()).unwrap();
    }

    pub(super) fn refused(&self, why: &str) -> Record {
        Record {
            why: Some(why.into()),
            ..self.record()
        }
    }

    /// Where the cluster has the machine from now on: "here", "elsewhere", or
    /// not at all.
    fn now(&self, now: &str) {
        self.local
            .change(|state| match now {
                "removed" => drop(state.machines.remove(&self.machine)),
                "elsewhere" => {
                    let machine = state.machines.get_mut(&self.machine).unwrap();
                    machine.on = Some("worker-1".into());
                }
                _ => {}
            })
            .unwrap();
    }

    /// Whether the worker's record has the machine, with its disks.
    pub(super) fn has(&self, working: &Working) -> bool {
        let held = lock(&working.shared.held).0.get(&self.machine).cloned();
        held.is_some_and(|held| !held.volumes.is_empty())
    }

    /// The disks let go, each once.
    fn let_go_once(&self) -> BTreeSet<String> {
        self.let_go().into_iter().collect()
    }

    /// The vmm that runs the machine.
    pub(super) fn socket(&self) -> PathBuf {
        let running = self.processes.running.lock().unwrap();
        let sockets: Vec<&PathBuf> = running.keys().collect();
        assert_eq!(sockets.len(), 1, "one vmm");
        sockets[0].clone()
    }

    /// The end of every vmm and its socket, as the end of the Linux they ran
    /// in leaves them.
    pub(super) fn lose_the_vmms(&self) {
        let ended = std::mem::take(&mut *self.processes.running.lock().unwrap());
        for (socket, (stop, _)) in ended {
            stop.cancel();
            let _ = std::fs::remove_file(socket);
        }
    }

    /// The end of the vmm of `machine` alone.
    pub(super) fn lose_the_vmm_of(&self, machine: &str) {
        let mut running = self.processes.running.lock().unwrap();
        let its = |vmm: &FakeVmm| {
            let held = vmm.0.lock().unwrap();
            let holding = held.holding.as_ref();
            holding.is_some_and(|(held, _)| held.id == machine)
        };
        let socket = running
            .iter()
            .find_map(|(socket, (_, vmm))| its(vmm).then(|| socket.clone()))
            .expect("it has a vmm");
        let (stop, _) = running.remove(&socket).expect("it has a vmm");
        stop.cancel();
        let _ = std::fs::remove_file(socket);
    }

    fn second_linux(&self) -> SecondLinux {
        let at = |name: &str| self.directory.path().join(name);
        SecondLinux {
            says: at("second.json"),
            loaded: at("loaded"),
            up: at("up"),
            boot: BEFORE.into(),
        }
    }

    /// Has the host say that its second Linux lacks `lacks`, and its kernel
    /// whether any is loaded.
    pub(super) fn is_ready(&self, lacks: &[&str], loaded: bool) {
        let second = self.second_linux();
        let says = serde_json::json!({"boot": second.boot, "at_ms": 1000, "lacks": lacks});
        std::fs::write(second.up, "1.00 1.00\n").unwrap();
        std::fs::write(second.loaded, if loaded { "1\n" } else { "0\n" }).unwrap();
        // Whole, in place of the one before.
        let aside = second.says.with_extension("new");
        std::fs::write(&aside, says.to_string()).unwrap();
        std::fs::rename(aside, second.says).unwrap();
    }

    /// How many starts of a machine from its disks any vmm was asked for.
    pub(super) fn starts(&self) -> usize {
        self.processes
            .starts
            .asked
            .load(std::sync::atomic::Ordering::SeqCst)
    }

    pub(super) fn wake(&self) {
        self.local
            .change(|state| {
                *state.sizes.entry("looks".into()).or_default() += 1;
            })
            .unwrap();
    }

    pub(super) async fn wants(&self, phase: Phase) {
        want(
            &self.local,
            Want::Want {
                machine: self.machine.clone(),
                phase,
            },
        )
        .await;
    }

    /// Stops the machine and waits for the last that its worker says of that:
    /// it is on no worker any more. The phase alone does not tell, since a
    /// machine whose start failed is stopped already. A start asked for before
    /// that word comes is taken back by it in the state the tests use
    /// (`State::transition`), though not in the cluster's (`transitioned`).
    pub(super) async fn stop(&self) {
        self.wants(Phase::Stopped).await;
        soon("its worker has let go of the stopped machine", || {
            let state = self.local.state();
            let machine = &state.machines[&self.machine];
            machine.phase == Phase::Stopped && machine.on.is_none()
        })
        .await;
    }

    pub(super) fn phase(&self) -> Phase {
        self.local.state().machines[&self.machine].phase
    }

    pub(super) fn told(&self) -> String {
        crate::waiting::reason(&self.machine, Source::Raised).unwrap_or_default()
    }

    pub(super) async fn is_told(&self, words: &[&str]) {
        let is_told = || {
            let told = self.told();
            words.iter().all(|word| told.contains(word))
        };
        let from = tokio::time::Instant::now();
        while !is_told() {
            let late = from.elapsed() >= Duration::from_secs(10);
            assert!(!late, "it is told {words:?}, not {:?}", self.told());
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    }

    /// The cluster has the machine stopped and on no worker, and what was
    /// told last says these words and that a start is one from its disks.
    async fn is_lost(&self, words: &[&str]) {
        let is_so = || {
            let state = self.local.state();
            let machine = &state.machines[&self.machine];
            let told = crate::waiting::told(&self.machine);
            let told = told.last().cloned().flatten().unwrap_or_default();
            (machine.phase, machine.wanted) == (Phase::Stopped, Phase::Stopped)
                && machine.on.is_none()
                && told.contains("it ran on worker-0 when")
                && told.contains("a start is one from its disks")
                && words.iter().all(|word| told.contains(word))
        };
        let from = tokio::time::Instant::now();
        while !is_so() {
            assert!(
                from.elapsed() < Duration::from_secs(10),
                "it is stopped, for {words:?}: {:?}, told {:#?}",
                self.local.state().machines.get(&self.machine),
                crate::waiting::told(&self.machine)
            );
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    }

    pub(super) fn end(&self) {
        self.serving.cancel();
    }
}

/// What the tests below keep from happening, as virtax does it: with no file,
/// a machine whose vmm went with the Linux it ran in is started again from
/// its disks. So is one on a worker that knows of no folder at all.
#[tokio::test]
async fn without_a_file_a_machine_whose_vmm_is_gone_is_started_from_its_disks() {
    for knows in [true, false] {
        let host = Host::new(if knows { "no-file" } else { "no-folder" }).await;
        host.lose_the_vmms();
        if !knows {
            host.write(&host.refused("this worker does not read it"));
        }
        let records = knows.then(|| host.records(NOW, false));
        let working = host.work_with(records, &host.local);
        soon("the machine is started from its disks", || {
            host.starts() == 2
        })
        .await;
        if !knows {
            working.passes(3, &host).await;
            assert_eq!(again(&host), "", "it says nothing");
        }
        working.end().await;
        host.end();
    }
}

/// Nothing runs a machine that did not come back, so the cluster is told that
/// it is stopped, and its disks are let go, as of a machine that ends by
/// itself. It is told why and what a person can do. Nothing starts it from its
/// disks before a person does: not at once, not after its worker started
/// again, not with a cluster whose record was read again. With the label
/// `recovery=strict` it is the same.
#[tokio::test]
async fn a_machine_that_did_not_come_back_is_stopped_and_not_started_by_itself() {
    for (mode, name) in [("keep", "refused"), ("strict", "refused-strict")] {
        let host = Host::new(name).await;
        host.local.label_strict(&host.machine, mode == "strict");
        host.write(&Record {
            mode: mode.into(),
            ..host.refused("processor 1 has no notes")
        });
        host.lose_the_vmms();
        for life in 0..3 {
            let cluster = match life {
                // The cluster's own restart: its record read again from its file.
                2 => open(host.directory.path()),
                _ => host.local.clone(),
            };
            let working = host.work_with(Some(host.records(NOW, false)), &cluster);
            host.is_lost(&["did not come back", "processor 1 has no notes"])
                .await;
            soon("its file is gone", || !host.file().exists()).await;
            let told = crate::waiting::told(&host.machine).len();
            working.passes(if life == 2 { 1 } else { 10 }, &host).await;
            assert_eq!(
                crate::waiting::told(&host.machine).len(),
                told,
                "nothing takes that back in life {life}"
            );
            assert_eq!(
                crate::work::runs::answer(&working.runs, &host.machine, None, true),
                crate::work::runs::Answer::DoesNot,
                "it is known not to come in life {life}"
            );
            assert_eq!(host.starts(), 1, "no start in life {life}");
            assert_eq!(host.processes.count(), 0, "no vmm in life {life}");
            let machine = cluster.state().machines[&host.machine].clone();
            assert_eq!(
                (machine.phase, machine.wanted, machine.on),
                (Phase::Stopped, Phase::Stopped, None)
            );
            assert!(
                !host.here.lock().unwrap().dropped.is_empty(),
                "its disks are let go"
            );
            working.end().await;
        }
        let working = host.work(NOW);
        host.wants(Phase::Running).await;
        soon("a person starts it from its disks", || host.starts() == 2).await;
        want(&host.local, phase_of(name, Phase::Running)).await;
        working.passes(5, &host).await;
        assert_eq!((host.starts(), host.told()), (2, String::new()));
        working.end().await;
        host.end();
    }
}

/// The cluster is not told that a machine is stopped while something may run
/// it yet, or while more is wanted of it than that it goes on: it stands still
/// as it is, and is told what frees it.
#[tokio::test]
async fn a_machine_that_may_run_yet_is_not_said_to_be_stopped() {
    for (case, words) in [
        ("may-run", ["a page is missing", "through its firmware"]),
        ("may-come", ["is being brought back", "no stop either"]),
        ("on-its-way", ["a page is missing", "stop it"]),
        ("to-sleep", ["a page is missing", "stop it"]),
        ("paused", ["a page is missing", "stop it"]),
    ] {
        let host = Host::new(&format!("not-stopped-{case}")).await;
        let refused = host.refused("a page is missing");
        host.write(&match case {
            "may-run" => Record {
                until: Until::Reset,
                ..refused
            },
            "may-come" => host.record(),
            _ => refused,
        });
        host.lose_the_vmms();
        match case {
            "on-its-way" => host
                .local
                .change(|state| {
                    let machine = state.machines.get_mut(&host.machine).unwrap();
                    machine.arriving = Some("worker-1".into());
                })
                .unwrap(),
            "to-sleep" => host.wants(Phase::Hibernated).await,
            "paused" => host
                .local
                .change(|state| {
                    let machine = state.machines.get_mut(&host.machine).unwrap();
                    (machine.wanted, machine.phase) = (Phase::Paused, Phase::Paused);
                })
                .unwrap(),
            _ => {}
        }
        let was = host.phase();
        let working = host.work(NOW);
        host.is_told(&words).await;
        working.passes(10, &host).await;
        assert_eq!((host.phase(), host.starts()), (was, 1), "{case}");
        assert!(host.file().exists(), "{case}");
        assert_eq!(host.let_go(), [""; 0], "{case}: its disks stay");
        if case == "paused" {
            // Resumed, it is one that is to run and did not come back.
            host.wants(Phase::Running).await;
            host.is_told(&words).await;
            working.passes(10, &host).await;
            assert_eq!(host.starts(), 1, "a resume is no start from its disks");
        }
        working.end().await;
        host.end();
    }
}

/// What this worker says of the machine is no more than a request until the
/// cluster agreed to it: its file, what the record says of it, its memory and
/// its disk stay as they are. Where the request is lost with the worker that
/// made it, the next one makes it again.
#[tokio::test]
async fn nothing_is_given_up_before_the_cluster_agreed_to_the_stop() {
    for lost in [false, true] {
        let host = Host::new(&format!("asked-for-{lost}")).await;
        host.write(&host.refused("a page is missing"));
        host.lose_the_vmms();
        host.local.agrees_late(true);
        let stays = async |working: &Working| {
            soon("it is said to be stopped", || {
                host.phase() == Phase::Stopped
            })
            .await;
            working.passes(10, &host).await;
            let past = std::fs::read_to_string(host.directory.path().join("ended.json"));
            let past: serde_json::Value = serde_json::from_str(&past.unwrap()).unwrap();
            assert_eq!(past["ended"][&host.machine.0]["said"], true, "{lost}");
            assert!(host.file().exists(), "{lost}");
            let held = lock(&working.shared.held).0.get(&host.machine).cloned();
            let held = held.expect("the record has it");
            assert!(!held.volumes.is_empty() && !held.regions.is_empty());
            assert_eq!(host.let_go(), [""; 0], "{lost}");
            assert_eq!((host.starts(), host.processes.count()), (1, 0), "{lost}");
            let told = crate::waiting::told(&host.machine);
            let is_lost = |told: &String| told.contains("is lost");
            assert!(!told.iter().flatten().any(is_lost), "{lost}: {told:?}");
        };
        let mut working = host.work(NOW);
        stays(&working).await;
        if !lost {
            // Longer than the worker leaves between two things it asks for.
            tokio::time::sleep(Duration::from_secs(6)).await;
            working.passes(3, &host).await;
            let is_stop = |change: &Change| matches!(change, Change::Transition { machine, to: Phase::Stopped, .. } if *machine == host.machine);
            let stops = host.local.registered().into_iter().filter(is_stop);
            assert_eq!(stops.count(), 1, "one that is on its way is enough");
        }
        if lost {
            working.end().await;
            host.local.loses_reports();
            assert_eq!(host.phase(), Phase::Running);
            crate::waiting::forget(&host.machine);
            working = host.work(NOW);
            stays(&working).await;
        }
        host.local.agrees_late(false);
        host.is_lost(&["a page is missing"]).await;
        soon("nothing is kept of it", || {
            !host.file().exists() && !lock(&working.shared.held).0.contains_key(&host.machine)
        })
        .await;
        let let_go: BTreeSet<String> = host.let_go().into_iter().collect();
        assert_eq!(let_go, [host.volume()].into(), "{lost}");
        assert_eq!(host.starts(), 1, "{lost}");
        working.end().await;
        host.end();
    }
}

/// Has the file of a machine written anew as the worker writes `what` into its
/// record of the machines that ended.
struct Noting {
    file: PathBuf,
    what: &'static str,
    anew: Mutex<Option<Vec<u8>>>,
}

impl durable::Steps for Noting {
    fn write(&self, path: &Path, bytes: &[u8]) -> std::io::Result<()> {
        durable::Disk.write(path, bytes)
    }

    fn sync(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.sync(path)
    }

    fn rename(&self, from: &Path, to: &Path) -> std::io::Result<()> {
        let says = |text: String| text.contains(self.what);
        if to.ends_with("ended.json")
            && std::fs::read_to_string(from).is_ok_and(says)
            && let Some(anew) = self.anew.lock().unwrap().take()
        {
            std::fs::write(&self.file, anew)?;
        }
        durable::Disk.rename(from, to)
    }

    fn remove(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.remove(path)
    }
}

/// Whoever writes the files may refuse the machine for more while this worker
/// writes down what it is about to do: that it says the machine is stopped, or
/// that a person stopped it. Then it does neither.
#[tokio::test]
async fn a_refusal_that_is_written_anew_before_a_stop_stands() {
    for (name, what, wanted) in [
        ("anew-before-said", "\"said\":true", Phase::Running),
        ("anew-before-stopped", "\"stopped\":true", Phase::Stopped),
    ] {
        let mut host = Host::new(name).await;
        host.write(&host.refused("a page is missing"));
        host.lose_the_vmms();
        host.wants(wanted).await;
        let anew = Record {
            until: Until::Reset,
            ..host.refused("processor 3 did not stop")
        };
        host.steps = Some(Arc::new(Noting {
            file: host.file(),
            what,
            anew: Mutex::new(Some(serde_json::to_vec(&anew).unwrap())),
        }));
        let working = host.work(NOW);
        host.is_told(&["processor 3 did not stop", "through its firmware"])
            .await;
        working.passes(10, &host).await;
        assert_eq!((host.phase(), host.starts()), (Phase::Running, 1), "{name}");
        assert!(host.file().exists(), "{name}");
        assert_eq!(host.let_go(), [""; 0], "{name}: its disks stay");
        assert_eq!(
            crate::work::runs::answer(&working.runs, &host.machine, None, true),
            crate::work::runs::Answer::CannotTell,
            "{name}: whether it runs here cannot be told"
        );
        working.end().await;
        host.end();
    }
}

impl Host {
    /// A host whose machine is refused, and on which a vmm with the machine
    /// `other` does not say which one it has. The record does not say in which
    /// vmm the refused one was.
    async fn beside_a_silent_one(name: &str, other: &str) -> Self {
        let host = Self::new(name).await;
        let working = host.work(BEFORE);
        host.create(other, "10.64.0.4").await;
        working.end().await;
        let file = host.directory.path().join("held.json");
        let mut held: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
        let its = held[&host.machine.0].as_object_mut().unwrap();
        its.remove("vmm").expect("the record says it");
        std::fs::write(file, held.to_string()).unwrap();
        let has = |vmm: &FakeVmm, id: &str| {
            let held = vmm.0.lock().unwrap();
            let holding = held.holding.as_ref();
            holding.is_some_and(|(holding, _)| holding.id == id)
        };
        host.processes
            .running
            .lock()
            .unwrap()
            .retain(|socket, (stop, vmm)| {
                let stays = has(vmm, other);
                if !stays {
                    stop.cancel();
                    let _ = std::fs::remove_file(socket);
                }
                stays
            });
        host.write(&host.refused("a page is missing"));
        host.says(false);
        host
    }

    /// Has its vmms say which machine they have, or not.
    fn says(&self, says: bool) {
        let failing = &self.processes.starts.holding_fails;
        let failures = if says { 0 } else { usize::MAX };
        failing.store(failures, std::sync::atomic::Ordering::SeqCst);
    }
}

/// While a vmm here does not say which machine it has, it may be this one: the
/// cluster is not told that this one is stopped, a person's stop waits as well,
/// and both say which vmm it is that does not answer. The disk of the machine
/// that runs in that vmm is not let go either.
#[tokio::test]
async fn a_vmm_that_does_not_answer_is_named_by_what_waits_for_it() {
    for stopped in [false, true] {
        let name = format!("behind-a-silent-one-{stopped}");
        let host = Host::beside_a_silent_one(&name, &format!("silent-{stopped}")).await;
        let socket = host.socket().display().to_string();
        let before = host.starts();
        assert_eq!(host.let_go(), [""; 0], "{stopped}: before");
        let working = host.work(NOW);
        let words = ["a page is missing", "does not say which machine", &socket];
        host.is_told(&words).await;
        if stopped {
            host.wants(Phase::Stopped).await;
        }
        working.passes(10, &host).await;
        host.is_told(&words).await;
        assert_eq!((host.phase(), host.starts()), (Phase::Running, before));
        assert!(host.file().exists(), "{stopped}");
        assert_eq!(host.let_go(), [""; 0], "{stopped}: no disk is let go");
        assert_eq!(
            crate::work::runs::answer(&working.runs, &host.machine, None, true),
            crate::work::runs::Answer::CannotTell,
            "whether it runs here cannot be told"
        );

        host.says(true);
        soon("it is given up", || {
            host.phase() == Phase::Stopped && !host.file().exists()
        })
        .await;
        assert_eq!(host.starts(), before, "{stopped}");
        assert_eq!(host.processes.count(), 1, "{stopped}: the other one runs");
        soon("its disk is let go", || !host.let_go().is_empty()).await;
        working.passes(5, &host).await;
        let let_go: BTreeSet<String> = host.let_go().into_iter().collect();
        assert_eq!(
            let_go,
            [host.volume()].into(),
            "{stopped}: the other one has its disk"
        );
        working.end().await;
        host.end();
    }
}

/// The machine is on a move that cannot happen any more, and the cluster takes
/// its time to agree that it is called off: that is asked for once, and the
/// machine is not said to be stopped before.
#[tokio::test]
async fn a_move_on_its_way_to_be_called_off_is_called_off_once() {
    let host = Host::new("called-off-late").await;
    host.write(&host.refused("a page is missing"));
    host.lose_the_vmms();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.moving = Some("worker-1".into());
        })
        .unwrap();
    host.local.agrees_late(true);
    let working = host.work(NOW);
    soon("its move is called off", || !host.local.stayed().is_empty()).await;
    // Longer than the worker leaves between two things it asks for.
    tokio::time::sleep(Duration::from_secs(6)).await;
    working.passes(3, &host).await;
    let stayed = host.local.stayed();
    assert_eq!(stayed.len(), 1, "{stayed:?}");
    assert_eq!(host.phase(), Phase::Running);
    host.local.agrees_late(false);
    host.is_lost(&["a page is missing"]).await;
    assert_eq!((host.local.stayed().len(), host.starts()), (1, 1));
    working.end().await;
    host.end();
}

/// The worker's record has the memory of the machine under another one too, and
/// a host module that cannot list its regions does not say whose it is. It may
/// be that one's, so nothing of it is given up until a person says so.
#[tokio::test]
async fn a_machine_whose_memory_another_one_has_too_is_not_said_to_be_stopped() {
    let other = "has-it-too";
    let host = Host::beside_a_silent_one("shares-its-memory", other).await;
    let file = host.directory.path().join("held.json");
    let mut held: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
    let its = held[&host.machine.0]["regions"].clone();
    assert_eq!(its.as_array().map(Vec::len), Some(1), "{its}");
    held[other]["regions"] = its;
    std::fs::write(file, held.to_string()).unwrap();
    host.memory.0.lock().unwrap().listing = Listing::Cannot;
    host.says(true);
    let before = host.starts();
    let working = host.work(NOW);
    host.is_told(&["a page is missing", "stop it"]).await;
    working.passes(10, &host).await;
    assert_eq!((host.phase(), host.starts()), (Phase::Running, before));
    assert!(host.file().exists());
    assert_eq!(host.let_go(), [""; 0], "its disks stay");
    working.end().await;
    host.end();
}

/// A person stops the machine, and that cannot be carried out yet; then they
/// start it, before the stop came to anything. The worker after the one that
/// saw the stop knows of it: what the machine had is given up, and the start is
/// one from its disks.
#[tokio::test]
async fn a_stop_that_was_seen_counts_though_a_start_came_before_it_was_done() {
    let host = Host::beside_a_silent_one("stopped-and-wanted", "silent-meanwhile").await;
    let before = host.starts();
    let working = host.work(NOW);
    host.wants(Phase::Stopped).await;
    working.passes(5, &host).await;
    assert!(host.file().exists() && host.phase() == Phase::Running);
    working.end().await;
    host.wants(Phase::Running).await;
    host.says(true);
    let working = host.work(NOW);
    soon("it is started", || host.starts() == before + 1).await;
    assert!(!host.file().exists());
    want(&host.local, phase_of(&host.machine.0, Phase::Running)).await;
    let told = crate::waiting::told(&host.machine);
    let is_lost = |told: &String| told.contains("is lost");
    assert!(!told.iter().flatten().any(is_lost), "{told:?}");
    working.end().await;
    host.end();
}

/// The cluster has the machine stopped as this worker said, and a person starts
/// it before what is kept of it was given up.
#[tokio::test]
async fn a_start_after_the_stop_was_agreed_needs_no_second_one() {
    let host = Host::new("started-meanwhile").await;
    host.write(&host.refused("a page is missing"));
    host.lose_the_vmms();
    host.local.agrees_late(true);
    let working = host.work(NOW);
    soon("it is said to be stopped", || host.phase() == Phase::Stopped).await;
    working.end().await;
    host.local.agrees_late(false);
    host.wants(Phase::Running).await;
    assert!(host.file().exists());
    let working = host.work(NOW);
    soon("it is started from its disks", || host.starts() == 2).await;
    assert!(!host.file().exists());
    working.end().await;
    host.end();
}

/// The same with a strict machine whose file is gone already: what the record
/// says of it does not keep it from the start that a person asked for.
#[tokio::test]
async fn a_strict_machine_that_was_said_to_be_stopped_starts_when_a_person_wants_it() {
    let host = Host::new("said-and-wanted").await;
    host.local.label_strict(&host.machine, true);
    host.lose_the_vmms();
    let file = host.directory.path().join("ended.json");
    let mut past: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
    past["ended"][&host.machine.0] = serde_json::json!({
        "why": "it did not come back", "strict": true, "stopped": false, "said": true
    });
    std::fs::write(file, past.to_string()).unwrap();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.phase, machine.wanted) = (Phase::Stopped, Phase::Running);
        })
        .unwrap();
    let working = host.work(BEFORE);
    soon("it is started from its disks", || host.starts() == 2).await;
    working.end().await;
    host.end();
}

/// A machine that rests here, as one that was stopped before it ever ran here,
/// needs no stop of its own to be given up.
#[tokio::test]
async fn the_file_of_a_machine_that_is_stopped_here_goes() {
    let host = Host::new("rests-here").await;
    host.write(&host.refused("a page is missing"));
    host.lose_the_vmms();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.phase, machine.wanted) = (Phase::Stopped, Phase::Stopped);
        })
        .unwrap();
    let working = host.work(NOW);
    soon("the file is gone", || !host.file().exists()).await;
    assert_eq!((host.starts(), host.told()), (1, String::new()));
    working.end().await;
    host.end();
}

/// What the machine says of itself while it runs again without what it had.
pub(super) fn again(host: &Host) -> String {
    crate::waiting::reason(&host.machine, Source::Again).unwrap_or_default()
}

/// The host started anew and no Linux took over: an ordinary machine is
/// started from its disks as ever, and says so, why and when for as long as
/// it runs: also after its worker started again, and until it is started once
/// more by a person.
#[tokio::test]
async fn after_a_reset_an_ordinary_machine_starts_again_and_says_so() {
    let host = Host::new("again").await;
    host.lose_the_vmms();
    let ended = host.directory.path().join("last.json");
    let left = |boot: &str| {
        let line = format!(
            "{{\"boot\":\"{boot}\",\"utc\":5,\"why\":\"processor 3 did not stop\\nmore\"}}\n"
        );
        std::fs::write(&ended, line).unwrap();
    };
    left(BEFORE);
    let records = || host.records(NOW, true).with_ended(Some(ended.clone()));
    let working = host.work_with(Some(records()), &host.local);
    soon("it is started from its disks", || host.starts() == 2).await;
    soon("it says so", || !again(&host).is_empty()).await;
    let says = again(&host);
    let day = prost_types::Timestamp::from(std::time::SystemTime::now()).to_string();
    for word in [
        "started again from its disks: ",
        "was not brought back: processor 3 did not stop, ",
        &day[..11],
    ] {
        assert!(says.contains(word), "{word:?} in {says:?}");
    }
    assert!(!says.contains("more"));
    working.end().await;

    crate::waiting::forget(&host.machine);
    let working = host.work_with(Some(records()), &host.local);
    soon("it says so still", || again(&host) == says).await;
    working.passes(5, &host).await;
    assert_eq!(host.starts(), 2, "it runs on");
    host.stop().await;
    soon("a stopped machine says nothing", || again(&host).is_empty()).await;
    host.wants(Phase::Running).await;
    soon("it is started", || host.starts() == 3).await;
    working.passes(5, &host).await;
    assert_eq!(again(&host), "", "a person's start is an ordinary one");
    working.end().await;

    // The next reset left nothing: what is there is of an earlier one.
    host.lose_the_vmms();
    let later = host.records(LATER, true).with_ended(Some(ended.clone()));
    let working = host.work_with(Some(later), &host.local);
    soon("it says so", || !again(&host).is_empty()).await;
    assert!(!again(&host).contains("processor 3"), "{}", again(&host));
    working.end().await;
    host.end();
}

/// The cluster forgets what a machine waits for as its phase changes, so the
/// machine is told again after each change.
#[tokio::test]
async fn what_a_machine_started_again_says_outlives_a_pause() {
    let host = Host::new("again-paused").await;
    host.lose_the_vmms();
    let working = host.work(NOW);
    soon("it says so", || !again(&host).is_empty()).await;
    let says = Some(again(&host));
    for phase in [Phase::Paused, Phase::Running] {
        let before = crate::waiting::told(&host.machine).len();
        host.wants(phase).await;
        want(&host.local, phase_of("again-paused", phase)).await;
        soon("it is told again", || {
            crate::waiting::told(&host.machine)[before..].contains(&says)
        })
        .await;
    }
    working.end().await;
    host.end();
}

/// A machine kept strictly is not started from its disks after the host
/// started anew, though no file speaks of it: it stands still, says why, and
/// so it stays when its worker starts again, when the host starts anew once
/// more and when its label is taken away. A person's stop gives it free.
#[tokio::test]
async fn after_a_reset_a_strict_machine_stands_still_until_a_person_stops_it() {
    let host = Host::new("strict").await;
    host.local.label_strict(&host.machine, true);
    host.lose_the_vmms();
    for (life, boot) in [NOW, NOW, LATER, LATER].into_iter().enumerate() {
        if life == 3 {
            host.local.label_strict(&host.machine, false);
        }
        let working = host.work_with(Some(host.records(boot, true)), &host.local);
        host.is_told(&[
            "was not brought back",
            "recovery=strict",
            "not started from its disks",
            "stop it",
        ])
        .await;
        working.passes(10, &host).await;
        assert_eq!(host.starts(), 1, "no start in life {life}");
        assert_eq!(host.phase(), Phase::Running);
        assert!(
            host.here.lock().unwrap().dropped.is_empty(),
            "its disks stay"
        );
        working.end().await;
    }
    host.local.label_strict(&host.machine, true);
    let working = host.work_with(Some(host.records(LATER, true)), &host.local);
    host.stop().await;
    // At once, before the worker has looked at it once more.
    host.wants(Phase::Running).await;
    soon("a person's start is an ordinary one", || host.starts() == 2).await;
    working.passes(5, &host).await;
    assert_eq!((host.told(), again(&host)), Default::default());
    working.end().await;
    host.end();
}

/// The next Linux came up and did not bring the machine back. With a file,
/// neither an ordinary machine nor a strict one is started; without one, as
/// when it ran unprotected, the ordinary one is and the strict one is not.
#[tokio::test]
async fn what_the_next_linux_did_not_bring_back_starts_only_when_nothing_keeps_it() {
    for (strict, file) in [(false, true), (true, true), (false, false), (true, false)] {
        let name = format!("next-{strict}-{file}");
        let host = Host::new(&name).await;
        host.local.label_strict(&host.machine, strict);
        host.lose_the_vmms();
        if file {
            host.write(&Record {
                mode: if strict { "strict" } else { "keep" }.into(),
                until: Until::Reset,
                ..host.refused("a page is missing")
            });
        }
        let working = host.work(NOW);
        if strict || file {
            host.is_told(&["did not come back", "a page is missing"][..if file { 2 } else { 0 }])
                .await;
            host.is_told(&["not started from its disks"]).await;
            working.passes(10, &host).await;
            assert_eq!(host.starts(), 1, "{name}");
        } else {
            soon("it is started from its disks", || host.starts() == 2).await;
            soon("it says so", || {
                again(&host).contains("started again from its disks")
            })
            .await;
        }
        working.end().await;
        // A real reset after that: the memory with the files in it is gone.
        if file {
            std::fs::remove_file(host.file()).unwrap();
            let working = host.work_with(Some(host.records(LATER, true)), &host.local);
            if strict {
                host.is_told(&["recovery=strict", "a page is missing"])
                    .await;
                working.passes(10, &host).await;
                assert_eq!(host.starts(), 1, "{name}");
            } else {
                soon("it is started from its disks", || host.starts() == 2).await;
                soon("it says so", || again(&host).contains("a page is missing")).await;
            }
            working.end().await;
        }
        host.end();
    }
}

/// The Linux that was to bring the machine back ended as well, and the host's
/// firmware started it again; the file is there still. Nothing is left of the
/// machine then: an ordinary one is started from its disks and says why, one
/// that was kept strictly waits for a person. Without the firmware's start, as
/// in the Linux that the file was written in, it stays as it is.
#[tokio::test]
async fn a_file_of_a_comeback_that_ended_in_a_restart_keeps_no_ordinary_machine_down() {
    const ENDED_TOO: &str = "the Linux that was to go on with it ended as well";
    let missing = Some("a page is missing");
    for (name, why, mode, label, by_firmware) in [
        ("whole-refused", missing, "keep", false, true),
        ("whole-unsaid", None, "keep", false, true),
        ("whole-label", missing, "keep", true, true),
        ("whole-mode", missing, "strict", false, true),
        ("whole-by-kexec", missing, "keep", false, false),
    ] {
        let host = Host::new(name).await;
        host.local.label_strict(&host.machine, label);
        host.lose_the_vmms();
        host.write(&Record {
            mode: mode.into(),
            why: why.map(String::from),
            ..host.record()
        });
        let said = why.unwrap_or(ENDED_TOO);
        let working = host.work_with(Some(host.records(LATER, by_firmware)), &host.local);
        if label || mode == "strict" || !by_firmware {
            host.is_lost(&["did not come back", said]).await;
            soon("its file is gone", || !host.file().exists()).await;
            working.passes(10, &host).await;
            assert_eq!(host.starts(), 1, "{name}");
            host.wants(Phase::Running).await;
            soon("a person's start is an ordinary one", || host.starts() == 2).await;
        } else {
            soon("it is started from its disks", || host.starts() == 2).await;
            soon("it says so, and why", || {
                let says = again(&host);
                says.contains("started again from its disks") && says.contains(said)
            })
            .await;
            assert!(!host.file().exists());
        }
        working.passes(5, &host).await;
        assert_eq!((host.starts(), host.told()), (2, String::new()), "{name}");
        working.end().await;
        host.end();
    }
}

/// While the host's Linux goes on, a strict machine is started, stopped,
/// started and found again by its worker as any other; and one that came back
/// says nothing of a start, nor does one after a worker's restart.
#[tokio::test]
async fn a_strict_machine_is_an_ordinary_one_while_its_linux_goes_on() {
    let host = Host::new("strict-daily").await;
    host.local.label_strict(&host.machine, true);
    let working = host.work(BEFORE);
    working.passes(3, &host).await;
    host.stop().await;
    host.wants(Phase::Running).await;
    soon("it is started", || host.starts() == 2).await;
    want(&host.local, phase_of("strict-daily", Phase::Running)).await;
    working.end().await;

    host.write(&host.record());
    let working = host.work(NOW);
    soon("the file is gone", || !host.file().exists()).await;
    working.passes(5, &host).await;
    working.end().await;
    let working = host.work(NOW);
    working.passes(5, &host).await;
    assert_eq!((host.told(), again(&host)), Default::default());
    assert_eq!(host.starts(), 2);
    working.end().await;
    // A machine that a person stopped before the host started anew.
    let working = host.work(NOW);
    host.stop().await;
    working.end().await;
    host.wants(Phase::Running).await;
    let working = host.work_with(Some(host.records(LATER, true)), &host.local);
    soon("it is started", || host.starts() == 3).await;
    working.passes(5, &host).await;
    assert_eq!((host.told(), again(&host)), Default::default());
    working.end().await;
    host.end();
}

/// What this worker kept of the Linux before cannot be read: a strict machine
/// that does not run stands still.
#[tokio::test]
async fn a_record_of_the_linux_before_that_does_not_read_lets_no_strict_machine_start() {
    let host = Host::new("strict-torn").await;
    host.local.label_strict(&host.machine, true);
    host.lose_the_vmms();
    let kept = host.directory.path().join("ended.json");
    assert!(kept.exists(), "the worker says which Linux it ran in");
    std::fs::write(&kept, b"{\"boot\":").unwrap();
    let working = host.work(BEFORE);
    host.is_told(&["recovery=strict"]).await;
    working.passes(5, &host).await;
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}

/// The file that says which Linux this worker ran in last is gone, and its
/// record says that the machine had memory here: whether that went with the
/// Linux before is not known, so a strict machine that does not run stands
/// still. An ordinary one starts and says so. One that runs is this worker's
/// as after any restart.
#[tokio::test]
async fn without_the_record_of_the_linux_before_no_strict_machine_starts() {
    for (strict, runs) in [(true, false), (false, false), (true, true)] {
        let host = Host::new(&format!("no-past-{strict}-{runs}")).await;
        host.local.label_strict(&host.machine, strict);
        if !runs {
            host.lose_the_vmms();
        }
        std::fs::remove_file(host.directory.path().join("ended.json")).unwrap();
        let working = host.work(NOW);
        match (strict, runs) {
            (_, true) => {
                working.passes(10, &host).await;
                assert_eq!((host.starts(), host.processes.count()), (1, 1));
                assert_eq!((host.told(), again(&host)), Default::default());
            }
            (true, false) => {
                host.is_told(&["recovery=strict", "is not known", "stop it"])
                    .await;
                working.passes(10, &host).await;
                assert_eq!(host.starts(), 1);
            }
            (false, false) => {
                soon("it is started from its disks", || host.starts() == 2).await;
                soon("it says so", || again(&host).contains("is not known")).await;
            }
        }
        working.end().await;
        host.end();
    }
}

/// Whatever orders the start, the last step before a vmm is asked for reads
/// the file once more: with it no vmm is made ready and no disk is asked for.
#[tokio::test]
async fn the_last_step_of_a_start_reads_the_file_again() {
    let host = Host::new("last-step").await;
    host.lose_the_vmms();
    let worker = host.worker(
        &host.local,
        &Sockets::default(),
        Some(host.records(NOW, false)),
    );
    let state = host.local.state();
    let wanted = state.machines[&host.machine].clone();
    let start = async || {
        let mut hand = super::giving_up::hand(&worker.shared);
        let started = hand.start(&state, &host.machine, &wanted);
        let started = tokio::time::timeout(Duration::from_secs(10), started);
        match started.await {
            Ok(started) => started.map_err(|error| format!("{error:#}")),
            Err(_) => Err("it waits for its disks".into()),
        }
    };
    host.write(&host.refused("a page is missing"));
    let refused = start().await.unwrap_err();
    assert!(refused.contains("a page is missing"), "{refused}");
    std::fs::remove_file(host.file()).unwrap();
    let ordinary = start().await;
    assert!(
        !ordinary.as_ref().is_err_and(|why| why.contains("a page")),
        "with no file it goes on: {ordinary:?}"
    );
    assert_ne!(ordinary, Err(refused));

    // One that ended with the Linux before and has the label by now.
    host.local.label_strict(&host.machine, true);
    crate::work::lock(&worker.shared.ended).insert(
        host.machine.clone(),
        crate::work::again::Ended::because("its Linux ended"),
    );
    let refused = start().await.unwrap_err();
    assert!(refused.contains("its Linux ended"), "{refused}");
    host.end();
}

/// Whoever brings the machines back gave up before it had come to this one:
/// its file has no reason, and the one that was left for all of them is told.
/// One that was left for another Linux is not.
#[tokio::test]
async fn a_file_without_a_reason_has_the_one_that_was_left_for_all() {
    let host = Host::new("reason-of-all").await;
    let ended = host.directory.path().join("last.json");
    host.write(&host.record());
    host.lose_the_vmms();
    let gone = ["did not come back", "the second Linux took too long"];
    let comes = ["is being brought back", "how that ends has not been said"];
    for of in [LATER, BEFORE] {
        let last = serde_json::json!({
            "boot": of, "utc": 1, "why": "the second Linux took too long\nmore of it"
        });
        std::fs::write(&ended, last.to_string()).unwrap();
        let records = host.records(NOW, false).with_ended(Some(ended.clone()));
        let working = host.work_with(Some(records), &host.local);
        match of {
            LATER => host.is_told(&comes).await,
            _ => host.is_lost(&gone).await,
        }
        assert!(!host.told().contains("more of it"));
        working.passes(5, &host).await;
        assert_eq!(host.starts(), 1);
        working.end().await;
        crate::waiting::forget(&host.machine);
    }
    host.end();
}

/// A file that does not read, one of another machine, one with a field this
/// worker does not know and an empty one keep the machine from a start as a
/// refusal does, and it takes a reset to free it.
#[tokio::test]
async fn a_file_that_does_not_read_counts_as_refused_until_a_reset() {
    let host = Host::new("unreadable").await;
    host.lose_the_vmms();
    let other = Record {
        machine: "another".into(),
        ..host.record()
    };
    let mut unknown = serde_json::to_value(host.record()).unwrap();
    unknown["only_if"] = true.into();
    for bytes in [
        Vec::new(),
        b"{\"machine\":\"unrea".to_vec(),
        serde_json::to_vec(&other).unwrap(),
        serde_json::to_vec(&unknown).unwrap(),
    ] {
        std::fs::write(host.file(), bytes).unwrap();
        let working = host.work(NOW);
        host.is_told(&["does not read", "through its firmware"])
            .await;
        working.passes(5, &host).await;
        assert_eq!(host.starts(), 1);
        working.end().await;
    }
    host.end();
}

/// While the folder is not there, as when what it lies on is not mounted, no
/// machine is started from its disks: any of them may have a file in it.
#[tokio::test]
async fn while_the_folder_does_not_read_no_machine_is_started() {
    let host = Host::new("no-files").await;
    host.lose_the_vmms();
    std::fs::remove_dir(host.folder()).unwrap();
    let working = host.work(NOW);
    host.is_told(&["does not read", "No machine is started here"])
        .await;
    working.passes(5, &host).await;
    assert_eq!(host.starts(), 1);
    std::fs::create_dir(host.folder()).unwrap();
    soon("it is started once the folder reads", || host.starts() == 2).await;
    assert_eq!(host.told(), "");
    working.end().await;
    host.end();
}

/// A person who stops the machine before its worker could say that it ended
/// gives up what it had in its memory: the file goes once the cluster has the
/// machine stopped, and a later start is one from its disks.
#[tokio::test]
async fn a_stop_by_a_person_frees_the_machine_for_a_start() {
    let host = Host::new("given-up").await;
    host.write(&host.refused("a page is missing"));
    host.lose_the_vmms();
    host.wants(Phase::Stopped).await;
    let working = host.work(NOW);
    soon("the file is gone", || !host.file().exists()).await;
    working.passes(5, &host).await;
    let told = crate::waiting::told(&host.machine);
    let is_lost = |told: &String| told.contains("is lost");
    assert!(!told.iter().flatten().any(is_lost), "{told:?}");
    assert_eq!(host.told(), "", "who stopped it knows that it is stopped");
    assert_eq!(host.starts(), 1, "a stop starts nothing");
    host.wants(Phase::Running).await;
    soon("a person's start is an ordinary one", || host.starts() == 2).await;
    working.end().await;
    host.end();
}

/// Where a processor of the Linux that ended may still run the machine, a
/// stop alone frees nothing: the machine is not said to be stopped and its
/// disks stay here, so that no other host starts it either. After a restart
/// that was no reset it is the same; after a reset the stop goes through.
#[tokio::test]
async fn where_the_old_copy_may_run_a_stop_frees_the_machine_only_after_a_reset() {
    let host = Host::new("deaf").await;
    host.write(&Record {
        until: Until::Reset,
        ..host.refused("processor 3 did not stop")
    });
    host.lose_the_vmms();
    let working = host.work(NOW);
    host.is_told(&["processor 3 did not stop", "through its firmware"])
        .await;
    host.wants(Phase::Stopped).await;
    working.passes(10, &host).await;
    assert_eq!(host.phase(), Phase::Running, "it is not said to be stopped");
    assert!(
        host.here.lock().unwrap().dropped.is_empty(),
        "its disks stay"
    );
    assert_eq!(
        crate::work::runs::answer(&working.runs, &host.machine, None, true),
        crate::work::runs::Answer::CannotTell,
        "whether it runs here cannot be told"
    );
    working.end().await;

    for (boot, reset) in [(LATER, false), (NOW, true)] {
        let working = host.work_with(Some(host.records(boot, reset)), &host.local);
        working.passes(5, &host).await;
        assert_eq!(host.phase(), Phase::Running, "boot {boot}, reset {reset}");
        assert!(host.file().exists());
        working.end().await;
    }

    let working = host.work_with(Some(host.records(LATER, true)), &host.local);
    want(&host.local, phase_of("deaf", Phase::Stopped)).await;
    soon("the file is gone", || !host.file().exists()).await;
    assert_eq!(host.starts(), 1);
    host.wants(Phase::Running).await;
    soon("a person's start is an ordinary one", || host.starts() == 2).await;
    working.end().await;
    host.end();
}

/// So it is when a vmm here has the machine as well: a stop does not end it,
/// for its disks would be let go with it. A file that does not read counts as
/// one that asks for a reset.
#[tokio::test]
async fn a_vmm_here_does_not_let_a_stop_free_what_waits_for_a_reset() {
    for reads in [true, false] {
        let host = Host::new(&format!("deaf-and-here-{reads}")).await;
        host.write(&Record {
            until: Until::Reset,
            ..host.refused("processor 3 did not stop")
        });
        if !reads {
            std::fs::write(host.file(), "{").unwrap();
        }
        let working = host.work(NOW);
        host.is_told(&["no stop either, until this server"]).await;
        host.wants(Phase::Stopped).await;
        host.is_told(&["through its firmware", "A vmm here has it too"])
            .await;
        working.passes(10, &host).await;
        assert_eq!((host.phase(), host.processes.count()), (Phase::Running, 1));
        assert!(
            host.here.lock().unwrap().dropped.is_empty(),
            "its disks stay"
        );
        assert_eq!(
            crate::work::runs::answer(&working.runs, &host.machine, None, true),
            crate::work::runs::Answer::CannotTell,
        );
        working.end().await;

        host.lose_the_vmms();
        let working = host.work_with(Some(host.records(LATER, true)), &host.local);
        want(&host.local, phase_of(&host.machine.0, Phase::Stopped)).await;
        soon("the file is gone", || !host.file().exists()).await;
        assert_eq!(host.starts(), 1);
        working.end().await;
        host.end();
    }
}

/// A reset ends every processor that may still have run the machine. It frees
/// an ordinary one, and starts none that is kept strictly: the cluster has that
/// one stopped then, and only a person starts it.
#[tokio::test]
async fn a_reset_alone_starts_no_strict_machine() {
    for mode in ["strict", "keep"] {
        let host = Host::new(&format!("only-reset-{mode}")).await;
        host.write(&Record {
            until: Until::Reset,
            mode: mode.into(),
            ..host.refused("processor 3 did not stop")
        });
        host.lose_the_vmms();
        let working = host.work_with(Some(host.records(LATER, true)), &host.local);
        if mode == "keep" {
            soon("it is started from its disks", || host.starts() == 2).await;
            soon("the file is gone", || !host.file().exists()).await;
        } else {
            host.is_lost(&["processor 3 did not stop"]).await;
            soon("its file is gone", || !host.file().exists()).await;
            working.passes(10, &host).await;
            assert_eq!((host.starts(), host.phase()), (1, Phase::Stopped));
        }
        working.end().await;
        host.end();
    }
}

/// The machine lives in a vmm whose socket's file is gone: it is neither
/// started a second time nor ended, nor said to be stopped when a person
/// stops it, and it is told which process has it.
#[tokio::test]
async fn a_machine_whose_vmm_lost_its_socket_is_never_run_twice() {
    let host = Host::new("lost-socket").await;
    let socket = host.socket();
    for named in [true, false] {
        host.write(&Record {
            socket: named.then(|| socket.clone()),
            ..host.record()
        });
        let _ = std::fs::remove_file(&socket);
        let working = host.work(NOW);
        host.is_told(&[
            &format!("process {}", std::process::id()),
            "whose file is gone",
        ])
        .await;
        host.wants(Phase::Stopped).await;
        working.passes(10, &host).await;
        assert_eq!(host.phase(), Phase::Running, "it is not said to be stopped");
        host.wants(Phase::Running).await;
        working.passes(10, &host).await;
        assert_eq!(host.starts(), 1, "no second copy");
        assert_eq!(host.processes.count(), 1, "its vmm is not ended");
        assert!(host.file().exists());
        assert_eq!(
            crate::work::runs::answer(&working.runs, &host.machine, None, true),
            crate::work::runs::Answer::CannotTell
        );
        working.end().await;
    }
    // Its vmm ends: the machine is one that did not come back, also for the
    // worker after the one that saw that vmm.
    host.lose_the_vmms();
    let working = host.work(NOW);
    host.is_lost(&["did not come back"]).await;
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}

/// The same for a machine that this worker has and that has no file: what its
/// vmm does not answer once its socket's file is gone does not mean that it
/// ended. While its process is known to be there, it is asked over the
/// connection that this worker has. Once the vmm has ended the machine is
/// stopped, as ever.
#[tokio::test]
async fn a_machine_whose_vmm_lost_its_socket_while_it_runs_is_not_said_to_be_stopped() {
    let host = Host::new("lost-while-it-runs").await;
    let working = host.work(BEFORE);
    working.passes(3, &host).await;
    let says = || host.is_not_done();
    let socket = host.socket();
    std::fs::remove_file(&socket).unwrap();
    let process = format!("process {}", std::process::id());
    let gone = |says: String| says.contains("whose file is gone") && says.contains(&process);
    soon("it says why", || {
        host.wake();
        gone(says())
    })
    .await;
    let is = || (host.phase(), host.starts(), host.processes.count());
    assert_eq!(is(), (Phase::Running, 1, 1));
    let mut vmm = std::process::Command::new("sleep")
        .arg("60")
        .spawn()
        .unwrap();
    let failing = &host.processes.starts.holding_fails;
    failing.store(1000, std::sync::atomic::Ordering::SeqCst);
    let its = crate::vmm::Process::of_a_test(vmm.id());
    working.shared.says_as(&host.machine, &socket, its);
    soon("it was asked over the connection there is", || {
        host.wake();
        gone(crate::waiting::reason(&host.machine, Source::Worker).unwrap_or_default())
    })
    .await;
    assert_eq!(is(), (Phase::Running, 1, 1));
    failing.store(0, std::sync::atomic::Ordering::SeqCst);
    soon("it says nothing more", || {
        host.wake();
        says().is_empty()
    })
    .await;
    assert_eq!(is(), (Phase::Running, 1, 1), "its vmm answers again");
    host.lose_the_vmms();
    vmm.kill().unwrap();
    vmm.wait().unwrap();
    soon("it is reported stopped", || {
        host.wake();
        host.phase() == Phase::Stopped
    })
    .await;
    working.end().await;
    host.end();
}

/// The vmm at a machine's socket has another machine all at once: it is not
/// ended for the one that is looked for, not even when a person stops that one
/// or the cluster has it elsewhere, and that one is not said to be stopped.
#[tokio::test]
async fn a_vmm_that_has_another_machine_is_not_ended() {
    let host = Host::new("whose-socket").await;
    let working = host.work(BEFORE);
    working.passes(3, &host).await;
    let socket = host.socket();
    let has = |machine: &str| {
        let running = host.processes.running.lock().unwrap();
        let mut held = running[&socket].1.0.lock().unwrap();
        machine.clone_into(&mut held.holding.as_mut().unwrap().0.id);
    };
    let says = || host.is_not_done();
    let is = || (host.phase(), host.starts(), host.processes.count());
    has("another-one");
    for wanted in [Phase::Running, Phase::Stopped] {
        host.wants(wanted).await;
        soon("it says why", || {
            host.wake();
            says().contains("has the machine another-one now")
        })
        .await;
        working.passes(10, &host).await;
        assert_eq!(is(), (Phase::Running, 1, 1), "{wanted:?}");
        crate::waiting::forget(&host.machine);
    }
    let agreed = (*host.local.state()).clone();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.on = Some("worker-1".into());
        })
        .unwrap();
    working.passes(10, &host).await;
    assert_eq!(is(), (Phase::Running, 1, 1), "it is elsewhere");
    host.local.change(|state| *state = agreed.clone()).unwrap();
    has("whose-socket");
    host.stop().await;
    assert_eq!(is(), (Phase::Stopped, 1, 0), "it is its own again");
    working.end().await;
    host.end();
}

/// The machine of a file that the cluster no longer has: the file goes.
#[tokio::test]
async fn the_file_of_a_removed_machine_goes() {
    let host = Host::new("removed").await;
    host.write(&host.refused("a page is missing"));
    host.lose_the_vmms();
    want(
        &host.local,
        Want::Remove {
            machine: host.machine.clone(),
        },
    )
    .await;
    let working = host.work(NOW);
    soon("the file is gone", || !host.file().exists()).await;
    soon("its memory is given up", || {
        host.memory.0.lock().unwrap().regions.is_empty()
    })
    .await;
    working.end().await;
    host.end();
}

/// The machine as the vmm that runs it has it.
pub(super) fn built_there(host: &Host) -> machine::Machine {
    let running = host.processes.running.lock().unwrap();
    let (_, vmm) = running.values().next().expect("a vmm");
    let held = vmm.0.lock().unwrap();
    held.holding.clone().expect("a machine").0
}

async fn boots(socket: &Path) -> u64 {
    let answer = crate::vmm::orders(socket)
        .holding(vmm::HoldingRequest::default())
        .await
        .unwrap()
        .into_inner();
    match answer.holding {
        Some(vmm::holding_answer::Holding::Busy(busy)) => busy.boots,
        _ => panic!("the vmm has no machine"),
    }
}

/// A machine that came back is this worker's again, found by its socket: it
/// is not started, its vmm counts the boots it counted, it can be reached, a
/// point can be taken of it, and it can be stopped. Its file is gone, so
/// from then on it is a machine like any other.
#[tokio::test]
async fn a_machine_that_came_back_is_taken_back_without_a_start() {
    let host = Host::new("came-back").await;
    let socket = host.socket();
    host.processes.running.lock().unwrap()[&socket]
        .1
        .0
        .lock()
        .unwrap()
        .boots = 2;
    host.write(&host.record());
    let working = host.work(NOW);
    soon("the file is gone", || !host.file().exists()).await;
    let socket = working.sockets.read().unwrap()[&host.machine].clone();
    assert_eq!(boots(&socket).await, 2);
    assert_eq!(
        crate::work::runs::answer(&working.runs, &host.machine, None, false),
        crate::work::runs::Answer::Runs
    );
    assert_eq!(host.told(), "");
    want(
        &host.local,
        Want::Capture {
            machine: host.machine.clone(),
            point: "after".into(),
        },
    )
    .await;
    want(
        &host.local,
        until(Awaited::Ready {
            point: "after".into(),
        }),
    )
    .await;
    assert_eq!((host.starts(), host.processes.count()), (1, 1));
    let machine = host.local.state().machines[&host.machine].clone();
    assert_eq!(
        (machine.phase, machine.on),
        (Phase::Running, Some("worker-0".into()))
    );
    working.end().await;

    let working = host.work(NOW);
    host.stop().await;
    assert_eq!((host.starts(), host.processes.count()), (1, 0));
    working.end().await;
    host.end();
}

/// A machine that runs and is not the one its file means is not this
/// worker's: it is left running, nothing is done for it, and its file stays.
/// A person can still stop it.
#[tokio::test]
async fn a_machine_that_is_not_the_one_of_its_file_is_left_alone() {
    let host = Host::new("another-life").await;
    let with = |change: &dyn Fn(&mut Record)| {
        let mut record = host.record();
        change(&mut record);
        record
    };
    for (record, word) in [
        (with(&|record| record.boot = LATER.into()), LATER),
        (with(&|record| record.from = NOW.into()), "from boot"),
        (with(&|record| record.from = String::new()), "from boot"),
        (with(&|record| record.mode = "loose".into()), "mode loose"),
        (with(&|record| record.owner = Some(7)), "owner number 7"),
        (
            with(&|record| record.why = Some("a page is missing".into())),
            "a page is missing",
        ),
        (
            with(&|record| record.socket = Some("/elsewhere.sock".into())),
            "/elsewhere.sock",
        ),
    ] {
        host.write(&record);
        let working = host.work(NOW);
        host.is_told(&["does not take it back", word]).await;
        working.passes(5, &host).await;
        assert!(
            working.sockets.read().unwrap().is_empty(),
            "{word}: it is not reached through this worker"
        );
        assert_eq!(
            crate::work::runs::answer(&working.runs, &host.machine, None, true),
            crate::work::runs::Answer::CannotTell,
            "{word}: nor answered for"
        );
        assert!(host.file().exists());
        assert_eq!((host.starts(), host.processes.count()), (1, 1), "{word}");
        working.end().await;
    }

    // Its vmm ends while it is left alone: it is not started either.
    let working = host.work(NOW);
    host.is_told(&["does not take it back"]).await;
    host.lose_the_vmms();
    host.is_lost(&["did not come back"]).await;
    working.passes(5, &host).await;
    assert_eq!((host.starts(), host.phase()), (1, Phase::Stopped));
    working.end().await;
    host.end();
}

/// Whoever writes the files refuses the machine for good while the worker
/// looks at it, or after it took it back in a view that did not follow yet:
/// the worker does not take that file away, and the machine is not started.
#[tokio::test]
async fn a_file_that_is_written_anew_meanwhile_stays() {
    for case in ["runs", "taken-back", "stopped"] {
        let host = Host::new(&format!("written-anew-{case}")).await;
        host.write(&match case {
            "stopped" => host.refused("a page is missing"),
            _ => host.record(),
        });
        let anew = Record {
            until: Until::Reset,
            ..host.refused("processor 3 did not stop")
        };
        let (file, bytes) = (host.file(), serde_json::to_vec(&anew).unwrap());
        let write = move || std::fs::write(file, bytes).unwrap();
        let working = match case {
            "taken-back" => {
                host.local.behind(true);
                let working = host.work(NOW);
                soon("it is taken back", || {
                    working.sockets.read().unwrap().contains_key(&host.machine)
                })
                .await;
                working.passes(3, &host).await;
                write();
                host.local.behind(false);
                working
            }
            _ => {
                if case == "stopped" {
                    host.lose_the_vmms();
                    host.wants(Phase::Stopped).await;
                }
                host.local.when_asked(|_| write());
                host.work(NOW)
            }
        };
        if case == "taken-back" {
            working.passes(2, &host).await;
        }
        for _ in 0..20 {
            assert!(!working.says_that_it_runs(&host), "{case}: at any time");
            assert!(!working.is_reached(&host), "{case}: at any time");
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        working.passes(10, &host).await;
        let told = host.told();
        assert!(told.contains("processor 3 did not stop"), "{case}: {told}");
        assert!(host.file().exists(), "{case}");
        assert!(!working.is_reached(&host), "{case}");
        assert!(!working.says_that_it_runs(&host), "{case}");
        let vmms = usize::from(case != "stopped");
        assert_eq!((host.starts(), host.processes.count()), (1, vmms), "{case}");
        assert_eq!(host.phase(), Phase::Running, "{case}");
        working.end().await;
        host.end();
    }
}

/// When a file is written anew while a worker takes it away.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Meanwhile {
    /// Right before it is renamed.
    Before,
    /// Once it is read under its other name.
    After,
    /// As the last of it goes.
    AtTheEnd,
}

/// Writes a file anew once, as a worker takes it away.
struct Overtaken {
    file: PathBuf,
    anew: Mutex<Option<Vec<u8>>>,
    when: Meanwhile,
}

impl Overtaken {
    fn meets(&self, now: Meanwhile, path: &Path) {
        let its = path.file_stem() == self.file.file_stem();
        if its
            && now == self.when
            && let Some(anew) = self.anew.lock().unwrap().take()
        {
            std::fs::write(&self.file, anew).unwrap();
        }
    }
}

impl durable::Steps for Overtaken {
    fn write(&self, path: &Path, bytes: &[u8]) -> std::io::Result<()> {
        durable::Disk.write(path, bytes)
    }

    fn sync(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.sync(path)
    }

    fn rename(&self, from: &Path, to: &Path) -> std::io::Result<()> {
        self.meets(Meanwhile::Before, from);
        durable::Disk.rename(from, to)?;
        self.meets(Meanwhile::After, from);
        Ok(())
    }

    fn remove(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.remove(path)?;
        self.meets(Meanwhile::AtTheEnd, path);
        Ok(())
    }
}

/// The same when the file is written anew at the last moment, as this worker
/// takes it away.
#[tokio::test]
async fn a_file_that_is_written_anew_as_it_is_taken_away_stays() {
    use Meanwhile::{After, AtTheEnd, Before};
    for (case, when) in [
        ("runs", Before),
        ("runs", After),
        ("runs", AtTheEnd),
        ("stopped", Before),
        ("stopped", After),
        ("stopped", AtTheEnd),
    ] {
        let mut host = Host::new(&format!("overtaken-{case}-{when:?}")).await;
        let anew = Record {
            until: Until::Reset,
            ..host.refused("processor 3 did not stop")
        };
        host.steps = Some(Arc::new(Overtaken {
            file: host.file(),
            anew: Mutex::new(Some(serde_json::to_vec(&anew).unwrap())),
            when,
        }));
        let stopped = case == "stopped";
        if stopped {
            host.write(&host.refused("a page is missing"));
            host.lose_the_vmms();
        } else {
            host.write(&host.record());
        }
        let working = host.work(NOW);
        if stopped {
            // It is on no worker then: what holds it back is told once a
            // start is asked for.
            host.stop().await;
            working.passes(5, &host).await;
            host.wants(Phase::Running).await;
        } else {
            soon("it is told", || host.told().contains("written anew")).await;
            for _ in 0..20 {
                assert!(!working.says_that_it_runs(&host), "before the next look");
                assert!(!working.is_reached(&host), "before the next look");
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        }
        host.is_told(&["processor 3 did not stop"]).await;
        working.passes(10, &host).await;
        assert!(host.file().exists(), "{case}");
        assert_eq!(host.starts(), 1, "{case}");
        assert_eq!(host.phase() == Phase::Stopped, stopped, "{case}");
        working.end().await;
        host.end();
    }
}

/// A worker ended while it took a file away: for the next one it is there as
/// before, unless a newer one is there.
#[tokio::test]
async fn a_file_whose_worker_ended_as_it_took_it_away_is_there_still() {
    for (newer, why) in [(false, "a page is missing"), (true, "a layer is missing")] {
        let host = Host::new(&format!("half-taken-{newer}")).await;
        let aside = host.file().with_extension("taking");
        host.lose_the_vmms();
        host.write(&host.refused("a page is missing"));
        std::fs::rename(host.file(), &aside).unwrap();
        if newer {
            host.write(&host.refused(why));
        }
        let working = host.work(NOW);
        host.is_lost(&["did not come back", why]).await;
        soon("the file is gone", || !host.file().exists()).await;
        working.passes(5, &host).await;
        assert_eq!((host.starts(), aside.exists()), (1, false), "{newer}");
        working.end().await;
        host.end();
    }
}

/// A person stops a machine that runs and was not taken back: it ends, and
/// its file goes.
#[tokio::test]
async fn a_machine_left_alone_can_be_stopped() {
    let host = Host::new("alone-stopped").await;
    host.write(&Record {
        owner: Some(7),
        ..host.record()
    });
    let working = host.work(NOW);
    host.is_told(&["owner number 7"]).await;
    host.stop().await;
    soon("the file is gone", || !host.file().exists()).await;
    assert_eq!(host.processes.count(), 0);
    working.end().await;
    host.end();
}

/// The region of the machine as the worker's record names it, and its own
/// layer.
fn region_of(host: &Host) -> (RegionName, MemoryLayerName) {
    let regions = &host.memory.0.lock().unwrap().regions;
    assert_eq!(regions.len(), 1);
    let (name, (_, own)) = regions.first_key_value().unwrap();
    (name.clone(), own.clone())
}

/// A machine whose memory the host module does not have as the worker's
/// record names it is not taken back, with the module's reason where it has
/// one; so is one whose region's name has another machine's memory now, by
/// what the module lists or by the record where the layer's name does not say
/// whose it is. It stays so however often the worker starts again, also when
/// one of them ended before it had looked.
#[tokio::test]
async fn a_machine_whose_memory_is_not_the_one_it_had_is_not_taken_back() {
    let host = Host::new("other-memory").await;
    host.write(&host.record());
    let (name, own) = region_of(&host);
    let held = host.directory.path().join("held.json");
    let recorded = std::fs::read(&held).unwrap();
    let put_back = || {
        let mut module = host.memory.0.lock().unwrap();
        module.regions.clear();
        module.refused.clear();
        module.listing = Listing::Lists;
        module
            .regions
            .insert(name.clone(), (Vec::new(), own.clone()));
        std::fs::write(&held, &recorded).unwrap();
    };
    let another = |module: &mut Module| {
        module
            .regions
            .insert(name.clone(), (Vec::new(), "another".into()));
    };
    type Change<'a> = (&'a dyn Fn(&mut Module), &'a str);
    let changes: [Change<'_>; 6] = [
        (
            &|module| {
                module.regions.clear();
                module.refused = vec![
                    (None, "its name does not read".into()),
                    (Some(name.clone()), "page 7 has no note".into()),
                ];
            },
            "did not come back: page 7 has no note",
        ),
        (
            &|module| {
                module.regions.clear();
                module.refused = vec![
                    (Some("another".into()), "page 8 has no note".into()),
                    (None, "all of it is damaged".into()),
                ];
            },
            "does not read it says: all of it is damaged",
        ),
        (&|module| module.regions.clear(), "does not have it"),
        (&another, "its own layer is another"),
        (&|module| module.listing = Listing::Fails, "does not list"),
        (&|module| module.listing = Listing::Cannot, "cannot list"),
    ];
    for (change, word) in changes {
        put_back();
        change(&mut host.memory.0.lock().unwrap());
        for life in 0..3 {
            let records = Some(host.records(NOW, false));
            drop(host.worker(&host.local, &Sockets::default(), records));
            crate::waiting::forget(&host.machine);
            let working = host.work(NOW);
            host.is_told(&["does not take it back", word]).await;
            working.passes(5, &host).await;
            assert!(host.file().exists(), "{word}, life {life}");
            assert_eq!((host.starts(), host.processes.count()), (1, 1), "{word}");
            working.end().await;
        }
    }

    // Another machine of the record has a region of this name. It has a file
    // too, so nothing is given up for it.
    put_back();
    let unnamed = String::from("a-layer-of-any");
    let named_so = String::from_utf8(recorded.clone()).unwrap();
    let named_so = named_so.replace(&own.0, &unnamed);
    host.memory
        .0
        .lock()
        .unwrap()
        .regions
        .insert(name.clone(), (Vec::new(), unnamed.into()));
    let mut record: serde_json::Value = serde_json::from_str(&named_so).unwrap();
    record["newer"] = record["other-memory"].clone();
    std::fs::write(&held, serde_json::to_vec(&record).unwrap()).unwrap();
    let newer = Record {
        machine: "newer".into(),
        ..host.refused("a page is missing")
    };
    std::fs::write(
        host.folder().join("newer.json"),
        serde_json::to_vec(&newer).unwrap(),
    )
    .unwrap();
    host.local
        .change(|state| {
            let mut newer = state.machines[&host.machine].clone();
            newer.disks = Vec::new();
            state.machines.insert("newer".into(), newer);
        })
        .unwrap();
    let working = host.work(NOW);
    host.is_told(&["is machine newer's"]).await;
    working.end().await;
    host.end();
}

/// The Linux ended between a freeze of the machine's memory and the worker's
/// writing it down: the region has a new own layer over the one recorded,
/// which is there still. That is the machine's own memory.
#[tokio::test]
async fn a_machine_whose_freeze_the_end_cut_off_is_taken_back() {
    for knows in [true, false] {
        let host = Host::new(&format!("cut-freeze-{knows}")).await;
        host.write(&host.record());
        let (name, own) = region_of(&host);
        {
            let mut module = host.memory.0.lock().unwrap();
            module.layers.insert(own.clone());
            module
                .regions
                .insert(name, (vec![own], "after-the-freeze".into()));
        }
        let held = || std::fs::read_to_string(host.directory.path().join("held.json")).unwrap();
        let records = knows.then(|| host.records(NOW, false));
        drop(host.worker(&host.local, &Sockets::default(), records.clone()));
        assert_eq!(held().contains("\"had\""), knows, "what it had is kept");
        let working = host.work_with(records, &host.local);
        if knows {
            soon("the file is gone", || !host.file().exists()).await;
        }
        working.passes(3, &host).await;
        assert!(!held().contains("\"had\""), "until it is taken back");
        assert!(held().contains("after-the-freeze"));
        assert_eq!(host.told(), "");
        working.end().await;
        host.end();
    }
}

/// The worker starts while the machine is being brought back, though it is
/// not to: the vmm that waits for the machine's state is left alone as long
/// as the machine has its file, and the machine is this worker's once it
/// runs. With no file such a vmm is one a move left here, and is ended.
#[tokio::test]
async fn a_vmm_that_waits_for_its_machines_state_is_left_alone_while_the_file_is_there() {
    for (name, file) in [("awaited", true), ("left-of-a-move", false)] {
        let host = Host::new(name).await;
        let machine = built_there(&host);
        host.lose_the_vmms();
        let socket = host.directory.path().join("vmm").join("brought-back.sock");
        host.processes.spawn(&socket).unwrap();
        soon("the vmm listens", || crate::vmm::listened(&socket)).await;
        let mut orders = crate::vmm::orders(&socket);
        orders
            .prepare(vmm::PrepareRequest {
                machine: Some(machine),
                ..vmm::PrepareRequest::default()
            })
            .await
            .unwrap();
        if file {
            host.write(&host.record());
        }
        let working = host.work(NOW);
        if !file {
            soon("the vmm a move left is ended", || !socket.exists()).await;
            working.end().await;
            host.end();
            continue;
        }
        host.is_told(&["being brought back"]).await;
        host.wants(Phase::Stopped).await;
        working.passes(5, &host).await;
        host.wants(Phase::Running).await;
        working.passes(5, &host).await;
        assert_eq!((host.starts(), host.processes.count()), (1, 1));
        assert_eq!(host.phase(), Phase::Running);
        assert_eq!(
            crate::work::runs::answer(&working.runs, &host.machine, None, true),
            crate::work::runs::Answer::CannotTell
        );
        orders
            .restore(vmm::RestoreRequest::default())
            .await
            .unwrap();
        working.passes(1, &host).await;
        soon("the file is gone", || !host.file().exists()).await;
        assert_eq!(working.sockets.read().unwrap()[&host.machine], socket);
        assert_eq!((host.starts(), host.processes.count()), (1, 1));
        assert_eq!(host.told(), "");
        working.end().await;
        host.end();
    }
}

/// Whoever brings the machines back ended before this one's state came: its
/// vmm waits for ever, whether it was told of the machine or not. It is left
/// alone while the machine is to run. A stop ends it after a while, and the
/// machine is free: the next start is an ordinary one.
#[tokio::test]
async fn a_stop_ends_a_vmm_that_waits_for_its_machines_state_in_vain() {
    let waits = Duration::from_millis(300);
    for (name, told) in [("in-vain", true), ("in-vain-untold", false)] {
        let host = Host::new(name).await;
        let machine = built_there(&host);
        host.lose_the_vmms();
        let socket = host.directory.path().join("vmm").join("brought-back.sock");
        host.processes.spawn(&socket).unwrap();
        soon("the vmm listens", || crate::vmm::listened(&socket)).await;
        if told {
            let asked = vmm::PrepareRequest {
                machine: Some(machine),
                ..vmm::PrepareRequest::default()
            };
            crate::vmm::orders(&socket).prepare(asked).await.unwrap();
        }
        host.write(&Record {
            socket: Some(socket.clone()),
            ..host.record()
        });
        let records = || Some(host.records(NOW, false).waiting_for(waits));
        let working = host.work_with(records(), &host.local);
        host.is_told(&["being brought back", "a stop gives the machine up"])
            .await;
        tokio::time::sleep(waits * 2).await;
        working.passes(5, &host).await;
        assert_eq!((host.starts(), host.processes.count()), (1, 1));
        assert!(host.file().exists());

        host.stop().await;
        assert_eq!(host.processes.count(), 0, "{name}");
        soon("the file is gone", || !host.file().exists()).await;
        host.wants(Phase::Running).await;
        soon("it is started from its disks", || host.starts() == 2).await;
        working.passes(5, &host).await;
        let is = (host.starts(), host.processes.count(), host.told());
        assert_eq!(is, (2, 1, String::new()), "{name}");
        working.end().await;
        host.end();
    }
}

/// A vmm that was only just started for the machine has nothing yet: it is
/// not taken for a spare one, so another machine is started in another vmm.
#[tokio::test]
async fn a_vmm_started_for_a_machine_is_not_taken_for_a_spare_one() {
    let host = Host::new("not-a-spare").await;
    host.lose_the_vmms();
    let socket = host.directory.path().join("vmm").join("brought-back.sock");
    host.processes.spawn(&socket).unwrap();
    soon("the vmm listens", || crate::vmm::listened(&socket)).await;
    host.write(&Record {
        socket: Some(socket.clone()),
        ..host.record()
    });
    let working = host.work(NOW);
    host.is_told(&["being brought back"]).await;
    host.create("another-one", "10.64.0.4").await;
    assert_ne!(
        working.sockets.read().unwrap()[&MachineId::from("another-one")],
        socket
    );
    assert_eq!(host.processes.count(), 2);
    assert!(
        host.processes.running.lock().unwrap()[&socket]
            .1
            .0
            .lock()
            .unwrap()
            .holding
            .is_none()
    );
    working.end().await;
    host.end();
}

/// A worker ended after it had told a spare vmm which machine it is to keep,
/// and before it gave it that machine. The next one gives it no other machine,
/// which would be kept in the place of that one: it ends it. Where no machine
/// is kept, a spare vmm is used as ever.
#[tokio::test]
async fn a_spare_vmm_of_the_worker_before_is_given_no_machine() {
    for keeps in [true, false] {
        let host = Host::new(&format!("spare-before-{keeps}")).await;
        let socket = host.directory.path().join("vmm").join("spare.sock");
        host.processes.spawn(&socket).unwrap();
        soon("the vmm listens", || crate::vmm::listened(&socket)).await;
        let records = keeps.then(|| host.records(BEFORE, false));
        let working = host.work_with(records, &host.local);
        working.passes(3, &host).await;
        let is_there = || host.processes.running.lock().unwrap().contains_key(&socket);
        assert_eq!(is_there(), !keeps);
        host.create("another-one", "10.64.0.4").await;
        let its = working.sockets.read().unwrap()[&MachineId::from("another-one")].clone();
        assert_eq!(its == socket, !keeps);
        assert_eq!(host.processes.count(), 2);
        working.end().await;
        host.end();
    }
}

/// How the view of a worker that was just started again may differ from what
/// the cluster agreed: it is from before the machine came here, from before a
/// person started it, or from before it was made.
pub(super) const OLDER: [&str; 3] = ["elsewhere", "stopped", "unknown"];

impl Host {
    fn without_disks(&self) {
        self.local
            .change(|state| {
                let machine = state.machines.get_mut(&self.machine).unwrap();
                machine.disks.clear();
            })
            .unwrap();
    }

    /// Has the worker's view be an older one, which does not follow yet, and
    /// answers what the cluster agreed since.
    pub(super) fn older(&self, what: &str) -> State {
        let agreed = (*self.local.state()).clone();
        self.local.behind(true);
        self.local
            .change(|state| {
                let machine = state.machines.get_mut(&self.machine).unwrap();
                match what {
                    "elsewhere" => machine.on = Some("worker-1".into()),
                    "stopped" => (machine.wanted, machine.phase) = (Phase::Stopped, Phase::Stopped),
                    "here-before" => machine.arriving = None,
                    _ => {
                        state.machines.remove(&self.machine);
                    }
                }
            })
            .unwrap();
        agreed
    }

    /// The volumes that the storage server was told to let go, in whatever way.
    pub(super) fn let_go(&self) -> Vec<String> {
        let here = self.here.lock().unwrap();
        let ways = here
            .disks
            .iter()
            .filter(|(what, _)| ["give up", "let go"].contains(what));
        here.dropped
            .iter()
            .chain(ways.map(|(_, volume)| volume))
            .cloned()
            .collect()
    }

    pub(super) fn volume(&self) -> String {
        format!("{}.root", self.machine)
    }

    /// The view catches up with what the cluster agreed.
    pub(super) fn follows(&self, agreed: State) {
        self.local.change(|state| *state = agreed.clone()).unwrap();
        self.local.behind(false);
    }
}

/// While a worker's view does not follow the cluster, it is no reason to let
/// go of a strict machine that ended with the Linux before: once the view has
/// caught up, the machine stands still.
#[tokio::test]
async fn an_older_view_lets_no_strict_machine_go() {
    for what in OLDER {
        let host = Host::new(&format!("older-{what}")).await;
        host.local.label_strict(&host.machine, true);
        host.lose_the_vmms();
        let agreed = host.older(what);
        let working = host.work_with(Some(host.records(NOW, true)), &host.local);
        working.passes(5, &host).await;
        host.follows(agreed);
        host.is_told(&["recovery=strict", "not started from its disks"])
            .await;
        working.passes(10, &host).await;
        assert_eq!(host.starts(), 1, "{what}");
        working.end().await;
        host.end();
    }
}

/// So it is told while the view has the machine here and may be old in all
/// else.
#[tokio::test]
async fn a_strict_machine_waits_for_a_view_that_follows() {
    let host = Host::new("older-here").await;
    host.local.label_strict(&host.machine, true);
    host.lose_the_vmms();
    host.local.behind(true);
    let working = host.work_with(Some(host.records(NOW, true)), &host.local);
    host.is_told(&[
        "recovery=strict",
        "waits for this server's view of the cluster",
    ])
    .await;
    working.passes(10, &host).await;
    assert_eq!(host.starts(), 1);
    host.local.behind(false);
    host.is_told(&["recovery=strict", "stop it"]).await;
    working.end().await;
    host.end();
}

/// The label is not in the older view: the start that began without it waits
/// until the view follows and looks at the label once more, whether the
/// storage server opens the machine's disk only then, has it open already, or
/// the machine has none.
#[tokio::test]
async fn a_label_that_an_older_view_lacks_stops_the_start_that_began_without_it() {
    for disk in ["opened then", "open", "none"] {
        let name = format!("older-label-{}", disk.replace(' ', "-"));
        let host = Host::new(&name).await;
        host.lose_the_vmms();
        host.local.behind(true);
        if disk == "opened then" {
            let mut here = host.here.lock().unwrap();
            here.warmed.clear();
            here.warming_slowly.insert(format!("{name}.root"));
        }
        if disk == "none" {
            host.without_disks();
        }
        let working = host.work_with(Some(host.records(NOW, true)), &host.local);
        working.passes(10, &host).await;
        assert_eq!(host.starts(), 1, "{name}: the view does not follow yet");
        host.local.label_strict(&host.machine, true);
        host.local.behind(false);
        host.here.lock().unwrap().warming_slowly.clear();
        host.is_told(&["recovery=strict", "not started from its disks"])
            .await;
        working.passes(10, &host).await;
        assert_eq!(host.starts(), 1, "{name}");
        working.end().await;
        host.end();
    }
}

/// The view catches up while the worker looks at its machines: what it read
/// before that is no older for it. A machine that did not come back is stopped
/// and not started, a strict one without a file stands still, and one that
/// came back runs on.
#[tokio::test]
async fn a_view_that_catches_up_meanwhile_makes_nothing_older_true() {
    for what in OLDER {
        for case in ["refused", "strict", "back"] {
            let host = Host::new(&format!("catches-up-{what}-{case}")).await;
            match case {
                "refused" => host.write(&host.refused("a page is missing")),
                "strict" => host.local.label_strict(&host.machine, true),
                _ => host.write(&host.record()),
            }
            if case != "back" {
                host.lose_the_vmms();
            }
            let agreed = host.older(what);
            host.local.catches_up_when_asked(agreed);
            let working = host.work_with(Some(host.records(NOW, true)), &host.local);
            working.passes(10, &host).await;
            assert_eq!(host.starts(), 1, "{what} {case}");
            if case == "back" {
                assert_eq!(host.processes.count(), 1, "{what}: it runs on");
                soon("the file is gone", || !host.file().exists()).await;
                assert_eq!(host.told(), "", "{what}");
            } else if case == "refused" {
                host.is_lost(&["a page is missing"]).await;
            } else {
                assert!(host.told().contains("stop it"), "{what} {case}");
            }
            working.end().await;
            host.end();
        }
    }
}

/// The reason why a machine that did not come back was stopped stays while the
/// machine's disk waits for the storage server's word, and after that.
#[tokio::test]
async fn the_reason_of_a_lost_machine_stays_while_its_disk_waits_to_be_let_go() {
    let host = Host::new("lost-and-waits").await;
    host.write(&host.refused("a page is missing"));
    host.lose_the_vmms();
    let says = Arc::new(tokio::sync::Notify::new());
    host.here.lock().unwrap().holds_later = Some(says.clone());
    let working = host.work(NOW);
    host.is_lost(&["a page is missing"]).await;
    soon("its file goes", || !host.file().exists()).await;
    working.passes(10, &host).await;
    assert_eq!(
        host.let_go(),
        [""; 0],
        "the storage server said nothing yet"
    );
    host.is_lost(&["a page is missing"]).await;
    says.notify_one();
    soon("its disk is let go", || !host.let_go().is_empty()).await;
    working.passes(3, &host).await;
    host.is_lost(&["a page is missing"]).await;
    working.end().await;
    host.end();
}

/// An ordinary machine that ended with the Linux before waits for the view
/// too, since that it is one shows only there: it says so, and starts once the
/// view follows. On a host without the folder nothing is asked of the view.
#[tokio::test]
async fn an_ordinary_machine_starts_once_the_view_follows() {
    for (knows, disk) in [(true, true), (true, false), (false, true)] {
        let host = Host::new(&format!("never-follows-{knows}-{disk}")).await;
        host.lose_the_vmms();
        host.local.behind(true);
        if !disk {
            host.without_disks();
        }
        let records = knows.then(|| host.records(NOW, true));
        let working = host.work_with(records, &host.local);
        if knows {
            let waits = || host.is_not_done();
            soon("it says that it waits", || {
                waits().contains("view of the cluster to catch up")
            })
            .await;
            working.passes(10, &host).await;
            assert_eq!(host.starts(), 1);
            host.local.behind(false);
            soon("it waits no more", || waits().is_empty()).await;
        }
        soon("it is started from its disks", || host.starts() == 2).await;
        soon("it says so", || again(&host).is_empty() != knows).await;
        assert_eq!(host.told(), "");
        working.end().await;
        host.end();
    }
}

/// A machine with a file is refused, whatever an older view says: that view's
/// stop is no person's word that its memory is given up.
#[tokio::test]
async fn an_older_view_does_not_take_the_file_of_a_machine_away() {
    for what in OLDER {
        let host = Host::new(&format!("older-file-{what}")).await;
        host.write(&host.refused("a page is missing"));
        host.lose_the_vmms();
        let agreed = host.older(what);
        let working = host.work(NOW);
        working.passes(5, &host).await;
        assert!(host.file().exists(), "{what}");
        assert_eq!(host.told().is_empty(), what != "stopped", "{what}");
        assert_eq!(host.let_go(), [""; 0], "{what}: its disks stay here");
        host.follows(agreed);
        host.is_lost(&["did not come back", "a page is missing"])
            .await;
        working.passes(10, &host).await;
        assert_eq!((host.starts(), host.file().exists()), (1, false), "{what}");
        working.end().await;
        host.end();
    }
}

/// That an older view has a machine on another server, or not at all, is no
/// reason to give up anything of one that this worker's record has: neither
/// while the files do not read, nor where a strict one that ended has none.
/// Once the view follows, one that is out of the cluster is let go.
#[tokio::test]
async fn an_older_view_gives_up_nothing_that_this_worker_has() {
    for what in ["elsewhere", "unknown"] {
        for reads in [true, false] {
            let host = Host::new(&format!("older-keeps-{what}-{reads}")).await;
            host.local.label_strict(&host.machine, reads);
            host.lose_the_vmms();
            if !reads {
                std::fs::remove_dir(host.folder()).unwrap();
            }
            let agreed = host.older(what);
            let working = host.work_with(Some(host.records(NOW, true)), &host.local);
            working.passes(10, &host).await;
            let has = || {
                let held = lock(&working.shared.held).0.get(&host.machine).cloned();
                held.is_some_and(|held| !held.volumes.is_empty())
            };
            assert_eq!(host.let_go(), [""; 0], "{what} {reads}");
            assert!(has(), "{what} {reads}: its record stays");
            host.follows(agreed);
            working.passes(10, &host).await;
            assert_eq!(host.let_go(), [""; 0], "{what} {reads}: it is here");
            assert!(has(), "{what} {reads}");
            host.local
                .change(|state| drop(state.machines.remove(&host.machine)))
                .unwrap();
            soon("it goes with the machine", || !has()).await;
            // It is told as the machine leaves, and in the same look as a disk
            // that no machine here uses.
            let let_go: BTreeSet<String> = host.let_go().into_iter().collect();
            assert_eq!(let_go, [host.volume()].into(), "{what} {reads}");
            assert_eq!(host.starts(), 1, "{what} {reads}");
            working.end().await;
            host.end();
        }
    }
}

/// A machine that came back runs on under an older view that has it stopped,
/// elsewhere or not at all, also while the files do not read, and is taken
/// back once the view follows.
#[tokio::test]
async fn an_older_view_does_not_end_a_machine_that_came_back() {
    for what in OLDER {
        for reads in [true, false] {
            let host = Host::new(&format!("older-back-{what}-{reads}")).await;
            host.write(&host.record());
            let (folder, away) = (host.folder(), host.directory.path().join("away"));
            if !reads {
                std::fs::rename(&folder, &away).unwrap();
            }
            let agreed = host.older(what);
            let working = host.work(NOW);
            working.passes(10, &host).await;
            assert_eq!(host.processes.count(), 1, "{what} {reads}: it runs on");
            if !reads {
                std::fs::rename(&away, &folder).unwrap();
                working.passes(5, &host).await;
            }
            assert!(host.file().exists(), "{what}");
            host.follows(agreed);
            soon("the file is gone", || !host.file().exists()).await;
            working.passes(5, &host).await;
            assert_eq!((host.starts(), host.processes.count()), (1, 1), "{what}");
            assert_eq!(host.told(), "", "{what}");
            working.end().await;
            host.end();
        }
    }
}

/// While a vmm here does not say which machine it has, no machine that it may
/// have counts as one that did not come back: nothing of it is let go, it is
/// not started, and the cluster is told that this vmm does not answer. Once the
/// vmm answers, each goes on as if it had answered at once.
#[tokio::test]
async fn nothing_of_a_machine_goes_while_a_vmm_does_not_say_which_one_it_has() {
    for (now, file) in [("here", true), ("elsewhere", true), ("removed", false)] {
        let host = Host::new(&format!("behind-a-late-one-{now}")).await;
        if file {
            host.write(&host.record());
        }
        let before = crate::waiting::told(&host.machine).len();
        let failing = &host.processes.starts.holding_fails;
        failing.store(usize::MAX, std::sync::atomic::Ordering::SeqCst);
        host.now(now);
        let working = host.work(NOW);
        working.passes(10, &host).await;
        assert_eq!(host.let_go(), [""; 0], "{now}");
        assert!(host.has(&working), "{now}: its record stays");
        assert_eq!(
            host.file().exists(),
            file,
            "{now}: whether it came back is open"
        );
        assert_eq!(host.processes.count(), 1, "{now}: it runs on");
        let told = crate::waiting::told(&host.machine).split_off(before);
        let says = |what: &str| told.iter().flatten().any(|why| why.contains(what));
        assert!(!says("did not come back"), "{now}: {told:?}");
        assert_eq!(says("does not say which machine"), now == "here", "{now}");
        failing.store(0, std::sync::atomic::Ordering::SeqCst);
        host.wake();
        soon("its file goes", || !host.file().exists()).await;
        if now == "here" {
            working.passes(3, &host).await;
            assert!(host.has(&working), "it is this worker's");
            assert_eq!(host.let_go(), [""; 0]);
            assert_eq!(host.processes.count(), 1, "it runs on");
        } else {
            soon("it is ended", || host.processes.count() == 0).await;
            soon("its record goes", || !host.has(&working)).await;
            assert_eq!(host.let_go_once(), [host.volume()].into(), "{now}");
        }
        assert_eq!(host.starts(), 1, "{now}");
        working.end().await;
        host.end();
    }
}

/// A machine came back here, and the cluster has it elsewhere since, or not at
/// all: its vmm is ended by its process though it does not say which machine it
/// has, and nothing of the machine is let go before that process is gone.
#[tokio::test]
async fn a_vmm_that_says_nothing_is_ended_when_its_machine_is_not_this_workers_any_more() {
    for (now, outlived) in [
        ("elsewhere", false),
        ("removed", false),
        ("elsewhere", true),
    ] {
        let host = Host::new(&format!("silent-since-{now}-{outlived}")).await;
        host.write(&Record {
            socket: Some(host.socket()),
            ..host.record()
        });
        let failing = &host.processes.starts.holding_fails;
        failing.store(usize::MAX, std::sync::atomic::Ordering::SeqCst);
        if outlived {
            *host.processes.ends.lock().unwrap() = Ends::Outlived;
        }
        // Not in a view that may be from before it came.
        host.local.behind(true);
        host.now(now);
        let working = host.work(NOW);
        working.passes(10, &host).await;
        assert_eq!(host.processes.count(), 1, "{now}");
        let told_to_end = host.processes.ended_within.lock().unwrap().len();
        assert_eq!(told_to_end, 0, "{now}");
        host.local.behind(false);
        if outlived {
            let ended = || !host.processes.ended_within.lock().unwrap().is_empty();
            soon("it is told to end", ended).await;
            working.passes(10, &host).await;
            assert_eq!(host.processes.count(), 1, "its process is there still");
            assert!(host.file().exists(), "nothing counts as over");
            assert!(host.has(&working), "its record stays");
            assert_eq!(host.let_go(), [""; 0]);
            host.lose_the_vmms();
        }
        soon("it is ended", || host.processes.count() == 0).await;
        soon("its file goes", || !host.file().exists()).await;
        soon("its record goes", || !host.has(&working)).await;
        assert_eq!(host.let_go_once(), [host.volume()].into(), "{now}");
        assert_eq!(host.starts(), 1, "{now}");
        assert_eq!(host.told(), "", "nothing is told of it here");
        working.end().await;
        host.end();
    }
}

/// What was written down of a machine that is over for good, and that the
/// cluster has elsewhere, is not forgotten while its vmm may be one that does
/// not answer: found by then, that vmm is ended and not kept.
#[tokio::test]
async fn a_machine_that_is_over_is_not_forgotten_while_a_vmm_says_nothing() {
    let host = Host::new("over-behind-a-late-one").await;
    host.over_for_good("it had begun to run and was ended");
    host.now("elsewhere");
    let failing = &host.processes.starts.holding_fails;
    failing.store(usize::MAX, std::sync::atomic::Ordering::SeqCst);
    let working = host.work(BEFORE);
    working.passes(10, &host).await;
    assert_eq!(host.processes.count(), 1);
    failing.store(0, std::sync::atomic::Ordering::SeqCst);
    host.wake();
    soon("it is ended", || host.processes.count() == 0).await;
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}

/// The work for a machine ended without handing back its vmm, which says
/// nothing when it is asked: it is asked again, and the machine is neither
/// started a second time nor let go.
#[tokio::test]
async fn a_vmm_that_is_lost_with_a_task_and_says_nothing_is_asked_again() {
    let host = Host::new("lost-with-a-task").await;
    let working = host.work(BEFORE);
    working.passes(3, &host).await;
    let failing = &host.processes.starts.holding_fails;
    *host.processes.ends.lock().unwrap() = Ends::Panics;
    host.now("removed");
    let ended = || !host.processes.ended_within.lock().unwrap().is_empty();
    soon("its vmm is to end", ended).await;
    failing.store(usize::MAX, std::sync::atomic::Ordering::SeqCst);
    working.passes(10, &host).await;
    assert_eq!(host.processes.count(), 1, "its vmm is there still");
    assert!(host.has(&working), "its record stays");
    assert_eq!(host.let_go(), [""; 0]);
    *host.processes.ends.lock().unwrap() = Ends::Well;
    failing.store(0, std::sync::atomic::Ordering::SeqCst);
    host.wake();
    soon("it is ended", || host.processes.count() == 0).await;
    soon("its record goes", || !host.has(&working)).await;
    assert_eq!(host.let_go_once(), [host.volume()].into());
    working.end().await;
    host.end();
}

/// A machine came back here, and while this server was down a person had it
/// brought to another worker: it is ended here, also one without a disk, which
/// no storage server refuses, and one its vmm has ended by itself. Nothing is
/// told of it: the other worker speaks. A view that does not follow yet is no
/// reason to end it, nor to take its file away.
#[tokio::test]
async fn a_machine_that_is_elsewhere_since_is_ended_here() {
    for (how, behind) in [
        ("runs", true),
        ("runs", false),
        ("no-disk", true),
        ("no-disk", false),
        ("ended", false),
    ] {
        let host = Host::new(&format!("since-elsewhere-{how}-{behind}")).await;
        host.write(&host.record());
        if how == "no-disk" {
            host.without_disks();
        }
        if how == "ended" {
            host.keeping(|keeping| keeping.ended = Some("volume root is not here".into()));
        }
        let before = crate::waiting::told(&host.machine).len();
        let elsewhere = || {
            host.local
                .change(|state| {
                    let machine = state.machines.get_mut(&host.machine).unwrap();
                    machine.on = Some("worker-1".into());
                })
                .unwrap();
        };
        host.local.behind(behind);
        if !behind {
            elsewhere();
        }
        let working = host.work(NOW);
        if behind {
            working.passes(10, &host).await;
            assert_eq!(host.processes.count(), 1, "{how}: it runs on");
            assert!(host.file().exists(), "{how}: where it belongs is not known");
            elsewhere();
            host.local.behind(false);
        }
        soon("it is ended", || host.processes.count() == 0).await;
        soon("the file is gone", || !host.file().exists()).await;
        working.passes(5, &host).await;
        assert_eq!(host.starts(), 1, "{how}");
        // The one word that virtax's worker says of every machine it finds,
        // which the cluster takes only from the worker the machine is on.
        let told = crate::waiting::told(&host.machine).split_off(before);
        assert_eq!(told, [None], "{how}");
        let state = host.local.state();
        let machine = &state.machines[&host.machine];
        assert_eq!(
            (machine.on.clone(), machine.wanted, machine.phase),
            (Some("worker-1".into()), Phase::Running, Phase::Running),
            "{how}: what the cluster has of it stands"
        );
        working.end().await;
        host.end();
    }
}

/// Its storage server refuses a disk of a machine that came back and that the
/// cluster still has here: its vmm ends it, and it says why. It is not started
/// from its disks by itself, also not after the worker was started again. A
/// person stops it and starts it.
#[tokio::test]
async fn a_machine_whose_vmm_ended_it_for_good_is_not_started_by_itself() {
    let host = Host::new("ended-for-good").await;
    host.write(&host.record());
    let working = host.work(NOW);
    soon("it is taken back", || !host.file().exists()).await;
    host.keeping(|keeping| keeping.ended = Some("volume root is not here".into()));
    let why = "must not run here: volume root is not here";
    host.is_told(&[why, "stop it"]).await;
    let says = || crate::waiting::reason(&host.machine, Source::Worker).unwrap_or_default();
    working.passes(20, &host).await;
    assert_eq!((host.starts(), host.phase()), (1, Phase::Running));
    assert_eq!(says(), "", "it is told once");
    working.end().await;
    for vmm in [true, false] {
        crate::waiting::forget(&host.machine);
        if !vmm {
            host.lose_the_vmms();
        }
        let working = host.work(NOW);
        host.is_told(&[why, "stop it"]).await;
        working.passes(20, &host).await;
        assert_eq!((host.starts(), host.phase()), (1, Phase::Running), "{vmm}");
        working.end().await;
    }
    let working = host.work(NOW);

    host.stop().await;
    host.keeping(|keeping| keeping.ended = None);
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("ended-for-good", Phase::Running)).await;
    soon("it says nothing more", || {
        says().is_empty() && host.told().is_empty()
    })
    .await;
    assert_eq!(host.starts(), 2);
    working.end().await;
    host.end();
}

/// A worker wrote down that the machine is over for good and ended before it
/// had ended the vmm. The next one ends it, also when the machine came back
/// from a crash in between, and when the cluster has it elsewhere by now. What
/// was written down stays: the machine is started when a person stopped it
/// and starts it.
#[tokio::test]
async fn a_machine_that_is_over_for_good_and_still_runs_is_ended() {
    const WHY: &str = "it had begun to run and was ended";
    for (how, boot) in [("runs", BEFORE), ("came-back", NOW), ("elsewhere", BEFORE)] {
        let name = format!("over-and-runs-{how}");
        let host = Host::new(&name).await;
        host.over_for_good(WHY);
        if how == "came-back" {
            host.write(&host.record());
        }
        if how == "elsewhere" {
            host.local
                .change(|state| {
                    let machine = state.machines.get_mut(&host.machine).unwrap();
                    machine.on = Some("worker-1".into());
                })
                .unwrap();
        }
        let working = host.work(boot);
        soon("its vmm is ended", || host.processes.count() == 0).await;
        working.passes(10, &host).await;
        assert_eq!(host.starts(), 1, "{name}");
        if how == "elsewhere" {
            assert_eq!(host.told(), "", "the other worker speaks");
            working.end().await;
            host.end();
            continue;
        }
        // With a file it is one that did not come back.
        if how == "came-back" {
            host.is_lost(&[WHY]).await;
        } else {
            host.is_told(&[WHY, "stop it"]).await;
        }
        working.end().await;
        crate::waiting::forget(&host.machine);
        let working = host.work(boot);
        if how != "came-back" {
            host.is_told(&[WHY, "stop it"]).await;
        }
        working.passes(10, &host).await;
        assert_eq!((host.starts(), host.processes.count()), (1, 0), "{name}");
        if how != "came-back" {
            host.stop().await;
        }
        soon("it is told nothing more", || {
            host.wake();
            host.told().is_empty()
        })
        .await;
        host.wants(Phase::Running).await;
        want(&host.local, phase_of(&name, Phase::Running)).await;
        assert_eq!(host.starts(), 2, "{name}");
        working.end().await;
        host.end();
    }
}

/// A machine that moved here is ended for good by its vmm while the cluster
/// has it arriving still, since what this worker says of it does not get
/// through. It is not started again, also not once that vmm is gone.
#[tokio::test]
async fn a_machine_that_is_over_while_it_arrives_is_not_started_again() {
    for strict in [true, false] {
        let host = Host::new(&format!("over-arriving-{strict}")).await;
        host.local.label_strict(&host.machine, strict);
        host.local.drop_transitions(true);
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                machine.arriving = Some("worker-1".into());
            })
            .unwrap();
        let working = host.work(BEFORE);
        working.passes(3, &host).await;
        host.keeping(|keeping| keeping.ended = Some("volume root is not here".into()));
        let why = "must not run here: volume root is not here";
        host.is_told(&[why, "stop it"]).await;
        host.lose_the_vmms();
        working.passes(20, &host).await;
        assert_eq!(host.starts(), 1, "{strict}");
        working.end().await;
        let working = host.work(NOW);
        host.is_told(&[why, "stop it"]).await;
        working.passes(20, &host).await;
        assert_eq!(host.starts(), 1, "{strict}: also by the next worker");
        working.end().await;
        host.end();
    }
}

/// So it is when the view of the worker that finds it is older than the
/// machine's move here, and has it here from the time before it went away:
/// once it has caught up, the machine arrives, and it is the one that is over
/// for all that.
#[tokio::test]
async fn a_move_here_that_the_view_shows_later_does_not_undo_that_it_is_over() {
    for (strict, next) in [(true, false), (false, false), (true, true), (false, true)] {
        let host = Host::new(&format!("over-unseen-{strict}-{next}")).await;
        host.local.label_strict(&host.machine, strict);
        host.local.drop_transitions(true);
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                machine.arriving = Some("worker-1".into());
            })
            .unwrap();
        let agreed = host.older("here-before");
        host.keeping(|keeping| keeping.ended = Some("volume root is not here".into()));
        let mut working = host.work(BEFORE);
        let ended = host.directory.path().join("ended.json");
        soon("it is written down", || {
            std::fs::read_to_string(&ended).is_ok_and(|text| text.contains("root is not here"))
        })
        .await;
        host.lose_the_vmms();
        if next {
            working.end().await;
            working = host.work(BEFORE);
            working.passes(3, &host).await;
        }
        host.follows(agreed);
        host.is_told(&["volume root is not here", "stop it"]).await;
        working.passes(20, &host).await;
        assert_eq!(host.starts(), 1, "{strict} {next}");
        working.end().await;
        host.end();
    }
}

/// The same before this worker took the machine back: its file stays, and
/// why its vmm ended it is told also once that vmm is gone.
#[tokio::test]
async fn why_a_vmm_ended_a_machine_outlives_the_vmm() {
    let host = Host::new("ended-before").await;
    host.write(&host.record());
    host.keeping(|keeping| keeping.ended = Some("volume root is not here".into()));
    for vmm in [true, false] {
        if !vmm {
            host.lose_the_vmms();
        }
        crate::waiting::forget(&host.machine);
        let working = host.work(NOW);
        let word = if vmm {
            "take it back"
        } else {
            "did not come back"
        };
        if vmm {
            host.is_told(&[word]).await;
            working.passes(10, &host).await;
            assert_eq!((host.starts(), host.phase()), (1, Phase::Running));
            assert!(host.file().exists());
        } else {
            host.is_lost(&[word, "volume root is not here"]).await;
            soon("the file is gone", || !host.file().exists()).await;
            assert_eq!(host.starts(), 1);
        }
        working.end().await;
    }
    let working = host.work(NOW);
    host.keeping(|keeping| keeping.ended = None);
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("ended-before", Phase::Running)).await;
    assert_eq!((host.starts(), host.told()), (2, String::new()));
    working.end().await;
    host.end();
}

/// A vmm that dies while this host's Linux and the worker go on is no end of a
/// Linux: the machine is reported stopped as virtax does it, says nothing, and
/// can be started again.
#[tokio::test]
async fn a_vmm_that_dies_under_the_worker_ends_its_machine_as_ever() {
    let host = Host::new("dies-under-it").await;
    let working = host.work(BEFORE);
    working.passes(3, &host).await;
    assert_eq!(host.starts(), 1);
    host.lose_the_vmms();
    soon("it is reported stopped", || {
        host.wake();
        host.phase() == Phase::Stopped
    })
    .await;
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("dies-under-it", Phase::Running)).await;
    working.passes(5, &host).await;
    assert_eq!(host.starts(), 2);
    assert_eq!((host.told(), again(&host)), (String::new(), String::new()));
    assert_eq!(host.processes.count(), 1);
    working.end().await;
    host.end();
}

/// A machine that runs elsewhere now is told nothing from here: what its own
/// worker tells the cluster of it stands.
#[tokio::test]
async fn nothing_is_told_of_a_machine_that_is_elsewhere() {
    let host = Host::new("elsewhere-now").await;
    host.write(&Record {
        until: Until::Reset,
        ..host.refused("a processor did not stop")
    });
    host.lose_the_vmms();
    host.older("elsewhere");
    host.local.behind(false);
    let before = crate::waiting::told(&host.machine).len();
    let working = host.work(NOW);
    working.passes(5, &host).await;
    assert_eq!(crate::waiting::told(&host.machine)[before..], []);
    assert!(host.file().exists(), "it may still run here");
    working.end().await;
    host.end();
}

/// A machine on its way here from another worker comes with its memory, so
/// that it ended here before is no reason to hold it. Only when it comes
/// without is a strict one not started, and an ordinary one is, which is no
/// start after the end of this host's Linux. So it is with one that was over
/// for good before it went elsewhere.
#[tokio::test]
async fn a_machine_that_moves_here_is_not_held_for_what_ended_here() {
    for (strict, over) in [(true, false), (false, false), (true, true), (false, true)] {
        let host = Host::new(&format!("moves-here-{strict}-{over}")).await;
        host.local.label_strict(&host.machine, strict);
        if over {
            host.over_for_good("its vmm ended it");
        }
        host.lose_the_vmms();
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                machine.arriving = Some("worker-1".into());
            })
            .unwrap();
        let working = host.work_with(Some(host.records(NOW, true)), &host.local);
        if strict {
            soon("its start is refused at its last step", || {
                crate::waiting::reason(&host.machine, Source::Worker)
                    .is_some_and(|why| why.contains("recovery=strict"))
            })
            .await;
        } else {
            soon("it is started", || host.starts() == 2).await;
        }
        working.passes(5, &host).await;
        assert_eq!((host.told(), again(&host)), Default::default());
        assert_eq!(host.starts(), if strict { 1 } else { 2 });
        working.end().await;
        host.end();
    }
}

/// A machine was on its way here when the host's Linux ended, and its file says
/// that it did not come back. The server that it comes from may still have its
/// memory, and a stop would have that one give it up: no text asks for a stop.
/// Nor does this worker say that the machine did not run here: the other server
/// would let its older copy run on.
/// After a restart by the firmware the file is of the past, and what is sent
/// here is judged as any machine that arrives.
#[tokio::test]
async fn nothing_asks_for_a_stop_of_a_machine_that_was_on_its_way_here() {
    for strict in [false, true] {
        let host = Host::new(&format!("on-its-way-{strict}")).await;
        host.local.label_strict(&host.machine, strict);
        host.lose_the_vmms();
        host.write(&Record {
            mode: if strict { "strict" } else { "keep" }.into(),
            ..host.refused("its vmm was only made ready")
        });
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                machine.arriving = Some("worker-1".into());
            })
            .unwrap();
        let working = host.work(NOW);
        host.is_told(&[
            "on its way here from worker-1",
            "its vmm was only made ready",
            "Do not stop it: worker-1 may still have",
        ])
        .await;
        working.passes(5, &host).await;
        for told in [host.told(), host.is_not_done()] {
            assert!(!told.contains("stop it: after"), "{told}");
        }
        // It may have run here for a moment that worker-1 has not heard of.
        for keep in [false, true] {
            assert_eq!(
                crate::work::runs::answer(&working.runs, &host.machine, None, keep),
                crate::work::runs::Answer::CannotTell
            );
        }
        assert_eq!(host.starts(), 1);
        assert!(host.file().exists());
        working.end().await;

        // What a worker says ends with its program, and here both are one.
        crate::waiting::over(&host.machine, Source::Raised);
        let working = host.work_with(Some(host.records(LATER, true)), &host.local);
        soon("the file is gone", || !host.file().exists()).await;
        working.passes(5, &host).await;
        assert_eq!(host.told(), "");
        assert_eq!(host.starts(), if strict { 1 } else { 2 });
        working.end().await;
        host.end();
    }
}

/// The files in docs/raised are what the page docs/RAISED.md shows to whoever
/// writes them: this worker reads each as it is meant, and the page has a row
/// for every field and for no other.
#[tokio::test]
async fn the_files_shown_to_whoever_writes_them_are_read_as_they_are_meant() {
    let docs = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../docs");
    let Ok(page) = std::fs::read_to_string(docs.join("RAISED.md")) else {
        panic!("{} has no RAISED.md", docs.display());
    };
    let read = |name: &str| -> Record {
        let bytes = std::fs::read(docs.join("raised").join(name)).unwrap();
        serde_json::from_slice(&bytes).unwrap_or_else(|error| panic!("{name}: {error}"))
    };
    let comes_back = read("mch_comes_back.json");
    let meant = Record {
        machine: "mch_comes_back".into(),
        mode: "keep".into(),
        from: BEFORE.into(),
        boot: NOW.into(),
        owner: None,
        until: Until::Stop,
        why: None,
        socket: Some("/run/virtax/vmm/vmm-7f3a.sock".into()),
    };
    assert_eq!(comes_back, meant);
    let refused = Record {
        machine: "mch_refused".into(),
        mode: "strict".into(),
        until: Until::Reset,
        why: Some("processor 3 did not stop".into()),
        socket: None,
        ..meant
    };
    assert_eq!(read("mch_refused.json"), refused);

    let serde_json::Value::Object(fields) = serde_json::to_value(&refused).unwrap() else {
        panic!("a file is one object");
    };
    let fields: BTreeSet<&str> = fields.keys().map(String::as_str).collect();
    let rows = page.split("## Who writes it").next().unwrap().lines();
    let rows = rows.filter_map(|row| row.strip_prefix("| `")?.split('`').next());
    assert_eq!(rows.collect::<BTreeSet<_>>(), fields);
    let shown = page.lines().find(|line| line.starts_with("{\"machine\""));
    let shown: Record = serde_json::from_str(shown.expect("the page shows a file")).unwrap();
    assert_eq!(shown, comes_back);

    // A worker takes back the machine of such a file, and refuses the other.
    for (record, back) in [(comes_back, true), (refused, false)] {
        let host = Host::new(&record.machine).await;
        // The page names a vmm of another server.
        let socket = record.socket.as_ref().map(|_| host.socket());
        host.write(&Record { socket, ..record });
        if !back {
            host.lose_the_vmms();
        }
        let working = host.work(NOW);
        if back {
            soon("the file is gone", || !host.file().exists()).await;
        } else {
            host.is_told(&["did not come back", "processor 3 did not stop"])
                .await;
        }
        working.passes(3, &host).await;
        assert_eq!((host.starts(), host.file().exists()), (1, !back));
        working.end().await;
        host.end();
    }
}

/// The machine is brought back only after the worker has started: its vmm is
/// looked for at the socket its file names, for as long as the file is there.
#[tokio::test]
async fn a_machine_brought_back_after_the_worker_started_is_taken_back() {
    let host = Host::new("late").await;
    let machine = built_there(&host);
    host.lose_the_vmms();
    let socket = host.directory.path().join("vmm").join("brought-back.sock");
    host.write(&Record {
        socket: Some(socket.clone()),
        ..host.record()
    });
    let working = host.work(NOW);
    host.is_told(&["is being brought back", "how that ends has not been said"])
        .await;
    working.passes(3, &host).await;
    assert_eq!(
        crate::work::runs::answer(&working.runs, &host.machine, None, true),
        crate::work::runs::Answer::CannotTell,
        "its vmm may come yet"
    );
    host.processes.spawn(&socket).unwrap();
    soon("the vmm listens", || crate::vmm::listened(&socket)).await;
    working.passes(3, &host).await;
    assert_eq!(host.processes.count(), 1, "it is left alone");
    let mut orders = crate::vmm::orders(&socket);
    orders
        .prepare(vmm::PrepareRequest {
            machine: Some(machine),
            ..vmm::PrepareRequest::default()
        })
        .await
        .unwrap();
    host.is_told(&["being brought back", "its vmm waits"]).await;
    orders
        .restore(vmm::RestoreRequest::default())
        .await
        .unwrap();
    working.passes(1, &host).await;
    soon("the file is gone", || !host.file().exists()).await;
    assert_eq!(working.sockets.read().unwrap()[&host.machine], socket);
    assert_eq!((host.starts(), host.processes.count()), (1, 1));
    assert_eq!(host.told(), "");
    working.end().await;
    host.end();
}
