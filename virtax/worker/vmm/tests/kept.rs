//! A machine goes on in a new vmm although the one before ended without a
//! save, at any instruction of it.
#![cfg(target_arch = "x86_64")]
#![allow(clippy::unwrap_used)]

#[path = "kept/crash.rs"]
mod crash;
#[path = "kept/halt.rs"]
mod halt;
#[path = "kept/little.rs"]
mod little;
#[path = "kept/vmm.rs"]
mod vmm;

use std::collections::BTreeMap;
use std::os::fd::AsRawFd;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use virtax_machine::proto as machine;
use virtax_vmm::keep::access::{BEGUN, answer_again};
use virtax_vmm::keep::record::Record;
use virtax_vmm::keep::{After, NOT_WRITTEN, Refused, STAYS_FREE, assets, load, protection};
use virtax_vmm::proto::kept;
use virtax_vmm::*;

use crash::Left;
use halt::{Halted, Place, Wanted};
use little::{Program, REGISTER, Said};
use vmm::Vmm;

/// The machine's disk is a file: no storage server is asked.
const NO_BLOCKS: &str = "/nowhere/blocks.sock";
const MEMORY: u64 = 64 << 20;
const PATIENCE: Duration = Duration::from_secs(20);

/// How many rounds are asked for: none would show nothing.
fn number(name: &str, otherwise: u64) -> u64 {
    let asked = std::env::var(name).map_or(otherwise, |value| value.parse().expect("a number"));
    assert!(asked > 0, "{name} is 0");
    asked
}

/// One machine through as many vmms as end under it.
struct Little {
    directory: tempfile::TempDir,
    kept: PathBuf,
    said: Said,
    vmm: Option<Vmm>,
    /// How its first vmm took it.
    taken: TakeRequest,
    msrs: Vec<u32>,
    environment: Vec<(&'static str, String)>,
    /// From the order to take the machine to the answer that it runs.
    started_in: Duration,
    /// How often each kind of access was cut, and what was done about it.
    seen: BTreeMap<String, u32>,
}

/// Whether the vmm keeps its machine.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Keeps {
    Not,
    /// It is told to keep this one.
    Told,
    /// It keeps every machine.
    Each,
}

/// What a round leaves out of what is kept, to show that it is needed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Without {
    Nothing,
    /// The devices' records name no access and its answer.
    Answers,
    /// The new vmm is not told how the processors left KVM.
    Exits,
    /// It is told, but not that the vmm before had begun their accesses.
    Marks,
}

fn words<'a>(environment: &'a [(&'static str, String)]) -> Vec<(&'static str, &'a str)> {
    environment
        .iter()
        .map(|(name, value)| (*name, value.as_str()))
        .collect()
}

/// How a machine is started.
struct Start {
    program: Program,
    /// The build of its vmm, and what is in that one's environment.
    of: String,
    environment: Vec<(&'static str, String)>,
    keeps: Keeps,
    /// Its processors, of which the program uses the first.
    cpus: u32,
    /// How much memory it may grow to.
    most: u64,
    directory: tempfile::TempDir,
    /// Where its kernel and its assets lie, for a machine that has some.
    files: Option<PathBuf>,
    id: String,
    /// The directory of all machines, when it is not one of its own.
    each: Option<PathBuf>,
}

impl Start {
    fn of(program: Program) -> Self {
        Self {
            program,
            of: vmm::program(),
            environment: Vec::new(),
            keeps: Keeps::Told,
            cpus: 1,
            most: MEMORY,
            directory: tempfile::tempdir().unwrap(),
            files: None,
            id: "little".into(),
            each: None,
        }
    }

    async fn run(self) -> Little {
        let Self {
            program,
            of,
            mut environment,
            keeps,
            cpus,
            most,
            directory,
            files,
            id,
            each,
        } = self;
        let each = each.unwrap_or_else(|| directory.path().join("each"));
        let kept = each.join(&id);
        let disk = directory.path().join("disk");
        std::fs::write(&disk, vec![0; 1 << 20]).unwrap();
        let assets = files.as_ref().map(|files| {
            let (from, made) = (files.join("from"), files.join("made"));
            std::fs::create_dir(&from).unwrap();
            std::fs::create_dir(&made).unwrap();
            std::fs::write(from.join("asset"), vec![7; 4 << 20]).unwrap();
            std::os::unix::fs::symlink(made, directory.path().join("assets")).unwrap();
            Assets {
                from: vec![from.display().to_string()],
            }
        });
        let kernel = program.kernel(files.as_deref().unwrap_or(directory.path()));
        if keeps == Keeps::Each {
            environment.push(("VIRTAX_KEEP_MACHINES", each.display().to_string()));
        }
        let words = words(&environment);
        let mut vmm = Vmm::of(&of, directory.path(), Path::new(NO_BLOCKS), &words).await;
        if keeps == Keeps::Told {
            let told = vmm.keep(&kept, None).await;
            told.expect("the vmm keeps the machine");
        }
        let began = Instant::now();
        let taken = TakeRequest {
            machine: Some(machine::Machine {
                id,
                cpus,
                memory: MEMORY,
                most: Some(machine::Most { cpus, memory: most }),
                blocks: vec![machine::Block {
                    name: "root".into(),
                    volume: "root".into(),
                }],
                boot: Some(machine::Boot {
                    by: machine::boot::By::Kernel.into(),
                    block: "root".into(),
                }),
                nets: Vec::new(),
            }),
            fittings: Some(Fittings {
                boot: Some(fittings::Boot::Kernel(KernelBoot {
                    kernel: kernel.display().to_string(),
                    command_line: String::new(),
                    initramfs: None,
                })),
                files: vec![File {
                    block: "root".into(),
                    file: disk.display().to_string(),
                }],
                assets,
                ..Default::default()
            }),
        };
        vmm.orders
            .take(taken.clone())
            .await
            .expect("the vmm takes the machine");
        vmm.orders
            .start(StartRequest::default())
            .await
            .expect("the machine starts");
        let started_in = began.elapsed();
        let msrs = vmm.msrs().await;
        assert!(!msrs.is_empty());
        Little {
            said: match kept.join("memory") {
                memory if memory.exists() => Said::of(&memory),
                _ => Said::in_process(vmm.id(), MEMORY),
            },
            directory,
            kept,
            vmm: Some(vmm),
            taken,
            msrs,
            environment,
            started_in,
            seen: BTreeMap::new(),
        }
    }
}

impl Little {
    async fn start(program: Program) -> Self {
        Start::of(program).run().await
    }

    fn vmm(&self) -> &Vmm {
        self.vmm.as_ref().expect("a vmm runs")
    }

    async fn counted(&self, to: u64) {
        let since = Instant::now();
        while self.said.count() < to {
            assert!(
                since.elapsed() < PATIENCE,
                "the machine stands at {} and not {to}",
                self.said.count()
            );
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }

    /// Ends the vmm where it is, and says what a new one will do about the
    /// processor's last access.
    fn crash(&mut self) -> (Left, access::Done) {
        let left = self
            .vmm
            .take()
            .expect("a vmm runs")
            .freeze()
            .end(&self.msrs);
        let done = access::of(&self.kept, &left.exits[0]);
        *self.seen.entry(done.to_string()).or_default() += 1;
        (left, done)
    }

    /// Has a new vmm go on with the machine.
    async fn come_back(&mut self, left: Left, without: Without) {
        self.come_back_with(left, without, |_| {}).await;
    }

    /// The same, with `change` made to its devices' state in between.
    async fn come_back_with(
        &mut self,
        left: Left,
        without: Without,
        change: impl FnOnce(&mut proto::saved::State),
    ) {
        if without == Without::Answers {
            access::forget(&self.kept);
        }
        let mut read = load(&self.kept, After::Vmm).expect("the machine can go on");
        change(&mut read.state);
        let mut exits = left.exits;
        match without {
            Without::Nothing | Without::Answers => {}
            Without::Exits => {
                for exit in &mut exits {
                    *exit = kept::Exit {
                        processor: exit.processor,
                        instruction: exit.instruction,
                        ..Default::default()
                    };
                }
            }
            Without::Marks => {
                for exit in &mut exits {
                    exit.reason &= !BEGUN;
                }
            }
        }
        read.state.processors = left.processors;
        read.state.chips = Some(left.chips);
        let words = words(&self.environment);
        let (of, at) = (vmm::program(), self.directory.path());
        let mut vmm = Vmm::of(&of, at, Path::new(NO_BLOCKS), &words).await;
        let run = read.run;
        let back = kept::ComeBack { exits, run };
        let keeps = vmm.keep(&self.kept, Some(back)).await;
        keeps.expect("the vmm goes on with the machine");
        vmm.orders
            .prepare(read.prepare)
            .await
            .expect("the machine is prepared");
        vmm.orders
            .restore(RestoreRequest {
                state: saved::encode(&read.state),
                paused: Some(read.paused),
            })
            .await
            .expect("the machine goes on");
        self.vmm = Some(vmm);
    }

    fn report(&self, name: &str) {
        for (what, times) in &self.seen {
            println!("kept: {name}: {times} times {what}");
        }
    }
}

mod access {
    use std::path::Path;

    use prost::Message;
    use virtax_vmm::keep::access::{Again, Numbers};

    use super::*;

    /// What a crash cut, and what is done about it.
    pub struct Done {
        pub cut: &'static str,
        pub again: Again,
    }

    impl std::fmt::Display for Done {
        fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            write!(f, "cut {}: {:?}", self.cut, Kind(&self.again))
        }
    }

    struct Kind<'a>(&'a Again);

    impl std::fmt::Debug for Kind<'_> {
        fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str(match self.0 {
                Again::Done => "nothing to do",
                Again::Recorded(_) => "the recorded answer",
                Again::Ask => "asked again",
                Again::Make(_) => "made by the vmm",
                Again::Refuse(why) => why,
            })
        }
    }

    fn recorded(directory: &Path) -> Vec<kept::Access> {
        let body = |file| {
            virtax_vmm::keep::record::newest(&directory.join(file))
                .unwrap()
                .unwrap()
                .1
        };
        let serial = kept::SerialPort::decode(&body("serial")[..]).unwrap();
        let devices = kept::Devices::decode(&body("devices")[..]).unwrap();
        serial
            .answered
            .into_iter()
            .chain(devices.answered)
            .collect()
    }

    pub fn of(directory: &Path, exit: &kept::Exit) -> Done {
        let numbers = Numbers::open(&directory.join("access")).unwrap();
        let now = numbers.read(exit.processor as usize).unwrap();
        let recorded = recorded(directory);
        let last = recorded
            .iter()
            .filter(|access| access.processor == exit.processor)
            .max_by_key(|access| access.number);
        let again = answer_again(now, last, exit);
        let in_kvm = !matches!(exit.reason & !BEGUN, 2 | 6);
        let cut = match (in_kvm, exit.reason & BEGUN == BEGUN, now[0] == now[1]) {
            (true, ..) => "in the machine",
            (_, false, _) => "before the access was begun",
            (_, true, false) if last.is_some_and(|access| access.number == now[0]) => {
                "after its record"
            }
            (_, true, false) => "before its record",
            (_, true, true) => "after the access",
        };
        Done { cut, again }
    }

    /// Takes the accesses out of the records, and leaves the states.
    pub fn forget(directory: &Path) {
        let (mut record, body) = Record::open(&directory.join("serial")).unwrap();
        let mut serial = kept::SerialPort::decode(&body.unwrap()[..]).unwrap();
        serial.answered.clear();
        record.put(&serial.encode_to_vec());
        let (mut record, body) = Record::open(&directory.join("devices")).unwrap();
        let mut devices = kept::Devices::decode(&body.unwrap()[..]).unwrap();
        devices.answered.clear();
        record.put(&devices.encode_to_vec());
    }
}

/// What is typed: each byte says its place.
const TURN: u64 = 251;

fn typed(from: u64, count: u64) -> Vec<u8> {
    (from..from + count).map(|at| (at % TURN) as u8).collect()
}

/// Types on from `next` until the machine was given `to` bytes.
async fn type_on(little: &Little, next: &mut u64, by: u64, to: u64) {
    let since = Instant::now();
    while little.said.count() < to {
        assert!(
            since.elapsed() < PATIENCE,
            "the machine stands at {} and not {to}, {next} are typed",
            little.said.count()
        );
        if *next < little.said.count() + 32 {
            little.vmm().type_in(typed(*next, by)).await;
            *next += by;
        } else {
            tokio::time::sleep(Duration::from_micros(200)).await;
        }
    }
}

/// Types more, and returns while the machine reads it.
async fn type_and_look(little: &Little, next: &mut u64) {
    let (before, since) = (little.said.count(), Instant::now());
    little.vmm().type_in(typed(*next, 32)).await;
    *next += 32;
    while little.said.count() < before.max(1) + 1 && since.elapsed() < PATIENCE {}
    let since = Instant::now();
    let more = Duration::from_nanos(rand() % 300_000);
    while since.elapsed() < more {}
}

fn serial_port(directory: &Path) -> kept::SerialPort {
    use prost::Message;
    let body = virtax_vmm::keep::record::newest(&directory.join("serial"));
    kept::SerialPort::decode(&body.unwrap().unwrap().1[..]).unwrap()
}

/// How many bytes the serial port had taken when its vmm ended: the machine
/// was given `given` of them.
fn taken(directory: &Path, given: u64) -> u64 {
    let serial = serial_port(directory);
    let waiting = serial.serial.unwrap().in_buffer;
    let last = waiting.last().copied().or_else(|| {
        let mut reads = serial
            .answered
            .iter()
            .filter(|access| access.port && !access.write && access.place == 0x3f8);
        reads
            .next_back()
            .and_then(|access| access.value.last().copied())
    });
    let Some(last) = last else { return given };
    (given..given + 128)
        .find(|taken| *taken > 0 && (taken - 1) % TURN == u64::from(last))
        .expect("what waits is what was typed")
}

/// How the bytes the machine was given differ from what was typed: `missing`
/// and `twice`, counted at each place where the next byte is not the next.
fn compared(given: &[u8]) -> (u64, u64) {
    let (mut missing, mut twice) = (0, 0);
    let mut next = 0u64;
    for byte in given {
        let ahead = (u64::from(*byte) + TURN - next % TURN) % TURN;
        if ahead == 0 {
            next += 1;
        } else if ahead < TURN / 2 {
            missing += ahead;
            next += ahead + 1;
        } else {
            twice += 1;
        }
    }
    (missing, twice)
}

/// How many ends are to come between a byte's taking and its reader before a
/// try says anything.
const OWED: u64 = 3;

async fn serial_input(program: Program, by: u64, asked: Without) -> (u64, Little) {
    let rounds = number("VIRTAX_TRY_ROUNDS", 20);
    let mut little = Little::start(program).await;
    let mut next = 0;
    let mut owed = 0;
    let mut round = 0;
    while round < rounds || owed < OWED {
        assert!(
            round < rounds + 1000,
            "no end came between a byte and its reader"
        );
        round += 1;
        let more = 40 + rand() % 200;
        type_on(&little, &mut next, by, little.said.count() + more).await;
        type_and_look(&little, &mut next).await;
        let (left, done) = little.crash();
        // A byte is lost alone when another one waits behind it: with none
        // there, the port says 0 when it is asked again.
        let waits = !serial_port(&little.kept)
            .serial
            .unwrap()
            .in_buffer
            .is_empty();
        let recorded = matches!(done.again, virtax_vmm::keep::access::Again::Recorded(_));
        let without = match recorded && !waits {
            true => Without::Nothing,
            false => asked,
        };
        if recorded && (waits || without == asked) {
            owed += 1;
        }
        let given = little.said.count();
        next = taken(&little.kept, given);
        println!("kept: round {round} at {given}: {done}");
        little.come_back(left, without).await;
    }
    let end = little.said.count() + 100;
    type_on(&little, &mut next, by, end).await;
    let given = little.said.given(little.said.count());
    let (missing, twice) = compared(&given);
    println!(
        "kept: {round} ends, {owed} with an answer owed: {missing} bytes missing, {twice} twice"
    );
    if asked == Without::Answers {
        assert_eq!((missing, twice), (owed, 0), "each loses its byte alone");
    }
    (missing + twice, little)
}

fn rand() -> u64 {
    use std::hash::{BuildHasher, Hasher};
    std::hash::RandomState::new().build_hasher().finish()
}

/// A worker that knows nothing of it has its machines kept all the same.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn every_machine_of_a_vmm_that_is_started_so_is_kept_by_its_id() {
    let each = Start {
        keeps: Keeps::Each,
        ..Start::of(Program::Writes)
    };
    let mut little = each.run().await;
    little.counted(100).await;
    let (left, _) = little.crash();
    let before = little.said.count();
    little.come_back(left, Without::Nothing).await;
    little.counted(before + 100).await;
    assert_eq!(little.said.wrong(), 0);
}

/// A machine that is over leaves no directory behind, whether it was stopped
/// before its vmm ended or ended with it: what reads the directory of all
/// machines after a crash looks at each that is there.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn twenty_machines_made_and_removed_leave_no_directory() {
    let machines = tempfile::tempdir().unwrap();
    let left = || {
        let entries = std::fs::read_dir(machines.path()).unwrap();
        let names = entries.map(|entry| entry.unwrap().file_name().into_string().unwrap());
        // What all machines share is not one of them.
        names
            .filter(|name| !name.starts_with('.'))
            .collect::<Vec<_>>()
    };
    let mut never = 0;
    for turn in 0..20 {
        let id = format!("little-{turn}");
        let start = Start {
            keeps: Keeps::Each,
            id: id.clone(),
            each: Some(machines.path().to_owned()),
            ..Start::of(Program::Writes)
        };
        let mut little = start.run().await;
        little.counted(100).await;
        assert!(load(&little.kept, After::Vmm).is_ok());
        never += usize::from(!left().contains(&id));
        if turn % 2 == 0 {
            let mut orders = little.vmm().orders.clone();
            orders.stop(StopRequest::default()).await.unwrap();
        }
        assert!(little.vmm.take().unwrap().running.stop().await.success());
    }
    assert_eq!((never, left()), (0, Vec::new()));
}

/// Wherever a crash comes while what is kept of a machine that is over is
/// taken away, there is the whole machine or none: never a part of one. Its
/// next vmm keeps it there again, and leaves nothing.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm and a C compiler"]
async fn a_crash_while_a_machine_is_taken_away_leaves_all_of_it_or_none() {
    let (mut whole, mut empty) = (0, 0);
    for turn in 1.. {
        let mut start = Start::of(Program::Writes);
        let files = tempfile::tempdir().unwrap();
        start.files = Some(files.path().to_owned());
        let stand_in = StandIn::new(start.directory.path());
        let ends = start.directory.path().join("ends");
        start.environment.clone_from(&stand_in.environment);
        let planted = ("VIRTAX_TRY_CRASH", ends.display().to_string());
        start.environment.push(planted);
        let mut little = start.run().await;
        little.counted(100).await;
        std::fs::write(&ends, turn.to_string()).unwrap();
        let mut orders = little.vmm().orders.clone();
        let stopped = orders.stop(StopRequest::default()).await;
        std::fs::remove_file(&ends).unwrap();
        if stopped.is_ok() {
            assert!(!little.kept.exists());
            break;
        }
        drop(little.vmm.take());
        match load(&little.kept, After::Vmm) {
            Ok(_) => whole += 1,
            Err(Refused::Nothing(_)) => {
                let mut left = std::fs::read_dir(&little.kept).unwrap();
                empty += usize::from(left.next().is_none());
            }
            Err(why) => panic!("a crash before the removal {turn} left a part: {why}"),
        }

        let (of, at) = (vmm::program(), little.directory.path());
        let words = words(&little.environment);
        let mut next = Vmm::of(&of, at, Path::new(NO_BLOCKS), &words).await;
        next.keep(&little.kept, None).await.unwrap();
        next.orders.take(little.taken.clone()).await.unwrap();
        next.orders.start(StartRequest::default()).await.unwrap();
        assert!(load(&little.kept, After::Vmm).is_ok());
        assert!(next.running.stop().await.success());
        assert!(!little.kept.exists());
    }
    // The order went first, and the directory last.
    assert!(whole == 1 && empty > 0, "{whole}, {empty}");
}

/// What stands in for the host module's device in the vmm of a test.
struct StandIn {
    device: PathBuf,
    environment: Vec<(&'static str, String)>,
}

impl StandIn {
    fn new(directory: &Path) -> Self {
        let (device, library) = (directory.join("device"), directory.join("stand_in.so"));
        let source = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/kept/stand_in.c");
        let built = std::process::Command::new("cc")
            .args(["-shared", "-fPIC", "-O1", "-w", "-o"])
            .args([library.as_os_str(), source.as_ref()])
            .status();
        assert!(built.expect("a C compiler runs").success());
        let environment = vec![
            ("LD_PRELOAD", library.display().to_string()),
            ("VIRTAX_TRY_DEVICE", device.display().to_string()),
        ];
        Self {
            device,
            environment,
        }
    }

    /// From now on it takes `most` processors.
    fn takes(&self, most: u32) {
        let new = self.device.with_extension("new");
        std::fs::write(&new, most.to_string()).unwrap();
        std::fs::rename(new, &self.device).unwrap();
    }

    /// What it answered since the last time it was asked here.
    fn answers(&self) -> Vec<u32> {
        let at = self.device.with_extension("answers");
        let said = std::fs::read_to_string(&at).unwrap_or_default();
        let _ = std::fs::remove_file(at);
        said.lines()
            .map(|line| line.split_once(' ').unwrap().1.parse().unwrap())
            .collect()
    }
}

impl Little {
    /// What the vmm says of a crash of the host's kernel now, once `is` holds
    /// of it: why its processors are not written down, and how many are.
    async fn protected(&mut self, is: impl Fn(&[String], u32) -> bool) -> (Vec<String>, u32) {
        let since = Instant::now();
        loop {
            let keeping = &mut self.vmm.as_mut().expect("a vmm runs").keeping;
            let asked = keeping.protection(kept::ProtectionRequest {}).await;
            let said = asked.expect("the vmm answers").into_inner();
            assert_eq!(said.processors, 2);
            assert!(said.started > 0 && said.since == 0);
            let mut why = said.lacks;
            why.retain(|why| why.starts_with(NOT_WRITTEN));
            if is(&why, said.written) {
                let mut read = protection(&self.kept).expect("the machine is kept");
                read.lacks.retain(|why| why.starts_with(NOT_WRITTEN));
                assert_eq!((&read.lacks, read.written), (&why, said.written));
                return (why, said.written);
            }
            assert!(since.elapsed() < PATIENCE, "{why:?}, {}", said.written);
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    }
}

/// While the machine runs, its vmm says whether a crash of the host's kernel
/// would find its processors, and why not: without the host module's device,
/// with one that takes one of its two processors, with one that takes both,
/// and after it came back where there is none.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm and a C compiler"]
async fn a_running_machine_says_that_a_crash_would_lose_it() {
    let mut start = Start::of(Program::Writes);
    let stand_in = StandIn::new(start.directory.path());
    start.environment.clone_from(&stand_in.environment);
    start.cpus = 2;
    let mut little = start.run().await;
    let no_device = |why: &[String], written| {
        why == [format!(
            "{NOT_WRITTEN}: the host module has no device for it"
        )] && written == 0
    };
    little.protected(no_device).await;
    little.counted(100).await;

    stand_in.takes(1);
    let said = little.protected(|why, _| !no_device(why, 0)).await;
    let one = "it takes 1 of 2 processors, and not processor 1: it has no room for another one";
    assert_eq!(said, (vec![format!("{NOT_WRITTEN}: {one}")], 0));

    // The second one waits in the machine for its start, and both are held
    // back for the call when they are in it.
    stand_in.answers();
    stand_in.takes(2);
    let said = little.protected(|why, _| why.is_empty()).await;
    assert_eq!(said, (Vec::new(), 2));
    let answers = stand_in.answers();
    let refused = answers.iter().filter(|why| **why == 14).count();
    let taken = answers.iter().filter(|why| **why == 0).count();
    assert!(refused > 0 && taken == 2, "{answers:?}");
    assert_ne!(load(&little.kept, After::Vmm).unwrap().crash, 0);
    little.counted(little.said.count() + 100).await;

    // In the next Linux the device is there before the machine runs.
    let (left, _) = little.crash();
    little.come_back(left, Without::Nothing).await;
    little
        .protected(|why, written| why.is_empty() && written == 2)
        .await;
    assert_eq!(stand_in.answers(), [0, 0]);
    little.counted(little.said.count() + 100).await;

    // And here it is not.
    let (left, _) = little.crash();
    std::fs::remove_file(&stand_in.device).unwrap();
    little.come_back(left, Without::Nothing).await;
    little.protected(no_device).await;
    little.counted(little.said.count() + 100).await;
    assert_eq!(little.said.wrong(), 0);
}

/// A panic of the host's kernel takes the files a machine was started from
/// when they lie in the host's memory: it comes back without them and with
/// what it gained, starts itself again after that, and is started again. The
/// last vmm leaves none of them behind.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn a_machine_needs_none_of_the_files_it_was_started_from() {
    let files = tempfile::tempdir_in("/dev/shm").unwrap();
    let start = Start {
        files: Some(files.path().to_owned()),
        ..Start::of(Program::Restarts)
    };
    let mut little = start.run().await;
    little.counted(100).await;
    let started = load(&little.kept, After::Vmm).unwrap().assets;
    let gained = files.path().join("gained");
    std::fs::write(&gained, b"gained").unwrap();
    let gain = GainRequest {
        file: gained.display().to_string(),
        at: "gained".into(),
    };
    little.vmm().orders.clone().gain(gain).await.unwrap();
    let kept = load(&little.kept, After::Vmm).unwrap();
    assert_eq!(kept.assets.len(), 2, "{:?}", kept.assets);
    assert_eq!(kept.assets[0], started[0]);
    assert_ne!(kept.assets[1], started[1]);
    let (left, _) = little.crash();
    drop(files);
    little.come_back(left, Without::Nothing).await;
    little.counted(little.said.count() + 100).await;

    little.vmm().type_in(vec![1]).await;
    let since = Instant::now();
    while little.vmm.as_mut().unwrap().busy().await.boots < 2 {
        assert!(since.elapsed() < PATIENCE, "it does not start again");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    // Its memory is a new one.
    little.said = Said::of(&little.kept.join("memory"));
    little.counted(little.said.count() + 100).await;
    assert_eq!(load(&little.kept, After::Vmm).unwrap().assets, kept.assets);

    let mut orders = little.vmm().orders.clone();
    orders.stop(StopRequest::default()).await.unwrap();
    assert!(matches!(
        load(&little.kept, After::Vmm),
        Err(Refused::Nothing(_))
    ));
    orders.start(StartRequest::default()).await.unwrap();
    little.said = Said::of(&little.kept.join("memory"));
    little.counted(little.said.count() + 100).await;
    assert_eq!(load(&little.kept, After::Vmm).unwrap().assets, kept.assets);
    let last = little.vmm.take().unwrap();
    assert!(last.running.stop().await.success());
    assert!(!little.kept.exists());
    let shared = little.kept.with_file_name(".assets");
    assert_eq!(std::fs::read_dir(shared).unwrap().count(), 0);
}

/// A running machine sees what it gains at once. Until that is beside what is
/// kept of it, the next vmm would have it go on with other files than it has
/// seen, and so it does not go on.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm and a C compiler"]
async fn a_machine_that_sees_a_file_that_is_not_kept_yet_is_not_protected() {
    let files = tempfile::tempdir_in("/dev/shm").unwrap();
    let mut start = Start::of(Program::Writes);
    start.files = Some(files.path().to_owned());
    let stand_in = StandIn::new(start.directory.path());
    start.environment.clone_from(&stand_in.environment);
    let crash = start.directory.path().join("crash");
    let planted = ("VIRTAX_TRY_CRASH", crash.display().to_string());
    start.environment.push(planted);
    let mut little = start.run().await;
    little.counted(100).await;
    let file = files.path().join("gained");
    std::fs::write(&file, b"gained").unwrap();
    let gain = |at: &str| GainRequest {
        file: file.display().to_string(),
        at: at.into(),
    };
    let lacks = |kept: &Path| {
        let mut lacks = protection(kept).unwrap().lacks;
        lacks.retain(|why| why.contains("gained"));
        lacks.len()
    };
    let mut orders = little.vmm().orders.clone();
    orders.gain(gain("one")).await.unwrap();
    assert_eq!(lacks(&little.kept), 0);
    // It has that one, and has gained nothing.
    orders.gain(gain("one")).await.unwrap_err();
    assert_eq!(lacks(&little.kept), 0);

    // What it sees now cannot be written, and then it can.
    let seen = files.path().join("made/seen");
    let aside = files.path().join("aside");
    std::fs::rename(&seen, &aside).unwrap();
    std::fs::write(&seen, "").unwrap();
    orders.gain(gain("two")).await.unwrap_err();
    assert_eq!(lacks(&little.kept), 1);
    // That it does not gain another one changes nothing about it.
    orders.gain(gain("one")).await.unwrap_err();
    assert_eq!(lacks(&little.kept), 1);
    std::fs::remove_file(&seen).unwrap();
    std::fs::rename(&aside, &seen).unwrap();
    orders.gain(gain("three")).await.unwrap();
    assert_eq!(lacks(&little.kept), 0);
    assert!(load(&little.kept, After::Vmm).is_ok());

    // The vmm ends in between.
    std::fs::write(&crash, "1").unwrap();
    orders.gain(gain("four")).await.unwrap_err();
    drop(little.vmm.take());
    let left = load(&little.kept, After::Vmm);
    assert!(matches!(left, Err(Refused::NotProtected(_))), "{left:?}");
}

/// A machine that was stopped and is started again by the same vmm has the
/// files it is started from beside what is kept of it as before.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn a_machine_that_is_stopped_and_started_has_its_files_beside_it_again() {
    let mut little = Start::of(Program::Writes).run().await;
    little.counted(100).await;
    let first = load(&little.kept, After::Vmm).unwrap();
    assert!(!first.assets.is_empty());
    let mut orders = little.vmm().orders.clone();
    for _ in 0..2 {
        orders.stop(StopRequest::default()).await.unwrap();
        orders.start(StartRequest::default()).await.unwrap();
        little.said = Said::of(&little.kept.join("memory"));
        little.counted(little.said.count() + 100).await;
        let lacks = protection(&little.kept).unwrap().lacks;
        assert!(!lacks.iter().any(|why| why.contains("asset")), "{lacks:?}");
        let again = load(&little.kept, After::Vmm).unwrap();
        assert_eq!(again.assets, first.assets);
        assert_eq!(again.prepare.fittings, first.prepare.fittings);
    }
}

/// A file system in memory with room for `bytes`, which only this thread and
/// what it starts see.
struct SmallDisk(std::ffi::CString);

impl SmallDisk {
    fn at(path: &Path, bytes: u64) -> Self {
        let size = std::ffi::CString::new(format!("size={bytes}")).unwrap();
        let at = std::ffi::CString::new(path.as_os_str().as_encoded_bytes()).unwrap();
        let done = |done: libc::c_int| assert_eq!(done, 0, "{}", std::io::Error::last_os_error());
        let private = libc::MS_REC | libc::MS_PRIVATE;
        let none = std::ptr::null();
        // SAFETY: each call takes flags, null, and strings that live here.
        unsafe {
            done(libc::unshare(libc::CLONE_NEWNS));
            done(libc::mount(none, c"/".as_ptr(), none, private, none.cast()));
            let kind = c"tmpfs".as_ptr();
            done(libc::mount(
                kind,
                at.as_ptr(),
                kind,
                0,
                size.as_ptr().cast(),
            ));
        }
        Self(at)
    }

    fn free(&self) -> u64 {
        // SAFETY: an all-zero statvfs is a valid value for the kernel to fill in.
        let mut seen: libc::statvfs = unsafe { std::mem::zeroed() };
        // SAFETY: the string lives, and so does what is filled in.
        assert_eq!(unsafe { libc::statvfs(self.0.as_ptr(), &raw mut seen) }, 0);
        seen.f_bavail * seen.f_frsize
    }
}

impl Drop for SmallDisk {
    fn drop(&mut self) {
        // SAFETY: the string lives.
        unsafe { libc::umount2(self.0.as_ptr(), libc::MNT_DETACH) };
    }
}

/// A machine that is kept because every one is runs also when what it is kept
/// on is full, says that it is not protected and why, and leaves the room that
/// a comeback of the others needs: first its assets do not fit, then its
/// records, then its memory. What a killed vmm left of a copy is not in the
/// way of a machine that fits: what this one is shown has 70 MiB, nearly all
/// of them holes, and its records have 5.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm and root"]
async fn a_full_disk_costs_a_machine_its_protection_and_nothing_else() {
    const MIB: u64 = 1 << 20;
    let assets = "its assets are not beside what is kept of it";
    for (room, left, begins, what, files) in [
        (STAYS_FREE + 8 * MIB, 0, assets, "the files it is shown", 1),
        (STAYS_FREE + 80 * MIB, 12, "", "", 2),
        (
            STAYS_FREE + 2 * MIB,
            0,
            "cannot keep the machine in ",
            "its records",
            0,
        ),
        (0, 0, "cannot keep the machine in ", "its records", 0),
    ] {
        let from = tempfile::tempdir().unwrap();
        let start = Start {
            files: Some(from.path().to_owned()),
            keeps: Keeps::Each,
            ..Start::of(Program::Writes)
        };
        let each = start.directory.path().join("each");
        std::fs::create_dir(&each).unwrap();
        let small = SmallDisk::at(&each, MEMORY + room);
        let shared = each.join(".assets");
        if left > 0 {
            std::fs::create_dir(&shared).unwrap();
            std::fs::write(shared.join(".new"), vec![1; left << 20]).unwrap();
        }
        let mut little = start.run().await;
        little.counted(100).await;
        let keeping = &mut little.vmm.as_mut().unwrap().keeping;
        let said = keeping.protection(kept::ProtectionRequest {}).await;
        let said = said.unwrap().into_inner();
        let no_room = format!("no room in what is kept for {what}");
        let why = said.lacks.iter().find(|why| why.contains(&no_room));
        assert_eq!(why.is_none(), what.is_empty(), "{:?}", said.lacks);
        assert!(
            why.is_none_or(|why| why.starts_with(begins)),
            "{:?}",
            said.lacks
        );
        // It was looked at before the first byte of it was written, with all
        // its holes: how much of it is written is known only once it is read.
        let looked = why.is_none_or(|why| begins != assets || !why.contains("it takes 0,"));
        assert!(looked, "{why:?}");
        assert_eq!(said.since, 0);
        assert_eq!(
            std::fs::read_dir(&shared).map_or(0, Iterator::count),
            files,
            "{:?}",
            said.lacks
        );
        let own = std::fs::read_dir(&little.kept).unwrap().count();
        assert_eq!(own == 0, files == 0, "{own} files");
        assert!(small.free() >= STAYS_FREE.min(MEMORY + room), "{room}");
        assert_eq!(little.said.wrong(), 0);
        drop(little);
        drop(small);
    }
}

/// What has to stay free is not asked of a machine that starts itself again:
/// it had its place there. It is asked again of one that was stopped.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm and root"]
async fn a_machine_starts_itself_again_where_a_new_one_has_no_room() {
    const MIB: u64 = 1 << 20;
    let start = Start::of(Program::Restarts);
    let each = start.directory.path().join("each");
    std::fs::create_dir(&each).unwrap();
    let small = SmallDisk::at(&each, MEMORY + STAYS_FREE + 20 * MIB);
    let mut little = start.run().await;
    little.counted(100).await;
    std::fs::write(each.join("others"), vec![1; 30 << 20]).unwrap();
    assert!(small.free() < STAYS_FREE);
    // This test does not hold the memory of its first run either.
    little.said = Said::of(Path::new("/dev/null"));
    little.vmm().type_in(vec![1]).await;
    let since = Instant::now();
    while little.vmm.as_mut().unwrap().busy().await.boots < 2 {
        assert!(since.elapsed() < PATIENCE, "it does not start again");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    little.said = Said::of(&little.kept.join("memory"));
    little.counted(little.said.count() + 100).await;
    load(&little.kept, After::Vmm).expect("it is kept again");

    let mut orders = little.vmm().orders.clone();
    orders.stop(StopRequest::default()).await.unwrap();
    let refused = orders.start(StartRequest::default()).await.unwrap_err();
    let why = "no room in what is kept for its records: ";
    assert!(refused.message().contains(why), "{refused}");
    drop(little);
    drop(small);
}

fn is_root() -> bool {
    // SAFETY: it takes nothing and never fails.
    unsafe { libc::geteuid() == 0 }
}

/// A copy that a vmm began and that was killed is taken away before the next
/// one looks for its room.
#[test]
fn half_a_copy_is_not_in_the_way_of_the_next() {
    if !is_root() {
        return;
    }
    let (machines, elsewhere) = (tempfile::tempdir().unwrap(), tempfile::tempdir().unwrap());
    let small = SmallDisk::at(machines.path(), STAYS_FREE + (10 << 20));
    let one = machines.path().join("one");
    let shared = machines.path().join(".assets");
    std::fs::create_dir(&one).unwrap();
    std::fs::create_dir(&shared).unwrap();
    std::fs::write(shared.join(".new"), vec![1; 8 << 20]).unwrap();
    let kernel = elsewhere.path().join("kernel");
    std::fs::write(&kernel, vec![2; 5 << 20]).unwrap();
    let kept = assets::keep(&one, &kernel, None, "its kernel").unwrap();
    assert_eq!(std::fs::read(&kept.file).unwrap(), vec![2; 5 << 20]);
    assert_eq!(std::fs::read_dir(&shared).unwrap().count(), 1);
    drop(small);
}

/// Other machines can take the rest while a file is copied: it is looked at
/// again then, and what was copied goes.
#[test]
fn a_copy_goes_when_others_took_the_rest_meanwhile() {
    const SIZE: u64 = 60 << 20;
    if !is_root() {
        return;
    }
    let elsewhere = tempfile::tempdir().unwrap();
    let kernel = elsewhere.path().join("kernel");
    std::fs::File::create(&kernel)
        .unwrap()
        .set_len(SIZE)
        .unwrap();
    for _ in 0..20 {
        let machines = tempfile::tempdir().unwrap();
        let small = SmallDisk::at(machines.path(), STAYS_FREE + SIZE + (1 << 20));
        let one = machines.path().join("one");
        std::fs::create_dir(&one).unwrap();
        let new = machines.path().join(".assets/.new");
        let others = machines.path().join("others");
        // It sees the small disk, as the thread that made it does.
        let taking = std::thread::spawn(move || {
            let since = Instant::now();
            while !new.exists() {
                assert!(since.elapsed() < PATIENCE, "no copy is begun");
                std::thread::yield_now();
            }
            let others = std::fs::File::create(others).unwrap();
            let bytes = libc::off_t::try_from(SIZE + (2 << 20)).unwrap();
            // SAFETY: it takes a file that is open and three numbers.
            let took = unsafe { libc::fallocate(others.as_raw_fd(), 0, 0, bytes) };
            assert_eq!(took, 0, "{}", std::io::Error::last_os_error());
            // It gets its length once all of it is copied.
            new.metadata().is_ok_and(|new| new.len() < SIZE)
        });
        let kept = assets::keep(&one, &kernel, None, "its kernel");
        let meanwhile = taking.join().unwrap();
        let shared = machines.path().join(".assets");
        let left = std::fs::read_dir(shared).unwrap().count();
        drop(small);
        if !meanwhile {
            continue;
        }
        let why = format!("{:#}", kept.unwrap_err());
        assert!(
            why.contains("no room in what is kept for its kernel: "),
            "{why}"
        );
        assert!(why.contains("it takes 0, "), "{why}");
        assert_eq!(left, 0);
        return;
    }
    panic!("the copy was done before the others began, each time");
}

/// The vmm of a machine that is not kept does not touch the device.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm and a C compiler"]
async fn a_machine_that_is_not_kept_is_not_given_to_the_host_module() {
    let mut start = Start::of(Program::Writes);
    let stand_in = StandIn::new(start.directory.path());
    stand_in.takes(2);
    start.environment.clone_from(&stand_in.environment);
    (start.cpus, start.keeps) = (2, Keeps::Not);
    let little = start.run().await;
    little.counted(1000).await;
    assert_eq!(stand_in.answers(), [0; 0]);
}

/// Each byte typed is given to the machine once, wherever its vmm ends; with
/// the answers left out of the records, each end between a byte's taking and
/// the processor's getting it loses that byte, and nothing else.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn a_byte_typed_is_read_once_wherever_the_vmm_ends() {
    let (wrong, little) = serial_input(Program::Reads, 16, Without::Nothing).await;
    little.report("reads");
    assert_eq!(wrong, 0);
    let (wrong, _) = serial_input(Program::Reads, 16, Without::Answers).await;
    assert!(wrong >= OWED, "the control sees what is lost");
}

#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn bytes_read_by_one_instruction_are_read_once_wherever_the_vmm_ends() {
    let (wrong, little) = serial_input(Program::ReadsStrings, 16, Without::Nothing).await;
    little.report("reads strings");
    assert_eq!(wrong, 0);
}

async fn registers(without: Without) -> (u64, u64, Little) {
    let rounds = number("VIRTAX_TRY_ROUNDS", 20);
    let mut little = Little::start(Program::Writes).await;
    let mut made = 0;
    for round in 0..rounds {
        little
            .counted(little.said.count() + 100 + rand() % 400)
            .await;
        let (left, done) = little.crash();
        if matches!(done.again, virtax_vmm::keep::access::Again::Make(_)) {
            made += 1;
        }
        println!("kept: round {round} at {}: {done}", little.said.count());
        little.come_back(left, without).await;
    }
    little.counted(little.said.count() + 200).await;
    let wrong = little.said.wrong();
    println!("kept: {rounds} ends, {made} with a write owed: {wrong} writes lost");
    (wrong, made, little)
}

/// A write to a device's register that the vmm had not made when it ended is
/// made, although the processor is past it; left out, the machine reads what
/// was there before.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn a_write_is_made_wherever_the_vmm_ends() {
    let (wrong, made, little) = registers(Without::Nothing).await;
    little.report("writes");
    assert_eq!(wrong, 0);
    assert!(made > 0, "no end came between a write and its making");
    let (wrong, made, _) = registers(Without::Exits).await;
    assert!(made > 0);
    assert_eq!(wrong, made, "the control sees each write that is lost");
}

/// A machine that was prepared and not restored has not come back: what is
/// kept of it is as it was, and another vmm goes on with it.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn a_vmm_that_only_prepares_changes_nothing_that_is_kept() {
    let files = |directory: &Path| -> BTreeMap<_, _> {
        let read = |entry: std::io::Result<std::fs::DirEntry>| {
            let entry = entry.unwrap();
            (entry.file_name(), std::fs::read(entry.path()).unwrap())
        };
        std::fs::read_dir(directory).unwrap().map(read).collect()
    };
    let mut little = Little::start(Program::Writes).await;
    little.counted(500).await;
    let (left, _) = little.crash();
    let before = files(&little.kept);
    let read = load(&little.kept, After::Vmm).expect("the machine can go on");
    let words = words(&little.environment);
    let (of, at) = (vmm::program(), little.directory.path());
    let mut vmm = Vmm::of(&of, at, Path::new(NO_BLOCKS), &words).await;
    let back = kept::ComeBack {
        exits: left.exits.clone(),
        run: read.run,
    };
    let keeps = vmm.keep(&little.kept, Some(back)).await;
    keeps.expect("the vmm takes the machine up");
    let prepared = vmm.orders.prepare(read.prepare).await;
    prepared.expect("the machine is prepared");
    drop(vmm);
    let after = files(&little.kept);
    assert_eq!(
        before.keys().collect::<Vec<_>>(),
        after.keys().collect::<Vec<_>>()
    );
    for (name, was) in &before {
        assert!(after[name] == *was, "{} changed", name.display());
    }
    little.come_back(left, Without::Nothing).await;
    little.counted(little.said.count() + 200).await;
    assert_eq!(little.said.wrong(), 0);
    assert!(files(&little.kept) != before, "one that restores writes");
}

/// A machine whose state was taken may run somewhere else. A new vmm has it
/// back held and does not let it run with the state, however it is asked. It
/// stays one whose state was taken, for the next crash as well, until an order
/// lets it run.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn a_machine_whose_state_was_taken_comes_back_held_until_it_is_let_run() {
    let mut little = Little::start(Program::Writes).await;
    little.counted(500).await;
    let orders = &mut little.vmm.as_mut().expect("a vmm runs").orders;
    orders.pause(PauseRequest::default()).await.expect("held");
    orders.save(SaveRequest::default()).await.expect("taken");
    let (left, _) = little.crash();
    let stood = little.said.count();

    let mut read = load(&little.kept, After::Vmm).expect("the machine can come back");
    assert!(read.paused && read.handed_out);
    read.state.processors = left.processors;
    read.state.chips = Some(left.chips);
    let words = words(&little.environment);
    let (of, at) = (vmm::program(), little.directory.path());
    let mut vmm = Vmm::of(&of, at, Path::new(NO_BLOCKS), &words).await;
    let back = kept::ComeBack {
        exits: left.exits,
        run: read.run,
    };
    let keeps = vmm.keep(&little.kept, Some(back)).await;
    keeps.expect("the vmm takes the machine up");
    let prepared = vmm.orders.prepare(read.prepare).await;
    prepared.expect("the machine is prepared");
    let restore = |paused| RestoreRequest {
        state: saved::encode(&read.state),
        paused: Some(paused),
    };
    let runs = vmm.orders.restore(restore(false)).await;
    let status = runs.expect_err("it may run somewhere else");
    assert_eq!(status.code(), tonic::Code::FailedPrecondition, "{status:?}");
    let held = vmm.orders.restore(restore(true)).await;
    held.expect("it is back, held");
    little.vmm = Some(vmm);
    tokio::time::sleep(Duration::from_millis(200)).await;
    assert_eq!(little.said.count(), stood, "it stands still");
    let handed_out = || load(&little.kept, After::Vmm).map(|read| read.handed_out);
    assert!(handed_out().expect("it is kept"), "for the next crash too");

    let orders = &mut little.vmm.as_mut().expect("a vmm runs").orders;
    let resumed = orders.resume(ResumeRequest::default()).await;
    resumed.expect("an order lets it run");
    little.counted(stood + 200).await;
    assert_eq!(little.said.wrong(), 0);
    let handed_out = load(&little.kept, After::Vmm).map(|read| read.handed_out);
    assert!(!handed_out.expect("it is kept"), "it runs here");
}

/// A machine that is prepared has its directory and its memory already: a
/// start would write another one over them. It is refused, and the machine
/// can still be restored.
#[tokio::test]
#[ignore = "needs /dev/kvm and a C compiler"]
async fn a_machine_that_is_prepared_is_not_started_too() {
    let mut little = Little::start(Program::Writes).await;
    little.counted(500).await;
    let (left, _) = little.crash();
    let mut read = load(&little.kept, After::Vmm).expect("the machine can go on");
    read.state.processors = left.processors;
    read.state.chips = Some(left.chips);
    let words = words(&little.environment);
    let (of, at) = (vmm::program(), little.directory.path());
    let mut vmm = Vmm::of(&of, at, Path::new(NO_BLOCKS), &words).await;
    let another = little.kept.with_file_name("another");
    let keeps = vmm.keep(&another, None).await;
    keeps.expect("the vmm is told to keep it");
    let prepared = vmm.orders.prepare(read.prepare).await;
    prepared.expect("the machine is prepared");
    let started = vmm.orders.start(StartRequest::default()).await;
    let status = started.expect_err("it is not started");
    let code = status.code();
    assert_eq!(code, tonic::Code::FailedPrecondition, "{status:?}");
    let restore = RestoreRequest {
        state: saved::encode(&read.state),
        paused: Some(true),
    };
    vmm.orders.restore(restore).await.expect("it is restored");
}

/// A machine that did not follow when it was to get more memory, and is to
/// have what it has after all, does not get more later: not by itself, and not
/// in the next vmm.
#[tokio::test]
#[ignore = "needs /dev/kvm"]
async fn more_memory_that_is_taken_back_is_not_asked_for_after_a_comeback() {
    use virtax_vmm::vm::virtio::mem::BLOCK;
    let start = Start {
        most: MEMORY + BLOCK,
        ..Start::of(Program::Writes)
    };
    let mut little = start.run().await;
    let requested = |kept: &Path| {
        let read = load(kept, After::Vmm).expect("the machine can go on");
        let mut devices = read.state.devices.iter();
        let plugged = devices.find_map(|device| device.plugged.as_ref());
        plugged.expect("it has memory to grow into").requested
    };
    let mut orders = little.vmm().orders.clone();
    for (memory, asked) in [(MEMORY + BLOCK, BLOCK), (MEMORY, 0)] {
        let resize = ResizeRequest {
            memory: Some(memory),
            cpus: None,
        };
        // Its program knows nothing of the device, so it never follows.
        orders.resize(resize).await.expect("the machine is asked");
        assert_eq!(requested(&little.kept), asked);
    }
    let (left, _) = little.crash();
    little.come_back(left, Without::Nothing).await;
    assert_eq!(requested(&little.kept), 0);
}

/// An access that is stopped at.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Stopped {
    /// An OUT to a register that is read back.
    PortWrite,
    /// A write to a register in memory that is read back.
    MemoryWrite,
    /// An OUT of a byte that is sent, and may be sent once.
    Sent,
    /// The same by an instruction for seven.
    SentOfSeven,
    /// An IN of a byte that is gone from the device then.
    Received,
}

impl Stopped {
    fn at(self) -> (Program, Wanted) {
        let (program, port, write, place) = match self {
            Self::PortWrite => (Program::WritesPort, true, true, 0x3ff),
            Self::MemoryWrite => (Program::Writes, false, true, REGISTER),
            Self::Sent => (Program::Says, true, true, 0x3f8),
            Self::SentOfSeven => (Program::WritesStrings, true, true, 0x3f8),
            Self::Received => (Program::Reads, true, false, 0x3f8),
        };
        (program, Wanted { port, write, place })
    }
}

/// Types a byte each millisecond, from the one with the place `next`, for as
/// long as the vmm takes them.
fn types_on(little: &Little, next: u64) {
    let typing = little.vmm().typing.clone();
    tokio::spawn(async move {
        for at in next.. {
            let bytes = typed(at, 1);
            let typed = Some(Characters { bytes });
            if typing.send(ConsoleRequest { typed }).await.is_err() {
                break;
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    });
}

/// How often a machine's access was made whose vmm ended at `place` of it.
/// What the device holds by then is changed in between, so that a register
/// written again shows.
async fn times_made(
    little: &mut Little,
    stopped: Stopped,
    place: Place,
    without: Without,
) -> usize {
    let (_, wanted) = stopped.at();
    let console = matches!(stopped, Stopped::Sent | Stopped::SentOfSeven);
    little.counted(little.said.count() + 20).await;
    let halted = Halted::at(little.vmm().id(), wanted, place);
    let data = halted.access.data.clone();
    // The rest of the vmm goes on, and hands on what it has of the console.
    let written = little.vmm().written.clone();
    let mut sent = Vec::new();
    if console {
        let last = match place {
            Place::Given => data[0].wrapping_sub(1),
            Place::CarriedOut => *data.last().unwrap(),
        };
        let since = Instant::now();
        while written.lock().unwrap().last() != Some(&last) {
            assert!(since.elapsed() < PATIENCE, "{last} is not handed on");
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
        sent = written.lock().unwrap().clone();
        sent.drain(..sent.len().saturating_sub(10));
    }
    if stopped == Stopped::Received {
        // So that a byte asked for too often is the next one.
        let since = Instant::now();
        while serial_port(&little.kept).serial.unwrap().in_buffer.len() < 3 {
            assert!(since.elapsed() < PATIENCE, "nothing more is typed");
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }
    let left = halted.freeze().end(&little.msrs);
    little.vmm = None;
    let (given, wrong) = (little.said.count(), little.said.wrong());
    let done = access::of(&little.kept, &left.exits[0]);
    *little.seen.entry(done.to_string()).or_default() += 1;
    let other = data.first().map(|byte| u32::from(!byte));
    let change = |state: &mut proto::saved::State| match (stopped, place, other) {
        (Stopped::PortWrite, Place::CarriedOut, Some(other)) => {
            let serial = state.legacy.as_mut().unwrap().serial.as_mut().unwrap();
            assert_eq!(serial.scratch, u32::from(data[0]));
            serial.scratch = other;
        }
        (Stopped::MemoryWrite, Place::CarriedOut, Some(other)) => {
            let register = &mut state.devices[0].config[0x3c];
            assert_eq!(*register, data[0]);
            *register = other as u8;
        }
        _ => {}
    };
    let next = taken(&little.kept, given);
    little.come_back_with(left, without, change).await;
    if stopped == Stopped::Received {
        types_on(little, next);
    }
    little.counted(given + 30).await;
    let seen_other = little.said.wrong() > wrong;
    match (stopped, place) {
        (Stopped::PortWrite | Stopped::MemoryWrite, Place::Given) => usize::from(!seen_other),
        (Stopped::PortWrite | Stopped::MemoryWrite, _) => {
            if seen_other {
                1
            } else {
                2
            }
        }
        (Stopped::Received, _) => {
            let all = little.said.given(given + 20);
            let (before, after) = all.split_at(usize::try_from(given).unwrap());
            let next = (u64::from(*before.last().unwrap()) + 1) % TURN;
            times_in(after, &[next as u8], TURN)
        }
        (Stopped::Sent | Stopped::SentOfSeven, _) => {
            let since = Instant::now();
            let written = little.vmm().written.clone();
            while written.lock().unwrap().len() < 20 {
                assert!(since.elapsed() < PATIENCE, "nothing is handed on");
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
            sent.extend_from_slice(&written.lock().unwrap()[..20]);
            times_in(&sent, &data, 256)
        }
    }
}

/// How often the bytes `of` stand in `all`, which counts up modulo `turn`:
/// each as often as the others, and each byte that is none of them once.
fn times_in(all: &[u8], of: &[u8], turn: u64) -> usize {
    let times: Vec<usize> = of
        .iter()
        .map(|byte| all.iter().filter(|other| *other == byte).count())
        .collect();
    assert!(times.iter().all(|other| *other == times[0]), "{all:?}");
    let others: Vec<u64> = all
        .iter()
        .filter(|byte| !of.contains(byte))
        .map(|byte| u64::from(*byte))
        .collect();
    let is_next = |pair: &[u64]| {
        let mut next = (pair[0] + 1) % turn;
        while of.contains(&(next as u8)) {
            next = (next + 1) % turn;
        }
        pair[1] == next
    };
    assert!(others.windows(2).all(is_next), "{all:?}");
    times[0]
}

/// Stops a vmm at both places of an access: KVM has given it to the vmm, and
/// the vmm has made it but KVM has not gone on. Each time it is to be made
/// once. `wrong` says how often it is made at the two places when the next
/// vmm is not told how the processors left KVM, and when it is told that but
/// not that the access was begun.
async fn stopped_at(stopped: Stopped, wrong: [(Without, [usize; 2]); 2]) {
    let rounds = number("VIRTAX_TRY_ROUNDS", 20);
    let tries = [(Without::Nothing, [1, 1], rounds)]
        .into_iter()
        .chain(wrong.map(|(without, times)| (without, times, 3)));
    for (without, expected, rounds) in tries {
        let mut little = Little::start(stopped.at().0).await;
        if stopped == Stopped::Received {
            types_on(&little, 0);
        }
        for (place, expected) in [Place::Given, Place::CarriedOut].into_iter().zip(expected) {
            for round in 0..rounds {
                let times = times_made(&mut little, stopped, place, without).await;
                println!("kept: stopped {stopped:?} {place:?} {without:?} {round} made {times}");
                assert_eq!(
                    times, expected,
                    "{stopped:?} {place:?} {without:?}, round {round}"
                );
            }
        }
        little.report(&format!("{stopped:?} without {without:?}"));
    }
}

/// KVM leaves the processor on an OUT until it is run again. An OUT the vmm
/// has made is made a second time then, if nothing says that it was made.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm, root and bpftrace"]
async fn a_write_to_a_port_is_made_once_where_kvm_would_repeat_it() {
    let wrong = [(Without::Exits, [1, 2]), (Without::Marks, [1, 2])];
    stopped_at(Stopped::PortWrite, wrong).await;
}

/// KVM moves the processor past a write to memory before the vmm has it. A
/// write the vmm has not made is lost then, if nothing says so.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm, root and bpftrace"]
async fn a_write_to_memory_is_made_once_where_kvm_would_lose_it() {
    let wrong = [(Without::Exits, [0, 1]), (Without::Marks, [1, 2])];
    stopped_at(Stopped::MemoryWrite, wrong).await;
}

/// A byte that went out cannot be taken back.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm, root and bpftrace"]
async fn a_byte_is_sent_once_where_kvm_would_send_it_again() {
    let wrong = [(Without::Exits, [1, 2]), (Without::Marks, [1, 2])];
    stopped_at(Stopped::Sent, wrong).await;
}

#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm, root and bpftrace"]
async fn a_byte_of_seven_is_sent_once_where_kvm_would_lose_it() {
    let wrong = [(Without::Exits, [0, 1]), (Without::Marks, [1, 2])];
    stopped_at(Stopped::SentOfSeven, wrong).await;
}

/// A byte that was read is gone from the device, and the processor does not
/// have it yet.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm, root and bpftrace"]
async fn a_byte_is_received_once_where_kvm_would_ask_for_the_next() {
    let wrong = [(Without::Exits, [1, 0]), (Without::Marks, [1, 0])];
    stopped_at(Stopped::Received, wrong).await;
}

/// What the machine writes to its serial port is handed on in its order and
/// once: all of it from where the machine stood when the vmm before ended,
/// up to what this one had not handed on when it ended itself.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn nothing_written_to_the_serial_port_is_handed_on_twice() {
    let rounds = number("VIRTAX_TRY_ROUNDS", 20);
    let mut little = Little::start(Program::WritesStrings).await;
    let (mut from, mut handed_on, mut missing) = (0, 0, 0);
    for round in 0..=rounds {
        little.counted(from + 70 + rand() % 700).await;
        let written = little.vmm().written.clone();
        let (left, done) = little.crash();
        let to = little.said.count();
        println!("kept: round {round} at {to}: {done}");
        tokio::time::sleep(Duration::from_millis(20)).await;
        let bytes: Vec<u8> = written.lock().unwrap().drain(..).collect();
        let first = bytes.first().unwrap_or_else(|| {
            panic!("the machine wrote from {from} to {to}, and nothing is handed on")
        });
        // It counts seven at a time, and may have been anywhere in them.
        let place = (from..=from + 7).find(|place| *place as u8 == *first);
        let place = place.unwrap_or_else(|| panic!("{first} comes first after {from}"));
        assert!(place >= handed_on, "{place} came again after {handed_on}");
        missing += place - handed_on;
        for (place, byte) in (place..).zip(&bytes) {
            assert_eq!(*byte, place as u8, "at {place}");
        }
        handed_on = place + bytes.len() as u64;
        assert!(handed_on <= to + 7, "{handed_on} of {to}");
        from = to;
        if round < rounds {
            little.come_back(left, Without::Nothing).await;
        }
    }
    little.report("writes strings");
    println!("kept: {from} bytes written, {missing} never handed on");
}

/// How long a processor waits for a device, in this build with a machine
/// that is kept and one that is not, and in the build VIRTAX_TRY_BEFORE
/// names. Only a write changes what is kept.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm; takes times, so it wants a build with --release and an idle computer"]
async fn an_access_takes_so_long() {
    let since = Instant::now();
    // SAFETY: every processor KVM runs on has the counter.
    let ticks = || unsafe { std::arch::x86_64::_rdtsc() };
    let begun = ticks();
    std::thread::sleep(Duration::from_millis(200));
    let per_us = (ticks() - begun) as f64 / since.elapsed().as_micros() as f64;
    let before = std::env::var("VIRTAX_TRY_BEFORE").ok();
    let mut builds = vec![("kept", vmm::program(), Keeps::Told)];
    builds.push(("not kept", vmm::program(), Keeps::Not));
    builds.extend(before.map(|before| ("before", before, Keeps::Not)));
    for (name, build, keeps) in builds {
        let timed = Start {
            of: build,
            keeps,
            ..Start::of(Program::Timed)
        };
        let little = timed.run().await;
        while little.said.count() < little::TIMES {
            assert!(since.elapsed() < Duration::from_secs(120));
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        for (which, what) in little::TIMED.iter().enumerate() {
            let mut took = little.said.ticks(which);
            took.sort_unstable();
            let us = |part: f64| {
                let at = (part * (took.len() - 1) as f64) as usize;
                f64::from(took[at]) / per_us
            };
            println!(
                "kept: {name}: {what}, {} times: {:.2} us in the middle, {:.2} us 99 of 100, {:.1} us 999 of 1000, {:.0} us at worst",
                took.len(),
                us(0.5),
                us(0.99),
                us(0.999),
                us(1.0)
            );
        }
    }
}

/// How long a start takes, from the order to take the machine to the answer
/// that it runs, with the same three builds in turn. All of them have the
/// kernel and the assets on another file system than what is kept, as a
/// server has.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm; takes times, so it wants a build with --release and an idle computer"]
async fn a_start_takes_so_long() {
    let before = std::env::var("VIRTAX_TRY_BEFORE").ok();
    let mut builds = vec![("kept", vmm::program(), Keeps::Told)];
    builds.push(("not kept", vmm::program(), Keeps::Not));
    builds.extend(before.map(|before| ("before", before, Keeps::Not)));
    let mut took = vec![Vec::new(); builds.len()];
    for _ in 0..number("VIRTAX_TRY_STARTS", 100) {
        for ((_, build, keeps), took) in builds.iter().zip(&mut took) {
            let files = tempfile::tempdir().unwrap();
            let start = Start {
                of: build.clone(),
                keeps: *keeps,
                files: Some(files.path().to_owned()),
                ..Start::of(Program::Writes)
            };
            took.push(start.run().await.started_in.as_micros());
        }
    }
    for ((name, ..), mut took) in builds.iter().zip(took) {
        took.sort_unstable();
        let us = |part: f64| took[(part * (took.len() - 1) as f64) as usize];
        println!(
            "kept: {name}: a start, {} times: {} us in the middle, {} us 99 of 100, {} us at worst",
            took.len(),
            us(0.5),
            us(0.99),
            us(1.0)
        );
    }
}

/// A machine that goes on from a state, moved here or from a point, is kept
/// anew, and its memory device answers from the moment the state is set. So
/// what it answers from is written before that, and not only after it.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn the_memory_device_of_a_machine_from_a_state_is_kept_before_it_answers() {
    use virtax_vmm::vm::virtio::mem::BLOCK;
    let start = Start {
        most: MEMORY + BLOCK,
        ..Start::of(Program::Writes)
    };
    let mut little = start.run().await;
    little.counted(100).await;
    let (left, _) = little.crash();
    let mut read = load(&little.kept, After::Vmm).expect("the machine can go on");
    let devices = &mut read.state.devices;
    let memory = devices
        .iter_mut()
        .find_map(|device| device.plugged.as_mut())
        .expect("the machine has memory to grow into");
    memory.requested = BLOCK;
    let wanted = memory.clone();
    read.state.processors = left.processors;
    read.state.chips = Some(left.chips);

    let words = words(&little.environment);
    let (of, at) = (vmm::program(), little.directory.path());
    let mut vmm = Vmm::of(&of, at, Path::new(NO_BLOCKS), &words).await;
    let here = little.directory.path().join("arrived");
    vmm.keep(&here, None).await.expect("the vmm keeps it");
    let prepared = vmm.orders.prepare(read.prepare).await;
    prepared.expect("the machine is prepared");
    let restore = RestoreRequest {
        state: saved::encode(&read.state),
        paused: Some(true),
    };
    let restored = vmm.orders.restore(restore).await;
    restored.expect("the machine arrives");
    let file = here.join("plugged");
    let [writes, ..] = virtax_vmm::keep::record::counts(&file).unwrap();
    assert_eq!(writes, 2, "without the state, and with it");
    let kept = load(&here, After::Vmm).expect("it is kept here");
    let mut plugged = kept
        .state
        .devices
        .iter()
        .filter_map(|it| it.plugged.as_ref());
    assert_eq!(plugged.next(), Some(&wanted));
}
