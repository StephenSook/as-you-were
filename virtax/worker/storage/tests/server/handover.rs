//! After a crash one storage server brings the machines back, and another is
//! started by the server's own system. Each is a process of its own here.
use std::collections::BTreeMap;
use std::fs;
use std::io::{BufRead as _, Read as _};
use std::os::unix::net::UnixStream;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::Ordering;
use std::time::Instant;

use super::durability::{AtWork, Machine, NAME, READ, WRITE, attach, front, table};
use super::*;

const ROOT: &str = "HANDOVER_ROOT";
const RUN: &str = "HANDOVER_RUN";
/// Has one thread of the server panic between a batch and its answers.
const PANICS: &str = "HANDOVER_PANICS";

/// A storage server for the tests below, as its program runs it.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "started by the tests of this file"]
async fn a_storage_server_of_its_own() {
    let Some(root) = std::env::var_os(ROOT).map(PathBuf::from) else {
        return;
    };
    let run = PathBuf::from(std::env::var_os(RUN).unwrap());
    virtax_program::logs();
    if std::env::var_os(PANICS).is_some() {
        let panicked = run.join("panicked");
        std::panic::set_hook(Box::new(move |why| {
            eprintln!("{why}");
            fs::write(&panicked, "").unwrap();
        }));
        virtax_storage::engine::PANICS_BEFORE_IT_ANSWERS.store(true, Ordering::Release);
    }
    let config = Config::load(&root.join("storage.toml")).unwrap();
    let stop = virtax_program::stop_on_signals().unwrap();
    let sockets = Sockets {
        blocks: run.join("blocks.sock"),
        link: run.join("link.sock"),
    };
    let module = Arc::new(FakeModule::default());
    if let Err(why) = virtax_storage::serve(config, module, &sockets, stop).await {
        eprintln!("ENDED: {why}");
        std::process::exit(1);
    }
}

struct Program(Child);

impl Program {
    fn runs(&mut self) -> bool {
        self.0.try_wait().unwrap().is_none()
    }

    async fn end(&mut self) -> ExitStatus {
        let start = Instant::now();
        loop {
            if let Some(status) = self.0.try_wait().unwrap() {
                return status;
            }
            assert!(start.elapsed() < PATIENCE, "it does not end");
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    }

    async fn refused(mut self) -> String {
        assert_eq!(self.end().await.code(), Some(1));
        let mut said = String::new();
        self.0
            .stderr
            .take()
            .unwrap()
            .read_to_string(&mut said)
            .unwrap();
        said.lines()
            .find_map(|line| line.strip_prefix("ENDED: "))
            .expect(&said)
            .to_owned()
    }
}

impl Drop for Program {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

/// A server's drives and what a crash of its Linux leaves.
struct Place {
    root: tempfile::TempDir,
}

/// The folder of a test is on a drive, which is right as long as its Linux
/// does not crash.
const ON_A_DRIVE: &str = "VIRTAX_TEST_KEEP_ON_A_DRIVE";
const KEEPS: [&str; 2] = ["VIRTAX_KEEP_STORAGE", ON_A_DRIVE];
const TAKES_OVER: [&str; 3] = [
    "VIRTAX_KEEP_STORAGE",
    "VIRTAX_STORAGE_TAKES_OVER",
    ON_A_DRIVE,
];

impl Place {
    /// With the time a stop has for its push set to a minute.
    fn new() -> Self {
        let root = tempfile::tempdir().unwrap();
        let at = |name: &str| root.path().join(name);
        for name in ["local", "kept"] {
            fs::create_dir(at(name)).unwrap();
        }
        fs::write(
            at("local").join("store"),
            "id = \"a-store\"\nfresh = false\n[behind]\n",
        )
        .unwrap();
        let text = format!(
            "node = \"worker-test\"\nlocal = {:?}\nqueues = 2\npush_before_stop_seconds = 60\n[pools.scratch]\nfile = {:?}\nsize = {POOL}\n",
            at("local"),
            at("pool")
        );
        fs::write(at("storage.toml"), text).unwrap();
        Self { root }
    }

    /// The folder of the sockets, as a test's server has it.
    fn run() -> Server {
        Server {
            directory: tempfile::tempdir().unwrap(),
            stop: CancellationToken::new(),
            served: tokio::spawn(async { Ok(()) }),
            module: FakeModule::default(),
        }
    }

    fn starts(&self, run: &Server, set: &[&str], said: Stdio) -> Program {
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args(["--exact", "handover::a_storage_server_of_its_own"])
            .args(["--ignored", "--nocapture"])
            .env(ROOT, self.root.path())
            .env(RUN, run.directory.path())
            .env_remove("VIRTAX_KEEP_STORAGE")
            .stderr(said);
        for name in set {
            match *name {
                "VIRTAX_KEEP_STORAGE" => command.env(name, self.root.path().join("kept")),
                name => command.env(name, "1"),
            };
        }
        Program(command.spawn().unwrap())
    }

    /// A machine that wrote its first blocks, and the crash after that: what
    /// was started since serves the disk from what was kept.
    async fn after_a_crash(&self, run: &Server) -> (Program, Machine) {
        let machine = self.crashes(run).await;
        let second = self.starts(run, &KEEPS, Stdio::inherit());
        let machine = self.again(run, machine).await;
        (second, machine)
    }

    /// The machine as the crash leaves it, with the leave to serve its disk.
    async fn crashes(&self, run: &Server) -> Machine {
        let (first, worker, machine) = self.begins(run, &KEEPS).await;
        drop(first);
        drop(worker);
        Self::allows(run);
        machine
    }

    /// A machine that wrote its first blocks, its storage server and a worker.
    async fn begins(&self, run: &Server, set: &[&str]) -> (Program, AtWork, Machine) {
        let first = self.starts(run, set, Stdio::inherit());
        listens(&run.link()).await;
        let worker = AtWork::at(run, self.root.path()).await;
        attach(run).await.unwrap();
        let mut link = front(&virtax_storage::vhost_socket(&run.blocks(), &NAME.into()));
        table(&mut link, None);
        let memory = tempfile::tempfile().unwrap();
        memory.set_len(Machine::BYTES).unwrap();
        let machine = Machine::of(memory, link);
        for block in 0..100 {
            machine.one(WRITE, block, 1);
        }
        (first, worker, machine)
    }

    /// The word that a crash was before this, which leaves its disks to serve.
    fn allows(run: &Server) {
        let boot = fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap();
        fs::write(virtax_storage::raised_file(&run.link()), boot).unwrap();
    }

    /// The machine once its disk is attached again, by whichever server is
    /// there.
    async fn again(&self, run: &Server, machine: Machine) -> Machine {
        let start = Instant::now();
        while let Err((last, why)) = attach(run).await {
            assert!(!last && start.elapsed() < PATIENCE, "{why}");
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        let mut link = front(&virtax_storage::vhost_socket(&run.blocks(), &NAME.into()));
        let kept = virtax_storage::kept_disk(&self.root.path().join("kept"), NAME);
        table(&mut link, Some(&kept.join("inflight")));
        machine.on(link)
    }
}

async fn listens(socket: &Path) {
    let start = Instant::now();
    while UnixStream::connect(socket).is_err() {
        assert!(start.elapsed() < PATIENCE, "nothing listens at {socket:?}");
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
}

/// The machine writes all the time, so requests are open when the one server
/// ends: the next one carries them out, each once.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_storage_server_takes_over_from_the_one_of_the_comeback_with_writes_open() {
    let (place, run) = (Place::new(), Place::run());
    let (mut raised, mut machine) = place.after_a_crash(&run).await;
    let mut seed = 0x9e37_79b9_7f4a_7c15;
    let mut writes = async |machine: &Machine, count| {
        let (mut confirmed, start) = (0, Instant::now());
        while confirmed < count && !machine.is_cut_off() {
            assert!(start.elapsed() < PATIENCE, "{confirmed} of {count} writes");
            confirmed += machine.turn(&mut seed);
        }
        confirmed
    };
    assert_eq!(writes(&machine, 500).await / 500, 1);

    let began = Instant::now();
    let mut unit = place.starts(&run, &TAKES_OVER, Stdio::inherit());
    writes(&machine, u64::MAX).await;
    let open = machine.all_open();
    assert!(open > 0, "no request is open at the change");
    let cut_off = Instant::now();
    machine = place.again(&run, machine).await;
    let away = cut_off.elapsed();
    assert!(!raised.runs(), "two have the disk");
    assert!(raised.end().await.success(), "it ends as told to");
    assert!(writes(&machine, 2000).await >= 2000);
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
    println!(
        "AWAY_NS {} OPEN {open}: the disk was back {:?} after the start",
        away.as_nanos(),
        began.elapsed()
    );

    // The worker comes to the one that has the disks now.
    let raised_file = virtax_storage::raised_file(&run.link());
    assert!(raised_file.exists(), "no worker came to either");
    let _worker = AtWork::at(&run, place.root.path()).await;
    let start = Instant::now();
    while raised_file.exists() {
        assert!(start.elapsed() < PATIENCE);
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    assert!(writes(&machine, 500).await >= 500);
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
    assert!(unit.runs());
}

/// A thread panics when its batch, with the writes of others in it, is in the
/// log and counted by the mark, and none of them is answered. What the machine
/// was told of each write and what its disk holds after the next start are
/// asked apart: one told as failed can be there, one told as done is there.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn no_write_is_told_as_done_and_missing_after_a_panic_before_the_answers() {
    let (place, run) = (Place::new(), Place::run());
    let set = ["VIRTAX_KEEP_STORAGE", ON_A_DRIVE, PANICS];
    let (first, worker, machine) = place.begins(&run, &set).await;
    let panicked = run.directory.path().join("panicked");
    let (mut told, mut next, start) = (BTreeMap::new(), 100, Instant::now());
    // Again until a thread has the write of another in its batch.
    while !panicked.exists() {
        next = machine.write_in_every_slot(next);
        while machine.all_open() > usize::from(panicked.exists()) {
            assert!(start.elapsed() < PATIENCE, "{} open", machine.all_open());
            told.extend(machine.told());
        }
    }
    assert_eq!(machine.all_open(), 1, "the write of the thread itself");
    drop((first, worker));
    Place::allows(&run);

    let _second = place.starts(&run, &KEEPS, Stdio::inherit());
    let machine = place.again(&run, machine).await;
    let (start, mut open) = (Instant::now(), Vec::new());
    while open.is_empty() {
        assert!(start.elapsed() < PATIENCE, "what was open has no answer");
        open = machine.told();
    }
    let missing = |block: &u64| machine.one(READ, *block, 1).1;
    let of = |done: bool| {
        let told = told.iter().filter(move |(_, status)| (**status == 0) == done);
        told.map(|(block, _)| *block).collect::<Vec<_>>()
    };
    let (done, failed) = (of(true), of(false));
    let gone: Vec<_> = done.iter().filter(|block| missing(block)).collect();
    println!(
        "TOLD done={} failed={} open={} missing={}",
        done.len(),
        failed.len(),
        open.len(),
        gone.len()
    );
    assert!(gone.is_empty(), "told as done, and not there: {gone:?}");
    assert!(matches!(open[..], [(block, 0)] if !missing(&block)));
    assert!(!failed.is_empty(), "the batch had no write of another");
    assert!(!failed.iter().any(missing), "the batch was not written");
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
}

/// What is stored to a mapped file on a drive is lost with the page cache. The
/// server that is there goes on: the other ends before it stops that one.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_folder_on_a_drive_is_not_taken_for_one_that_outlives_a_crash() {
    let (place, run) = (Place::new(), Place::run());
    let (mut raised, machine) = place.after_a_crash(&run).await;
    let set = ["VIRTAX_KEEP_STORAGE", "VIRTAX_STORAGE_TAKES_OVER"];
    let why = place.starts(&run, &set, Stdio::piped()).refused().await;
    assert!(why.contains("dax=always"), "{why}");
    assert!(raised.runs());
    machine.one(WRITE, 7, 2);
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
}

/// Where the system says that nothing outlives a crash of this Linux, the disks
/// are served all the same. The word of another Linux says nothing, and that
/// folder is ordinary memory, never one on a drive.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn ordinary_memory_is_taken_where_this_linux_says_that_nothing_is_kept() {
    let (place, run) = (Place::new(), Place::run());
    let memory = tempfile::tempdir_in("/dev/shm").unwrap();
    let drive = tempfile::tempdir_in(env!("CARGO_TARGET_TMPDIR")).unwrap();
    let kept = place.root.path().join("kept");
    fs::remove_dir(&kept).unwrap();
    std::os::unix::fs::symlink(memory.path(), &kept).unwrap();
    let set = ["VIRTAX_KEEP_STORAGE", "VIRTAX_STORAGE_TAKES_OVER"];
    let said = virtax_storage::unprotected_file(&run.link());
    let boot = fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap();
    let why = place.starts(&run, &set, Stdio::piped()).refused().await;
    assert!(why.contains("dax=always"), "{why}");
    for (word, because) in [
        ("00000000-0000-4000-8000-000000000000\n", "dax=always"),
        (&boot[..20], "does not hold the id of a boot"),
    ] {
        fs::write(&said, word).unwrap();
        let why = place.starts(&run, &set, Stdio::piped()).refused().await;
        assert!(why.contains(because), "{word}: {why}");
    }
    fs::write(&said, &boot).unwrap();
    fs::remove_file(&kept).unwrap();
    std::os::unix::fs::symlink(drive.path(), &kept).unwrap();
    let why = place.starts(&run, &set, Stdio::piped()).refused().await;
    assert!(why.contains("dax=always"), "{why}");

    fs::remove_file(&kept).unwrap();
    std::os::unix::fs::symlink(memory.path(), &kept).unwrap();
    let _server = place.starts(&run, &set, Stdio::inherit());
    listens(&run.link()).await;
    let _worker = AtWork::at(&run, place.root.path()).await;
    attach(&run).await.unwrap();
    let mut link = front(&virtax_storage::vhost_socket(&run.blocks(), &NAME.into()));
    table(&mut link, None);
    let memory = tempfile::tempfile().unwrap();
    memory.set_len(Machine::BYTES).unwrap();
    let machine = Machine::of(memory, link);
    for block in 0..100 {
        machine.one(WRITE, block, 1);
    }
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
}

/// What its machine still waits for cannot be known any more.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_disk_without_its_request_table_is_refused_after_a_crash() {
    let (place, run) = (Place::new(), Place::run());
    let (raised, machine) = place.after_a_crash(&run).await;
    drop((raised, machine));
    let kept = virtax_storage::kept_disk(&place.root.path().join("kept"), NAME);
    fs::remove_file(kept.join("inflight")).unwrap();
    let _again = place.starts(&run, &KEEPS, Stdio::inherit());
    let start = Instant::now();
    let why = loop {
        match attach(&run).await {
            Ok(()) => panic!("served"),
            Err((true, why)) => break why,
            Err((false, why)) => assert!(start.elapsed() < PATIENCE, "{why}"),
        }
        tokio::time::sleep(Duration::from_millis(5)).await;
    };
    assert!(why.contains("open requests"), "{why}");
}

/// Whoever starts another one, with a folder that is kept or without, by hand
/// or by a unit that lacks our settings, and with other sockets.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn no_storage_server_starts_beside_one_that_keeps_disks_through_a_crash() {
    let (place, run) = (Place::new(), Place::run());
    let (mut raised, machine) = place.after_a_crash(&run).await;
    let elsewhere = Place::run();
    for set in [&KEEPS[..], &[]] {
        let why = place
            .starts(&elsewhere, set, Stdio::piped())
            .refused()
            .await;
        assert!(
            why.contains("another storage server has the local store"),
            "{why}"
        );
        machine.one(WRITE, 7, 2);
    }
    assert!(raised.runs());
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
}

/// An ordinary one, as virtax runs it, had the store first.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn one_that_keeps_disks_does_not_start_beside_an_ordinary_one() {
    let (place, run, elsewhere) = (Place::new(), Place::run(), Place::run());
    let mut ordinary = place.starts(&run, &[], Stdio::inherit());
    listens(&run.link()).await;
    let second = place.starts(&elsewhere, &KEEPS, Stdio::piped());
    let why = second.refused().await;
    assert!(
        why.contains("another storage server has the local store"),
        "{why}"
    );
    assert!(ordinary.runs());
}

/// One of a build that locks nothing, or another program.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn one_that_keeps_disks_leaves_a_socket_alone_at_which_another_listens() {
    let (place, run) = (Place::new(), Place::run());
    let listens = std::os::unix::net::UnixListener::bind(run.blocks()).unwrap();
    for set in [&KEEPS[..], &TAKES_OVER] {
        let why = place.starts(&run, set, Stdio::piped()).refused().await;
        assert!(why.contains("cannot listen on"), "{why}");
        UnixStream::connect(run.blocks()).unwrap();
    }
    drop(listens);
}

/// The machines ask for their disks a while after the storage server listens,
/// and each would wait for its disk's log to be read back.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_disk_kept_through_a_crash_is_opened_before_a_machine_asks_for_it() {
    let (place, run) = (Place::new(), Place::run());
    let machine = place.crashes(&run).await;
    let _raised = place.starts(&run, &KEEPS, Stdio::inherit());
    listens(&run.blocks()).await;
    let mut storage = run.storage();
    let start = Instant::now();
    loop {
        let serving = storage.serving(virtax_storage::ServingRequest {});
        let warm = serving.await.expect("answered").into_inner().warm;
        if warm == [NAME] {
            break;
        }
        assert!(start.elapsed() < PATIENCE, "it is not opened: {warm:?}");
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    let machine = place.again(&run, machine).await;
    machine.one(WRITE, 7, 2);
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
}

/// The worker lets go of a disk that another worker has. Without that word the
/// order is for a disk held for a move, and one that takes writes stays, also
/// at a storage server of a build before, which does not know the word.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_disk_that_takes_writes_is_given_up_only_as_another_workers() {
    let (place, run) = (Place::new(), Place::run());
    let (_raised, machine) = place.after_a_crash(&run).await;
    let worker = AtWork::at(&run, place.root.path()).await;
    let start = Instant::now();
    while virtax_storage::raised_file(&run.link()).exists() {
        assert!(start.elapsed() < PATIENCE);
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    let give_up = |elsewhere| {
        worker.order(ordered::Order::GiveUp(virtax_storage::OrderGiveUp {
            volume: NAME.into(),
            elsewhere,
        }));
    };
    give_up(false);
    let refused = |told: &told::Told| matches!(told, told::Told::Failed(why) if why.takes_writes);
    let dropped = |told: &told::Told| matches!(told, told::Told::Dropped(_));
    worker.until(|told| told.heard.iter().any(refused)).await;
    // The order ends its session, and it is served in the next one.
    assert!(machine.is_cut_off());
    let machine = place.again(&run, machine).await;
    machine.one(WRITE, 7, 2);
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");

    worker.cluster.lock().unwrap().open = "w2".to_owned();
    give_up(true);
    worker.until(|told| told.heard.iter().any(dropped)).await;
    assert!(machine.is_cut_off());
    attach(&run).await.unwrap_err();
    let kept = virtax_storage::kept_disk(&place.root.path().join("kept"), NAME);
    assert!(!kept.exists(), "a crash finds nothing of it");
}

/// The one of the unit says what it lacks before it tells the one of the
/// comeback to stop: the machines would be without their disks after that.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_storage_server_that_could_not_serve_does_not_stop_the_one_that_does() {
    let (place, run) = (Place::new(), Place::run());
    let (mut raised, machine) = place.after_a_crash(&run).await;
    let (pool, gone) = (
        place.root.path().join("pool"),
        place.root.path().join("gone"),
    );
    let folder = place.root.path().join("kept");
    let kept = virtax_storage::kept_disk(&folder, NAME);

    fs::rename(&pool, &gone).unwrap();
    let why = place.starts(&run, &TAKES_OVER, Stdio::piped()).refused();
    assert!(why.await.contains("is not there"));
    fs::rename(&gone, &pool).unwrap();
    let mark = fs::read_dir(folder.join("marks")).unwrap().next();
    let mark = mark.expect("of its live layer").unwrap().path();
    let mut another_build = fs::read(kept.join("answer")).unwrap();
    another_build[7] = b'9';
    let other_boot = b"00000000-0000-4000-8000-000000000000\n";
    for (file, damaged, says) in [
        (kept.join("answer"), Some(another_build), "another build"),
        (
            kept.join("answer"),
            Some(b"ayw-ans1 torn".into()),
            "is damaged",
        ),
        (
            folder.join("life"),
            Some(b"torn".into()),
            "the id of a boot",
        ),
        (
            folder.join("life"),
            Some(other_boot.into()),
            "not of this boot",
        ),
        (folder.join("life"), None, "not of this boot"),
        (mark, Some(b"torn".into()), "is no mark"),
    ] {
        // Put in place whole, as the one that serves has the mark mapped.
        let aside = place.root.path().join("aside");
        fs::rename(&file, &aside).unwrap();
        if let Some(damaged) = damaged {
            fs::write(&file, damaged).unwrap();
        }
        let why = place.starts(&run, &TAKES_OVER, Stdio::piped()).refused();
        let why = why.await;
        assert!(why.contains(says), "{}: {why}", file.display());
        assert!(raised.runs(), "{}: told to stop", file.display());
        fs::rename(&aside, &file).unwrap();
    }

    assert!(raised.runs());
    machine.one(WRITE, 7, 2);
    assert_eq!(machine.settle(), (0, 0, 0), "unanswered, twice, lost");
}

/// The worker is back after the crash and nothing says any more that there was
/// one. The storage server alone starts again, and the pool's drive is not
/// mounted: an empty pool would be made in its place.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_storage_server_started_again_with_kept_disks_makes_no_new_pool() {
    let (place, run) = (Place::new(), Place::run());
    let (raised, machine) = place.after_a_crash(&run).await;
    let worker = AtWork::at(&run, place.root.path()).await;
    let start = Instant::now();
    while virtax_storage::raised_file(&run.link()).exists() {
        assert!(start.elapsed() < PATIENCE);
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
    drop((raised, machine, worker));
    let pool = place.root.path().join("pool");
    fs::rename(&pool, place.root.path().join("gone")).unwrap();
    let why = place.starts(&run, &KEEPS, Stdio::piped()).refused().await;
    assert!(why.contains("is not there"), "{why}");
    assert!(!pool.exists());
}

/// At the socket of the unit listens one that serves another store.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn only_the_storage_server_that_has_the_store_is_told_to_stop() {
    let (place, run) = (Place::new(), Place::run());
    let (mut raised, _machine) = place.after_a_crash(&run).await;
    let (other, elsewhere) = (Place::new(), Place::run());
    let mut another = other.starts(&elsewhere, &[], Stdio::inherit());
    listens(&elsewhere.link()).await;
    let mut unit = place.starts(&elsewhere, &TAKES_OVER, Stdio::piped());
    let said = std::io::BufReader::new(unit.0.stderr.take().unwrap());
    let told = tokio::task::spawn_blocking(move || {
        let mut lines = said.lines().map(Result::unwrap);
        lines.find(|line| line.contains("does not have the local store"))
    });
    let told = tokio::time::timeout(PATIENCE, told).await;
    assert!(told.expect("it looks").unwrap().is_some(), "it has ended");
    assert!(another.runs() && raised.runs() && unit.runs());
}
