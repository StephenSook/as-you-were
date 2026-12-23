//! A machine goes on in a new vmm although the one before ended without a
//! save, at any instruction of it.
#![cfg(target_arch = "x86_64")]
#![allow(clippy::unwrap_used)]

#[path = "kept/crash.rs"]
mod crash;
#[path = "kept/little.rs"]
mod little;
#[path = "kept/vmm.rs"]
mod vmm;

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use virtax_machine::proto as machine;
use virtax_vmm::keep::access::{BEGUN, answer_again};
use virtax_vmm::keep::record::Record;
use virtax_vmm::keep::{After, load};
use virtax_vmm::proto::kept;
use virtax_vmm::*;

use crash::Left;
use little::{Program, Said};
use vmm::Vmm;

/// The machine's disk is a file: no storage server is asked.
const NO_BLOCKS: &str = "/nowhere/blocks.sock";
const MEMORY: u64 = 64 << 20;
const PATIENCE: Duration = Duration::from_secs(20);

fn number(name: &str, otherwise: u64) -> u64 {
    std::env::var(name).map_or(otherwise, |value| value.parse().expect("a number"))
}

/// One machine through as many vmms as end under it.
struct Little {
    directory: tempfile::TempDir,
    kept: PathBuf,
    said: Said,
    vmm: Option<Vmm>,
    msrs: Vec<u32>,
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
#[derive(Clone, Copy, PartialEq, Eq)]
enum Without {
    Nothing,
    /// The devices' records name no access and its answer.
    Answers,
    /// The new vmm is not told how the processors left KVM.
    Exits,
}

impl Little {
    async fn start(program: Program) -> Self {
        Self::start_in(program, &vmm::program(), Keeps::Told).await
    }

    /// Starts the machine in a vmm of the build `of`.
    async fn start_in(program: Program, of: &str, keeps: Keeps) -> Self {
        let directory = tempfile::tempdir().unwrap();
        let each = directory.path().join("each");
        let kept = each.join("little");
        let disk = directory.path().join("disk");
        std::fs::write(&disk, vec![0; 1 << 20]).unwrap();
        let kernel = program.kernel(directory.path());
        let each = (keeps == Keeps::Each).then_some(each.as_path());
        let mut vmm = Vmm::of(of, directory.path(), Path::new(NO_BLOCKS), each).await;
        if keeps == Keeps::Told {
            let told = vmm.keep(&kept, None).await;
            told.expect("the vmm keeps the machine");
        }
        vmm.orders
            .take(TakeRequest {
                machine: Some(machine::Machine {
                    id: "little".into(),
                    cpus: 1,
                    memory: MEMORY,
                    most: Some(machine::Most {
                        cpus: 1,
                        memory: MEMORY,
                    }),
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
                    ..Default::default()
                }),
            })
            .await
            .expect("the vmm takes the machine");
        vmm.orders
            .start(StartRequest::default())
            .await
            .expect("the machine starts");
        let msrs = vmm.msrs().await;
        assert!(!msrs.is_empty());
        Self {
            said: match keeps {
                Keeps::Not => Said::in_process(vmm.id(), MEMORY),
                _ => Said::of(&kept.join("memory")),
            },
            directory,
            kept,
            vmm: Some(vmm),
            msrs,
            seen: BTreeMap::new(),
        }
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
        let mut read = load(&self.kept, After::Vmm).expect("the machine can go on");
        let mut exits = left.exits;
        match without {
            Without::Nothing => {}
            Without::Answers => access::forget(&self.kept),
            Without::Exits => {
                for exit in &mut exits {
                    *exit = kept::Exit {
                        processor: exit.processor,
                        instruction: exit.instruction,
                        ..Default::default()
                    };
                }
            }
        }
        read.state.processors = left.processors;
        read.state.chips = Some(left.chips);
        let mut vmm = Vmm::new(self.directory.path(), Path::new(NO_BLOCKS), None).await;
        let keeps = vmm.keep(&self.kept, Some(exits)).await;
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

/// How many bytes the serial port had taken when its vmm ended: the machine
/// was given `given` of them.
fn taken(directory: &Path, given: u64) -> u64 {
    use prost::Message;
    let body = virtax_vmm::keep::record::newest(&directory.join("serial"));
    let serial = kept::SerialPort::decode(&body.unwrap().unwrap().1[..]).unwrap();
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

async fn serial_input(program: Program, by: u64, without: Without) -> (u64, Little) {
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
        if matches!(done.again, virtax_vmm::keep::access::Again::Recorded(_)) {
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
    if without == Without::Answers {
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
    let mut little = Little::start_in(Program::Writes, &vmm::program(), Keeps::Each).await;
    little.counted(100).await;
    let (left, _) = little.crash();
    let before = little.said.count();
    little.come_back(left, Without::Nothing).await;
    little.counted(before + 100).await;
    assert_eq!(little.said.wrong(), 0);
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

/// What the machine writes to its serial port is handed on once at most, and
/// what its vmm had not handed on is all that is missing.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs /dev/kvm"]
async fn nothing_written_to_the_serial_port_is_handed_on_twice() {
    let rounds = number("VIRTAX_TRY_ROUNDS", 20);
    let mut little = Little::start(Program::WritesStrings).await;
    let mut last: Option<u64> = None;
    let mut missing = 0;
    for round in 0..=rounds {
        little
            .counted(little.said.count() + 70 + rand() % 700)
            .await;
        let written = little.vmm().written.clone();
        let (left, done) = little.crash();
        println!("kept: round {round} at {}: {done}", little.said.count());
        tokio::time::sleep(Duration::from_millis(20)).await;
        for byte in written.lock().unwrap().drain(..) {
            let from = last.map_or(0, |last| last + 1);
            let ahead = (u64::from(byte) + 256 - from % 256) % 256;
            // Each byte says its place up to 256: many that are missing look
            // like one that came again, but not like one of the last few.
            assert!(ahead < 224, "the byte {byte} came again after {last:?}");
            missing += ahead;
            last = Some(from + ahead);
        }
        if round < rounds {
            little.come_back(left, Without::Nothing).await;
        }
    }
    little.report("writes strings");
    println!("kept: {last:?} bytes written, {missing} never handed on");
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
        let little = Little::start_in(Program::Timed, &build, keeps).await;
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
