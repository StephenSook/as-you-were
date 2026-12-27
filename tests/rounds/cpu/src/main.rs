//! Stands where virtax's worker does in tests/rounds/cpu.sh. On the server that will crash it starts one machine with
//! virtax's own monitor and storage server. As /next of the second Linux it reads what the crash path wrote down and
//! has a new monitor go on with the machine. Every finding is a line that begins with `round: `. With `plain` the same
//! machine runs under virtax's programs as their makers publish them, and nothing of it is kept.

mod monitor;
mod network;
mod numbers;
mod odd;
mod storage;
#[path = "../../../../raise/next/src/whole.rs"]
mod whole;

use monitor::{Monitor, said};
use network::{Network, TAP};
use prost::Message;
use raise_first::host;
use raise_first::order::Order;
use raise_state::names;
use raise_state::record::{self, Object, Record};
use raise_state::room::Room;
use raise_state::state;
use serde::{Deserialize, Serialize};
use std::ffi::CString;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::mem::offset_of;
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::{Duration, Instant};
use virtax_machine::proto as machine;
use virtax_vmm::keep::{After, load};
use virtax_vmm::proto::{kept, saved};
use virtax_vmm::{Assets, Fittings, KernelBoot, RestoreRequest, StartRequest, TakeRequest, Tap, fittings};

pub const BLOCKS: &str = "blocks.sock";

/// All of this outlives the server's Linux.
const MACHINE: &str = "/keep/machines/one";
/// Not where virtax's own storage server keeps its disks, for which raise-first gives leave by itself.
const STORAGE: &str = "/keep/disks";
const ORDER: &str = "/keep/cpu.json";
/// Where the monitor and the storage server listen.
const SOCKETS: &str = "/run/cpu";
/// Where the monitor puts what a machine starts from. Nothing of it outlives the server's Linux.
const ASSETS: &str = "/run/cpu/assets";
/// What virtax's module says a crash would write down now.
const KEPT: &str = "/sys/module/virtax_host/parameters/crash_kept";

/// What the second Linux has to know beside the machine itself.
#[derive(Debug, Serialize, Deserialize)]
struct Setting {
    network: Network,
    /// The disk of the server that the machine's disk lies on.
    disk: PathBuf,
    /// For how long the second Linux runs the machine.
    seconds: u64,
    /// What the second Linux does wrong on purpose.
    plant: Plant,
    /// Whether the machine has a page of numbers (guest.c). The one of odd/odd.c has none.
    counts: bool,
}

/// The faults of the controls. Each one changes what was read of the machine before it goes on.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
enum Plant {
    Nothing,
    /// The last processor's own timer is not set again.
    Timer,
    /// The vector registers of a processor that runs a program have nothing in them.
    Registers,
    /// The machine's time stands still for the pause, as after a save.
    Clock,
    /// Nothing says that KVM was taking an interrupt from waiting to its processor.
    Notes,
    /// The server's processor that panicked saved nothing of the vector registers that it had of the machine's.
    Panicked,
    /// One bit of every register is another one. Only a machine without a Linux says so of each (odd/odd.c).
    Odd,
}

/// Where the selector of the code segment stands in what KVM says of a processor (kvm_sregs).
const CS: usize = 12;

/// The time at which a processor's own timer rings next, and nothing when it is 0 (IA32_TSC_DEADLINE).
const DEADLINE: u32 = 0x6e0;

/// Where a processor's interrupt controller has the interrupts in service, those that wait, and its timer's own.
const IN_SERVICE: usize = 0x100;
const WAITING: usize = 0x200;
const TIMER: usize = 0x320;

/// The place in its registers of the time that a processor's timer is set to.
fn timer(processor: &saved::Processor) -> Option<usize> {
    processor.msrs.iter().position(|msr| msr.index == DEADLINE && msr.data != 0)
}

/// Whether this row of the interrupt controller has the interrupt.
fn has(processor: &saved::Processor, row: usize, interrupt: u8) -> bool {
    let (at, bit) = (usize::from(interrupt / 32) * 16 + usize::from(interrupt % 32 / 8), interrupt % 8);
    processor.lapic.get(row + at).is_some_and(|byte| byte >> bit & 1 == 1)
}

/// The interrupt of a processor's timer.
fn own(processor: &saved::Processor) -> Option<u8> {
    processor.lapic.get(TIMER).copied()
}

/// Whether the guest gets its timer's interrupt whatever the timer is set to. It sets the timer again then.
fn rings(processor: &saved::Processor) -> bool {
    // kvm_vcpu_events: the interrupt that is handed over begins at its 9th byte with whether there is one, and its number.
    let handed = processor.events.get(8..10).filter(|handed| handed[0] != 0).map(|handed| handed[1]);
    own(processor)
        .is_some_and(|own| has(processor, WAITING, own) || has(processor, IN_SERVICE, own) || handed == Some(own))
}

/// Whether the guest misses an interrupt whose note is gone. One of its timer comes again by itself when the timer is
/// set already to its next time, unless the lost one stays in service for ever.
fn misses(processor: &saved::Processor, interrupt: u32) -> bool {
    let own = own(processor).filter(|own| u32::from(*own) == interrupt);
    own.is_none_or(|own| timer(processor).is_none() || has(processor, IN_SERVICE, own))
}

/// What a record has no more: a processor of the machine, with an interrupt of its or the server's processor it ran on.
type Dropped = Vec<(usize, u32)>;

impl Plant {
    fn named(name: &str) -> Option<Self> {
        Some(match name {
            "-" => Self::Nothing,
            "timer" => Self::Timer,
            "registers" => Self::Registers,
            "clock" => Self::Clock,
            "notes" => Self::Notes,
            "panicked" => Self::Panicked,
            "odd" => Self::Odd,
            _ => return None,
        })
    }

    /// The record, before it is read, and what is not in it any more: each processor and interrupt whose note is gone, or
    /// the processor whose registers are, with the server's that had them.
    fn forget(self, room: &[u8]) -> Result<(Vec<u8>, Dropped), String> {
        let mut record = room.get(..record::size(room)?).ok_or("the record is larger than its room")?.to_vec();
        let mut dropped = Vec::new();
        if self == Self::Notes {
            let head = Record::any(&record)?.head;
            for number in 0..head.processors_count as usize {
                let at = head.processors as usize + number * head.processor_size as usize;
                let long = |field: usize| u64::from_le_bytes(record[at + field..][..8].try_into().expect("8 bytes"));
                let taken_in = long(offset_of!(record::Processor, taken_in));
                // A note of an entry before the last one is not read, and a place of no processor has none.
                if taken_in != 0 && taken_in == long(offset_of!(record::Processor, entries)) {
                    dropped.push((number, long(offset_of!(record::Processor, taken)) as u32));
                }
                record[at + offset_of!(record::Processor, taken_in)..][..8].fill(0);
            }
        }
        if self == Self::Panicked {
            let whole = Record::any(&record)?;
            let (head, crashed) = (&whole.head, whole.head.crashed);
            let had = whole.host(crashed).map(|host| host.processor).filter(|number| *number != record::NOBODY);
            let at = head.hosts as usize + crashed as usize * head.host_size as usize;
            if let Some(number) = had {
                // As it is before the first crash: the server's Linux gives this room out empty.
                record[at + offset_of!(record::Host, xsave)..at + size_of::<record::Host>()].fill(0);
                dropped.push((number as usize, crashed));
            }
        }
        Ok((record, dropped))
    }

    fn change(self, state: &mut saved::State, dropped: &[(usize, u32)]) {
        // In the machine's kernel the registers may be of another program by now than of the one that looks at them.
        let in_a_program = |processor: &saved::Processor| processor.sregs.get(CS).is_some_and(|cs| cs & 3 == 3);
        let (Some(last), Some(chips)) = (state.processors.last_mut(), state.chips.as_mut()) else { return };
        match self {
            Self::Nothing => return,
            Self::Notes => {
                let missed = |&&(number, interrupt): &&(usize, u32)| {
                    state.processors.get(number).is_some_and(|processor| misses(processor, interrupt))
                };
                let name = |&(number, interrupt): &(usize, u32)| format!("interrupt {interrupt} of processor {number}");
                let missed: Vec<_> = dropped.iter().filter(missed).map(name).collect();
                let all: Vec<_> = dropped.iter().map(name).collect();
                if missed.is_empty() {
                    return println!("round: no note is gone that the machine misses {all:?}, so nothing is planted");
                }
                return println!("round: planted by this test: {self:?}, without the note of {}", missed.join(" and "));
            }
            // One that has just rung has nothing that could be left out: its interrupt waits already.
            Self::Timer => {
                let Some(set) = timer(last) else {
                    return println!("round: the last processor's timer was not set, so nothing is planted");
                };
                if rings(last) {
                    return println!("round: the last processor's timer had rung as well, so nothing is planted");
                }
                last.msrs.remove(set);
            }
            Self::Panicked => {
                let Some((number, _)) = dropped.first() else {
                    return println!("round: the one that panicked was at work on nothing, so nothing is planted");
                };
                if !state.processors.get(*number).is_some_and(in_a_program) {
                    return println!("round: planted by this test: {self:?}, while the machine's kernel ran");
                }
            }
            // The old registers from their 160th byte on, and what the header says of the others.
            Self::Registers => {
                let Some(processor) = state.processors.iter_mut().rev().find(|one| in_a_program(one)) else {
                    return println!("round: no processor of the machine was in a program, so nothing is planted");
                };
                processor.xsave[160..416].fill(0);
                processor.xsave[512..520].copy_from_slice(&3u64.to_le_bytes());
            }
            Self::Clock => chips.crashed_at = 0,
            Self::Odd => state.processors.iter_mut().for_each(odd::change),
        }
        println!("round: planted by this test: {self:?}");
    }
}

/// Which processor of the machine the server's processor that panicked was at work on, and where its registers were.
#[derive(Debug, PartialEq, Eq, Serialize)]
struct Panicked {
    on: u32,
    processor: u32,
    registers: &'static str,
}

fn panicked(record: &Record<'_>) -> Result<Option<Panicked>, String> {
    let on = record.head.crashed;
    let Some(host) = record.host(on) else { return Ok(None) };
    let mut all = record.machines().flat_map(|(machine, _)| record.processors(machine));
    let Some((at, entry)) = all.find(|(at, entry)| entry.host == on && host.processor == *at) else { return Ok(None) };
    let copy = Object { names: &record.names, bytes: record.bytes(at, &entry, record::FPSTATE)? };
    // KVM's own copy says so in its header as long as nothing else has needed the registers (raise/state/src/xsave.rs).
    let loaded = copy.get(names::FPSTATE_LOADED) & record::LOADED != 0;
    let registers = if loaded { "saved as it panicked" } else { "in memory" };
    Ok(Some(Panicked { on, processor: entry.id, registers }))
}

const USAGE: &str = "cpu-round start <machine's address> <port> <disk> <processors, as 2 or 2of4> <MiB> \
                     <busy: 0 or 1> <seconds after> <- or a fault, or plain> [<word for its kernel>]\n\
                     cpu-round listen <folder of virtax's monitors> <seconds>";

#[tokio::main]
async fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let next = Path::new(words[0]).ends_with("next");
    let done = match words[1..] {
        [] if next => second().await,
        ["listen", sockets, seconds] => match seconds.parse() {
            Ok(seconds) => monitor::overhear(Path::new(sockets), Duration::from_secs(seconds)).await,
            Err(_) => Err(USAGE.into()),
        },
        ["start", address, port, disk, processors, memory, busy, seconds, plant, ref words @ ..] => {
            let plant = (Plant::named(plant).map(Some)).or((plant == "plain").then_some(None));
            let (on, most) = processors.split_once("of").unwrap_or((processors, processors));
            let processors = on.parse().and_then(|on| most.parse().map(|most| (on, most)));
            match (processors, memory.parse::<u64>(), seconds.parse(), plant) {
                (Ok(processors), Ok(memory), Ok(seconds), Some(plant)) => {
                    let after = plant.map(|plant| (seconds, plant));
                    let words = format!("{} -- {port} {busy}", words.join(" "));
                    start(address, &words, disk, processors, memory << 20, after).await
                }
                _ => Err(USAGE.into()),
            }
        }
        _ => Err(USAGE.into()),
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(why) => {
            println!("round: FAILED {why}");
            ExitCode::FAILURE
        }
    }
}

fn write(path: impl AsRef<Path>, text: impl AsRef<[u8]>) -> Result<(), String> {
    let path = path.as_ref();
    let failed = |error: std::io::Error| format!("{}: {error}", path.display());
    fs::create_dir_all(path.parent().expect("a file in a folder")).map_err(failed)?;
    let mut file = File::create(path).map_err(failed)?;
    file.write_all(text.as_ref()).and_then(|()| file.sync_all()).map_err(failed)
}

async fn start(
    address: &str,
    words: &str,
    disk: &str,
    (processors, most): (u32, u32),
    memory: u64,
    after: Option<(u64, Plant)>,
) -> Result<(), String> {
    let programs = std::env::current_exe().map_err(|error| error.to_string())?;
    let programs = programs.parent().expect("a folder").to_owned();
    let odd = words.split(' ').any(|word| word.starts_with(odd::WORD));
    let network = Network::find(address)?;
    network.up(true)?;
    let sockets = Path::new(SOCKETS);
    let mut server = storage::start(&programs, Path::new(STORAGE), sockets, Path::new(disk), None).await?;
    let mut monitor = Monitor::start(&programs, sockets, Path::new(ASSETS), "").await?;
    let keeps = after.is_some();
    if let Some((seconds, plant)) = after {
        let setting = Setting { network, disk: disk.into(), seconds, plant, counts: !odd };
        write(ORDER, serde_json::to_vec(&setting).expect("plain values"))?;
        monitor.keep(Path::new(MACHINE), None).await?;
    }

    let root = sockets.join("root");
    let guest = fs::read(programs.join("guest")).map_err(|error| format!("guest: {error}"))?;
    write(root.join("init/root"), guest)?;
    let program = File::open(root.join("init/root")).map_err(|error| error.to_string())?;
    let runs = std::os::unix::fs::PermissionsExt::from_mode(0o755);
    program.set_permissions(runs).map_err(|error| error.to_string())?;
    for folder in ["services", "proc", "sys"] {
        fs::create_dir_all(root.join(folder)).map_err(|error| error.to_string())?;
    }
    let far = address.rsplit_once('.').expect("an address").0.to_owned() + ".1";
    let command_line = format!(
        "console=ttyS0 panic=-1 root=/dev/pmem0 rootfstype=erofs rootflags=dax ro init=/init/root \
         ip={address}::{far}:255.255.255.0::eth0:off {words}"
    );
    let take = TakeRequest {
        machine: Some(machine::Machine {
            id: "one".into(),
            cpus: processors,
            memory,
            most: Some(machine::Most { cpus: most, memory }),
            blocks: vec![machine::Block { name: storage::DISK.into(), volume: storage::DISK.into() }],
            boot: Some(machine::Boot { by: machine::boot::By::Kernel.into(), block: storage::DISK.into() }),
            nets: vec![machine::Net { name: "eth0".into(), address: address.into() }],
        }),
        fittings: Some(Fittings {
            boot: Some(fittings::Boot::Kernel(KernelBoot {
                kernel: programs.join(if odd { odd::FILE } else { "guest-kernel" }).display().to_string(),
                command_line,
                initramfs: None,
            })),
            taps: vec![Tap { net: "eth0".into(), tap: TAP.into(), largest: None }],
            assets: Some(Assets { from: vec![root.display().to_string()] }),
            ..Default::default()
        }),
    };
    monitor.orders.take(take).await.map_err(|status| said(&status))?;
    monitor.orders.start(StartRequest::default()).await.map_err(|status| said(&status))?;

    match keeps {
        true => protected(&mut monitor, most).await?,
        false => println!("round: a plain machine, nothing of it is kept"),
    }
    loop {
        if let Some(status) = monitor.running.exited().or_else(|| server.exited()) {
            return Err(format!("the monitor or the storage server ended: {status}"));
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
}

/// The monitor runs its machine also when nothing would be left of it after a crash, and offers it to the module again
/// until it is taken. So it is asked, and the module too.
async fn protected(monitor: &mut Monitor, processors: u32) -> Result<(), String> {
    let since = Instant::now();
    let said = loop {
        let said = monitor.protection().await?;
        if said.since != 0 {
            break said;
        }
        if since.elapsed() > Duration::from_secs(20) {
            return Err(format!("the machine is not protected: {}", said.lacks.join("; ")));
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    };
    let kept = load(Path::new(MACHINE), After::Panic).map_err(|why| format!("the machine is not protected: {why}"))?;
    let listed = fs::read_to_string(KEPT).map_err(|error| format!("{KEPT}: {error}"))?;
    let wanted = format!("{:#x} {processors}\n", kept.crash);
    if kept.crash == 0 || listed != wanted || (said.processors, said.written) != (processors, processors) {
        return Err(format!("the module lists {listed:?} for a crash, and not {wanted:?}; the monitor says {said:?}"));
    }
    println!("round: the monitor says {said:?}");
    println!("round: kept {}", wanted.trim());
    Ok(())
}

/// Loads a module; one that is there already is fine.
fn module(name: &str, words: &str) -> Result<(), String> {
    let failed = |error: std::io::Error| format!("{name}: {error}");
    let words = CString::new(words).map_err(|error| failed(error.into()))?;
    let file = File::open(Path::new("/cpu").join(name)).map_err(failed)?;
    // SAFETY: an open file and a text that ends.
    if unsafe { libc::syscall(libc::SYS_finit_module, file.as_raw_fd(), words.as_ptr(), 0) } != 0 {
        let error = std::io::Error::last_os_error();
        if error.raw_os_error() != Some(libc::EEXIST) {
            return Err(failed(error));
        }
    }
    Ok(())
}

/// Loads the drivers that the server's disk needs, in their order.
fn drivers() -> Result<(), String> {
    let names = fs::read_to_string("/cpu/modules").map_err(|error| format!("/cpu/modules: {error}"))?;
    names.lines().try_for_each(|name| module(name, ""))
}

fn there(path: &Path) -> Result<(), String> {
    let since = Instant::now();
    while !path.exists() {
        if since.elapsed() > Duration::from_secs(10) {
            return Err(format!("{} does not appear", path.display()));
        }
        std::thread::sleep(Duration::from_millis(1));
    }
    Ok(())
}

/// Says when each step was done, in milliseconds since this program began.
struct Steps(Instant);

impl Steps {
    fn done(&self, what: &str) {
        println!("round: {:>5} ms {what}", self.0.elapsed().as_millis());
    }
}

async fn second() -> Result<(), String> {
    let steps = Steps(Instant::now());
    let setting = fs::read(ORDER).map_err(|error| format!("{ORDER}: {error}"))?;
    let setting: Setting = serde_json::from_slice(&setting).map_err(|error| format!("{ORDER}: {error}"))?;
    drivers()?;
    setting.network.up(false)?;
    steps.done("network");

    let line = fs::read_to_string("/proc/cmdline").map_err(|error| error.to_string())?;
    let order = Order::read(&line)?;
    // raise-first has loaded virtax's module, which writes over the crash path's room, and has copied that before.
    let room = Room::open(Path::new(host::ROOM))?;
    let (room, dropped) = setting.plant.forget(&room)?;
    let record = Record::read(&room, order.number)?;
    if let Some(panicked) = panicked(&record)? {
        println!("round: panicked {}", serde_json::to_string(&panicked).expect("plain values"));
    }
    println!("round: stopped {}", serde_json::to_string(&stopped(&record)).expect("plain values"));
    let directory = Path::new(MACHINE);
    let kept = load(directory, After::Panic).map_err(|why| format!("refused: {why}"))?;
    let left = state::machine(&record, kept.crash).map_err(|why| format!("refused: {why}"))?;
    for note in &left.notes {
        println!("round: note {note}");
    }
    steps.done("record");
    if setting.counts {
        let numbers = numbers::read(&directory.join("memory"))?;
        println!("round: stop {}", serde_json::to_string(&numbers).expect("plain values"));
        steps.done("numbers");
    }

    // The reader has virtax's messages from the same file.
    let mut state = kept.state;
    let read = saved::State::decode(&left.state.encode_to_vec()[..]).map_err(|error| error.to_string())?;
    whole::complete(&mut state, read)?;
    setting.plant.change(&mut state, &dropped);
    let exits: Vec<_> = left.exits.into_iter().map(exit).collect();
    let short = exits.iter().map(|exit| [exit.reason, exit.open.into(), exit.inside.into()]).collect::<Vec<_>>();
    println!("round: exits {short:?}");

    let (programs, sockets) = (Path::new("/cpu"), Path::new(SOCKETS));
    there(&setting.disk)?;
    let _server = storage::start(programs, Path::new(STORAGE), sockets, &setting.disk, Some(&order.boot)).await?;
    steps.done("storage");
    let mut monitor = Monitor::start(programs, sockets, Path::new(ASSETS), "").await?;
    monitor.keep(directory, Some(kept::ComeBack { exits, run: kept.run })).await?;
    monitor.orders.prepare(kept.prepare).await.map_err(|status| said(&status))?;
    steps.done("prepared");
    let restore = RestoreRequest { state: virtax_vmm::saved::encode(&state), paused: Some(kept.paused) };
    monitor.orders.restore(restore).await.map_err(|status| said(&status))?;
    steps.done("went on");
    tokio::time::sleep(Duration::from_secs(setting.seconds)).await;
    // They count when no line of the machine comes through any more.
    match numbers::read(&directory.join("memory")) {
        _ if !setting.counts => {}
        Ok(numbers) => println!("round: end {}", serde_json::to_string(&numbers).expect("plain values")),
        Err(why) => println!("round: no numbers at the end: {why}"),
    }
    match monitor.running.exited() {
        Some(status) => println!("round: the monitor ended: {status}"),
        None => steps.done("still runs"),
    }
    trouble();
    Ok(())
}

/// Of each processor of the server that wrote its registers down, but for the one that crashed: its number, which of the
/// machine's it was, and how many ns before the copying began it had stopped.
fn stopped(record: &Record<'_>) -> Vec<(u32, Option<u32>, i64)> {
    let head = &record.head;
    (0..head.hosts_count)
        .filter(|at| *at != head.crashed)
        .filter_map(|at| Some((at, record.host(at)?)))
        .map(|(at, host)| {
            let ticks = head.counter.wrapping_sub(host.counter) as i64;
            let before = i128::from(ticks) * 1_000_000 / i128::from(head.khz.max(1));
            (at, (host.processor != record::NOBODY).then_some(host.processor), before as i64)
        })
        .collect()
}

fn exit(exit: state::Exit) -> kept::Exit {
    kept::Exit {
        processor: exit.processor,
        reason: exit.reason,
        port: exit.port,
        write: exit.write,
        place: exit.place,
        size: exit.size,
        count: exit.count,
        data: exit.data,
        part: exit.part,
        parts: exit.parts,
        open: exit.open,
        instruction: exit.instruction,
        inside: exit.inside,
    }
}

/// The warnings of this Linux, which does not show them on its console.
fn trouble() {
    let Ok(mut log) = File::options().read(true).custom_flags(libc::O_NONBLOCK).open("/dev/kmsg") else { return };
    let mut line = [0; 8192];
    while let Ok(bytes) = log.read(&mut line) {
        let text = String::from_utf8_lossy(&line[..bytes]);
        let level = text.split(',').next().and_then(|level| level.parse::<u32>().ok()).unwrap_or(0) & 7;
        if level <= 4 {
            let text = text.split_once(';').map_or(&*text, |(_, text)| text);
            println!("round: kernel <{level}> {}", text.lines().next().unwrap_or_default());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A processor whose timer has interrupt 236 and is set to this time, with these bits of its interrupt controller.
    fn processor(set: u64, rows: &[(usize, u8)]) -> saved::Processor {
        let mut lapic = vec![0; 1024];
        lapic[TIMER] = 236;
        for (row, interrupt) in rows {
            // As KVM_LAPIC_REG_SIZE and VEC_POS of the kernel: 32 interrupts in each row of 16 bytes.
            lapic[row + usize::from(interrupt >> 5) * 16 + usize::from(interrupt & 31) / 8] |= 1 << (interrupt & 7);
        }
        let msrs = vec![saved::Msr { index: DEADLINE, data: set }];
        saved::Processor { lapic, msrs, events: vec![0; 64], ..Default::default() }
    }

    #[test]
    fn a_lost_interrupt_of_the_timer_is_missed_unless_the_timer_is_set_again() {
        assert!(misses(&processor(0, &[]), 236));
        assert!(!misses(&processor(7, &[]), 236));
        // What stays in service for ever lets no other one of its kind through.
        assert!(misses(&processor(7, &[(IN_SERVICE, 236)]), 236));
        assert!(misses(&processor(7, &[(IN_SERVICE, 235)]), 35));
    }

    #[test]
    fn a_timer_rings_when_its_interrupt_waits_or_is_in_service_or_handed_over() {
        assert!(!rings(&processor(7, &[(WAITING, 235), (IN_SERVICE, 237)])));
        assert!(rings(&processor(7, &[(WAITING, 236)])));
        assert!(rings(&processor(7, &[(IN_SERVICE, 236)])));
        let mut handed = processor(7, &[]);
        handed.events[9] = 236;
        assert!(!rings(&handed));
        handed.events[8] = 1;
        assert!(rings(&handed));
    }
}
