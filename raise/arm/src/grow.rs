//! In the second Linux: it takes the dead one's memory for itself, and has the next second Linux loaded into a piece of
//! it. A crash after that ends as the first one did: the machines go on.
//!
//! The order counts. The place for the next one comes before anything else, because nothing else may take it. Loading
//! needs memory, so as much as that takes comes next. Only then the rest: each block is a moment in which the kernel
//! writes its list for the next second Linux anew, and in that moment nothing would start it.

use std::fs::{self, DirBuilder, File};
use std::io;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::path::Path;
use std::process::Command;
use std::time::Instant;

use raise_dead::{Dead, Vmcore, beginning, give_away, words};
use raise_first::counted::Places;
use raise_first::grow::{self, Block, Door, Known, Online, Plan, Span, Use};
use raise_first::{devices, holders, iommu};
use serde::{Deserialize, Serialize};

use crate::kernel::{Memory, Types, address, addresses, build};
use crate::line::Areas;
use crate::{AREAS, load, say};

/// What became of it, for whoever asks later.
const RECORD: &str = "/run/raise/grow.json";
/// What was left since the server started. Each load takes it along into the image of the next Linux, whose first program
/// puts it there again.
pub const LEFT: &str = "/run/raise/left.json";
/// Where the Linux before this one has what is asked of it here, and the beginning of its code. The first program puts it
/// there out of its image.
pub const BEFORE: &str = "/run/raise/before";
const BEFORE_NAMES: [&str; 5] =
    ["_stext", "num_poisoned_pages", "mce_panicked", "saved_command_line_len", "saved_command_line"];
const MEMORY: &str = "/proc/meminfo";
const CPUINFO: &str = "/proc/cpuinfo";
const PROCESSORS: &str = "/sys/devices/system/cpu";
/// By its full name: this runs before the server's own system has set a path.
const MODPROBE: &str = "/usr/sbin/modprobe";
/// Why it did not end well, for `raise loaded`. It stays until something else is loaded.
pub const WRONG: &str = "/run/raise/unready/grow";
/// There from the first byte on until all is done. Each block is a moment in which nothing would start the second
/// Linux, so the server does not call itself protected before that, although most crashes would end well.
const BUSY: &str = "/run/raise/growing";
const LOCK: &str = "/run/raise/grow.lock";
/// The owner's word: with `off` in it nothing of this is done. It lies on the server's own drive, so it holds also after a
/// loss of power, and for each Linux that wakes after a crash.
const SWITCH: &str = "/etc/raise/grow";

/// Set only in a control of tests/rounds: the server crashes at the step that is named there.
const CRASH_AT: Option<&str> = if cfg!(feature = "control-crash-at") { Some("RAISE_CRASH_AT") } else { None };

/// Set only in another control: what devices still use is taken as well.
const TAKE_USED: bool = cfg!(feature = "control-take-used");

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Step {
    /// looked: what may be taken is known. marked: the dead Linux is not read any more. place: the next one has its
    /// place. enough: there is the memory that loading needs. loaded, memory: all is there. checked: and nothing is wrong.
    pub what: String,
    /// Since the start of this work.
    pub micros: u64,
}

/// Memory of the server that nobody gets until it is restarted.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Left {
    pub at: u64,
    pub bytes: u64,
    pub why: String,
    /// The boot id of the Linux that left it. None after that one knows that it was there.
    pub by: String,
    /// Pieces of it that nothing is in, address and bytes: a later Linux can take them with the rest of their block, or
    /// have a low part there.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub free: Vec<(u64, u64)>,
}

/// This Linux after it.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Grown {
    pub cpus: usize,
    pub memory_kb: u64,
    pub micros: u64,
    /// Before it.
    pub from_kb: u64,
    /// What the dead Linux had, without the place that this one woke in.
    pub dead_kb: u64,
    /// The place of the next second Linux: address and bytes. None when there is no room for one.
    pub place: Option<(u64, u64)>,
    pub low: Option<(u64, u64)>,
    /// Pages that nobody gets although their block was taken, in bytes, and how many pieces they are.
    pub holes: (u64, usize),
    /// What was left as a whole, by this Linux and by those before it.
    pub left: Vec<Left>,
    pub steps: Vec<Step>,
    /// Why something is missing: memory that did not come, or that no second Linux is loaded.
    pub reasons: Vec<String>,
}

/// What is known of the steps while they are made.
struct Way {
    begun: Instant,
    steps: Vec<Step>,
}

impl Way {
    fn done(&mut self, what: &str) {
        let micros = u64::try_from(self.begun.elapsed().as_micros()).unwrap_or(u64::MAX);
        self.steps.push(Step { what: what.into(), micros });
        crash(what);
    }
}

/// Only in a control: this Linux dies here.
fn crash(at: &str) {
    if CRASH_AT.and_then(std::env::var_os).is_some_and(|step| step == at) {
        say(&format!("CONTROL BUILD: a crash is planted after the step \"{at}\""));
        // ignored: when it fails nothing says that this crash was planted, and the test sees that
        let _ = fs::write("/dev/kmsg", format!("planted by a test: after the step {at}\n"));
        // ignored: when it fails this Linux lives, and the test sees that
        let _ = fs::write("/proc/sysrq-trigger", "c");
    }
}

fn kilobytes(name: &str) -> Result<u64, String> {
    let text = fs::read_to_string(MEMORY).map_err(|error| format!("{MEMORY}: {error}"))?;
    let line = text.lines().find_map(|line| line.strip_prefix(name)?.strip_prefix(':'));
    let number = line.and_then(|line| line.trim().strip_suffix("kB")?.trim().parse().ok());
    number.ok_or(format!("{MEMORY} does not say {name}"))
}

/// What may be taken. Everything that is read of the dead Linux is read here, and nothing of it afterwards.
fn look(spare: &[Span]) -> Result<(Plan, u64), Vec<String>> {
    let list = fs::read_to_string(devices::CARDS).map_err(|error| vec![format!("{}: {error}", devices::CARDS)])?;
    let cards = devices::forget(Path::new(devices::PCI), &list, driver);
    for card in &cards.said {
        say(card);
    }
    let mut reasons = cards.reasons;
    match processors() {
        Ok(more) => reasons.extend(more),
        Err(reason) => reasons.push(reason),
    }
    let plan = || -> Result<(Plan, u64), String> {
        let text = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
        let (dead, told) = Vmcore::open()?;
        let list = before(&dead, &told)?;
        let used = if TAKE_USED { Vec::new() } else { iommu::areas(&dead)? };
        let memory: Vec<Span> = dead.memory().map(|(at, bytes)| Span { at, bytes }).collect();
        let (size, own) = grow::blocks(Path::new(grow::BLOCKS))?;
        let areas = text(AREAS)?;
        let second = areas.lines().find_map(|line| line.strip_prefix("SECOND_MIB=")?.parse::<u64>().ok());
        let areas = Areas::read(&areas)?;
        let kept: Vec<Span> =
            areas.region.iter().chain([&areas.keep]).map(|(at, bytes)| Span { at: *at, bytes: *bytes }).collect();
        let plan = grow::plan(&Known {
            size,
            own: &own,
            dead: &memory,
            named: &grow::named(&text("/proc/iomem")?)?,
            kept: &kept,
            used: &used,
            spare,
            list,
            second: second.unwrap_or(0) << 20,
        })?;
        // The list of areas is only right when nobody wrote there meanwhile.
        dead.is_untouched()?;
        let end = plan.blocks.iter().map(|block| block.at + plan.size).max().unwrap_or(0);
        let narrow = devices::narrow(Path::new(devices::PCI), end)?;
        if !narrow.is_empty() && !copies()? {
            return Err(format!("{}, and this kernel copies nothing for it from above that", narrow.join(", ")));
        }
        Ok((plan, memory.iter().map(|span| span.bytes).sum()))
    };
    match plan() {
        Ok(plan) if reasons.is_empty() => Ok(plan),
        Ok(_) => Err(reasons),
        Err(reason) => {
            reasons.push(reason);
            Err(reasons)
        }
    }
}

/// Has the kernel load the driver of a card of this kind.
fn driver(kind: &str) -> Result<(), String> {
    let done = Command::new(MODPROBE).args(["--", kind]).output().map_err(|error| format!("{MODPROBE}: {error}"))?;
    if done.status.success() { Ok(()) } else { Err(String::from_utf8_lossy(&done.stderr).trim().replace('\n', " ")) }
}

/// Why its processors, or the firmware behind them, may still use the dead Linux' memory.
fn processors() -> Result<Vec<String>, String> {
    let mut all = holders::hold(&fs::read_to_string(CPUINFO).map_err(|error| format!("{CPUINFO}: {error}"))?)?;
    all.extend(holders::asleep(Path::new(PROCESSORS), |switch| fs::write(switch, "1"))?);
    Ok(all)
}

/// Where the dead Linux had found the list of the memory before it, when it was a second one too. It is an error when the
/// hardware had found a part of its memory broken: which one is not read here, so nothing is taken then. A page that kills
/// Linux is marked but not counted (mce_panic in arch/x86/kernel/cpu/mce/core.c), and firmware that reports one only
/// writes into the log.
fn before(memory: &Vmcore, told: &str) -> Result<Option<u64>, String> {
    let places = places(Path::new(BEFORE), told)?;
    let [begins, poisoned, checks, long, line_at] = places.at;
    let dead = Dead::new(memory, told, &places.build, begins)?;
    if let Some(broken) = broken(dead.u64(poisoned)?, dead.u32(checks)?, words::hardware(&words::last()?)) {
        return Err(broken);
    }
    let long = dead.u32(long)? as usize;
    // With what a boot configuration adds it can be longer than the 2048 bytes that the loader gives.
    if long > 1 << 16 {
        return Err(format!("the dead Linux' command line cannot have {long} bytes"));
    }
    let mut line = vec![0; long];
    dead.read(dead.u64(line_at)?, &mut line)?;
    Ok(list(&String::from_utf8_lossy(&line)))
}

/// Where the Linux before this one has them. It wrote that down itself when it loaded this one, as it can have been of
/// another build (`raise patch`). An older raise wrote none, and then it was of this one.
fn places(file: &Path, told: &str) -> Result<Places<{ BEFORE_NAMES.len() }>, String> {
    match fs::read_to_string(file) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => {
            let here = before_places()?;
            let begins = beginning(told)?;
            Ok(Places { at: here.at.map(|at| at.wrapping_sub(here.at[0]).wrapping_add(begins)), ..here })
        }
        text => Places::read(&text.map_err(|error| format!("{}: {error}", file.display()))?, BEFORE_NAMES),
    }
}

/// The same of this Linux, for the one after it.
pub fn before_places() -> Result<Places<{ BEFORE_NAMES.len() }>, String> {
    Ok(Places { build: build()?, at: addresses(BEFORE_NAMES)? })
}

/// Where a Linux with this command line had found the list of the memory before it. The kernel's own word for it
/// (`elfcorehdr_addr`) says nothing any more once that list was read (vmcore_init in fs/proc/vmcore.c).
fn list(line: &str) -> Option<u64> {
    let mut words = line.split_ascii_whitespace().take_while(|word| *word != "--");
    let at = words.find_map(|word| word.strip_prefix("elfcorehdr=0x"))?;
    u64::from_str_radix(at, 16).ok()
}

/// Why a part of the dead Linux' memory may be broken: the pages that it kept away from, how many of its processors died
/// of a machine check, and what the hardware had reported last.
fn broken(pages: u64, checks: u32, reported: Option<&str>) -> Option<String> {
    let what = match (pages, checks, reported) {
        (0, 0, None) => return None,
        (0, 0, Some(line)) => format!("the hardware of the dead Linux had reported an error ({line})"),
        (0, _, _) => "the dead Linux died of a machine check".into(),
        _ => format!("{pages} pages of the dead Linux' memory were broken"),
    };
    Some(format!("{what}, and which memory is broken is not known here"))
}

/// Whether the kernel has memory low enough to copy the data of a card there that reaches no further.
fn copies() -> Result<bool, String> {
    let slabs = Types::open()?.offset("io_tlb_mem", "nslabs")? as u64;
    Ok(Memory::open()?.long(address("io_tlb_default_mem")? + slabs)? != 0)
}

/// Why nothing is loaded in a Linux that woke up after a crash. `file` is `WRONG`.
pub fn missing(file: &Path, busy: Option<String>) -> Vec<String> {
    let reasons = busy.map_or_else(|| crate::unready(file), |busy| vec![busy]);
    if !reasons.is_empty() {
        return reasons;
    }
    vec![
        "this Linux is the second one, awake since a crash, and none waits behind it: raise grow makes a place for \
         one, or says why not"
            .into(),
    ]
}

/// Why nothing is to be done here, when its owner has said so. Without a word it is done.
fn switched_off(file: &Path) -> Option<String> {
    let why = match fs::read_to_string(file) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return None,
        Err(error) => format!("{}: {error}", file.display()),
        Ok(text) => match text.trim() {
            "on" => return None,
            "off" => format!("{} says off", file.display()),
            // It can be an off with a mistake in it.
            other => format!("{} says {other:?}, and only on and off mean something there", file.display()),
        },
    };
    Some(format!(
        "raise grow is switched off here ({why}), so this Linux keeps the little memory that it woke with, and only a \
         restart of the server brings back the rest and the second Linux"
    ))
}

/// Writes down why it did not end well, a line for each reason.
fn write_down(file: &Path, reasons: &[String]) -> Result<(), String> {
    let lines: String = reasons.iter().map(|reason| reason.replace('\n', " ") + "\n").collect();
    load::write(file, lines.as_bytes()).map_err(|error| format!("{}: {error}", file.display()))
}

/// It ended early, and nothing goes on with it. So the reasons are what is said from now on, and no longer that it runs.
fn broke_off(file: &Path, busy: &Path, mut reasons: Vec<String>) -> Vec<String> {
    let over = write_down(file, &reasons).and_then(|()| match fs::remove_file(busy) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => Err(format!("{}: {error}", busy.display())),
        _ => Ok(()),
    });
    reasons.extend(over.err());
    reasons
}

/// Takes a file away that need not be there. `WRONG`: what was wrong with the place, the memory or the list of it does not
/// count for what `raise arm` loaded after that.
pub fn replaced(file: &Path) -> Result<(), String> {
    match fs::remove_file(file) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => Err(format!("{}: {error}", file.display())),
        _ => Ok(()),
    }
}

/// What became of it in this Linux, when it was done.
pub fn recorded() -> Option<Grown> {
    read(Path::new(RECORD))
}

fn read(file: &Path) -> Option<Grown> {
    fs::read(file).ok().and_then(|text| serde_json::from_slice(&text).ok())
}

/// The same for `raise grow`, which nobody else runs now. A program that ended after it had written this down and before it
/// said that it is not busy any more would leave this Linux unprotected until it is restarted.
fn done(file: &Path, busy: &Path) -> Result<Option<Grown>, String> {
    let grown = read(file);
    if grown.is_some() {
        replaced(busy)?;
    }
    Ok(grown)
}

/// Why this Linux is not protected yet, while this work runs or when its program was killed.
pub fn busy() -> Option<String> {
    Path::new(BUSY).exists().then(|| "this Linux has not got all of the dead one's memory yet".into())
}

/// What the Linuxes before this one left. This one may have begun before, and that counts no more.
fn earlier(file: &Path, by: &str) -> Result<Vec<Left>, String> {
    let failed = |error: &dyn std::fmt::Display| format!("{}: {error}", file.display());
    let mut all: Vec<Left> = match fs::read(file) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Vec::new(),
        text => serde_json::from_slice(&text.map_err(|error| failed(&error))?).map_err(|error| failed(&error))?,
    };
    all.retain(|left| left.by != by);
    Ok(all)
}

fn spare(all: &[Left]) -> Vec<Span> {
    all.iter().flat_map(|left| &left.free).map(|(at, bytes)| Span { at: *at, bytes: *bytes }).collect()
}

/// Writes down what this Linux leaves, beside what those before it had left, `all`. Of that it takes `taken` now.
fn leave(file: &Path, by: &str, mut all: Vec<Left>, new: Vec<grow::Left>, taken: &[Span]) -> Result<Vec<Left>, String> {
    let failed = |error: &dyn std::fmt::Display| format!("{}: {error}", file.display());
    let pairs = |spans: Vec<Span>| spans.into_iter().map(|span| (span.at, span.bytes)).collect::<Vec<_>>();
    for left in &mut all {
        let free = spare(std::slice::from_ref(left));
        let bytes: u64 = grow::common(&free, taken).iter().map(|span| span.bytes).sum();
        left.bytes = left.bytes.saturating_sub(bytes);
        left.free = pairs(grow::without(&free, taken));
    }
    all.retain(|left| left.bytes > 0);
    let by = |grow::Left { at, bytes, why, free }| Left { at, bytes, why, by: by.into(), free: pairs(free) };
    all.extend(new.into_iter().map(by));
    load::write(file, &serde_json::to_vec(&all).map_err(|error| failed(&error))?).map_err(|error| failed(&error))?;
    Ok(all)
}

/// Waits until nobody else does this here. Whoever holds the file goes on alone until it is dropped, or until it dies.
pub fn alone(file: &Path) -> Result<File, String> {
    let failed = |error: io::Error| format!("{}: {error}", file.display());
    if let Some(folder) = file.parent() {
        DirBuilder::new().recursive(true).mode(0o700).create(folder).map_err(failed)?;
    }
    let held = File::options().create(true).append(true).mode(0o600).open(file).map_err(failed)?;
    held.lock().map_err(failed)?;
    Ok(held)
}

/// `raise grow`: does it with this kernel and image, which `load` loads, and says what became of it. The memory is there
/// only once, so a second call says the same again.
pub fn run(kernel: &Path, image: &Path, load: impl FnOnce() -> Result<(), Vec<String>>) -> Result<(), Vec<String>> {
    let size = |file: &Path| match fs::metadata(file) {
        Ok(found) => Ok(found.len()),
        Err(error) => Err(vec![format!("{}: {error}", file.display())]),
    };
    // A second call at the same time waits here, and finds then what the first one did.
    let _alone = alone(Path::new(LOCK)).map_err(|reason| vec![reason])?;
    let grown = if let Some(grown) = done(Path::new(RECORD), Path::new(BUSY)).map_err(|reason| vec![reason])? {
        say("it was done already since this Linux started:");
        grown
    } else if let Some(reason) = switched_off(Path::new(SWITCH)) {
        return Err(broke_off(Path::new(WRONG), Path::new(BUSY), vec![reason]));
    } else {
        // Each of the two lies there as a file, as its copy, as the kernel's copy of that and once more to be compared.
        let done = grow(5 * (size(kernel)? + size(image)?), load, || {
            load::record().map_or_else(|reason| vec![reason], |record| load::check(&record))
        });
        done.map_err(|reasons| broke_off(Path::new(WRONG), Path::new(BUSY), reasons))?
    };
    let [from, to, dead] = [grown.from_kb, grown.memory_kb, grown.dead_kb].map(|kb| kb >> 10);
    say(&format!(
        "this Linux has {to} MiB and {} processors, before it had {from} MiB; the dead one had {dead} more",
        grown.cpus
    ));
    let (bytes, pieces) = grown.holes;
    say(&format!("{pieces} pieces with {bytes} bytes stay away because they are in use"));
    let boot = load::boot().map_err(|reason| vec![reason])?;
    for left in &grown.left {
        let since = if left.by == boot { "" } else { " since an earlier crash" };
        say(&format!("{} MiB at {:#x} stay away{since}: {}", left.bytes >> 20, left.at, left.why));
    }
    for step in &grown.steps {
        say(&format!("{} ms: {}", step.micros / 1000, step.what));
    }
    if grown.reasons.is_empty() { Ok(()) } else { Err(grown.reasons) }
}

/// `needs` is how much memory `load` takes for a while; `load` puts the next second Linux into its place, and `check`
/// says what is wrong with it once the kernel has the list of all memory.
fn grow(
    needs: u64,
    load: impl FnOnce() -> Result<(), Vec<String>>,
    check: impl FnOnce() -> Vec<String>,
) -> Result<Grown, Vec<String>> {
    let one = |reason: String| vec![reason];
    let mut way = Way { begun: Instant::now(), steps: Vec::new() };
    if TAKE_USED {
        say("CONTROL BUILD: what devices still use is taken as well");
    }
    let from_kb = kilobytes("MemTotal").map_err(one)?;
    let door = Door::open(Path::new(grow::DOOR)).map_err(one)?;
    let boot = load::boot().map_err(one)?;
    let before = earlier(Path::new(LEFT), &boot).map_err(one)?;
    let (mut plan, dead) = look(&spare(&before))?;
    // Before the load, which takes it along.
    let left = leave(Path::new(LEFT), &boot, before, std::mem::take(&mut plan.left), &plan.taken()).map_err(one)?;
    way.done("looked");
    let mut reasons = Vec::new();
    let _online = Online::set(Path::new(grow::BLOCKS)).map_err(one)?;
    put(BUSY, b"").map_err(one)?;
    give_away("raise grow").map_err(one)?;
    way.done("marked");

    let placed = plan.place.clone().and_then(|place| set_aside(&door, place, plan.low));
    let mut blocks = plan.blocks.iter();
    let mut take = |enough: &dyn Fn() -> bool, reasons: &mut Vec<String>| {
        while !enough() {
            let Some(Block { at, holes }) = blocks.next() else { return };
            let piece = Span { at: *at, bytes: plan.size };
            if let Err(reason) = door.give(piece, holes, Use::Memory) {
                reasons.push(reason);
            }
        }
    };
    let mut protected = false;
    match placed {
        Err(reason) => reasons.push(reason),
        Ok(()) => {
            way.done("place");
            take(&|| kilobytes("MemAvailable").is_ok_and(|free| free << 10 >= needs), &mut reasons);
            way.done("enough");
            match load() {
                Ok(()) => {
                    protected = true;
                    way.done("loaded");
                }
                Err(more) => reasons.extend(more),
            }
        }
    }
    take(&|| false, &mut reasons);
    way.done("memory");
    if protected {
        let mut wrong = check();
        wrong.extend(forgotten(&plan));
        protected = wrong.is_empty();
        reasons.extend(wrong);
        way.done("checked");
    }

    let holes = plan.blocks.iter().flat_map(|block| &block.holes);
    let grown = Grown {
        cpus: load::running().map_err(one)?,
        memory_kb: kilobytes("MemTotal").map_err(one)?,
        micros: way.steps.last().map_or(0, |step| step.micros),
        from_kb,
        dead_kb: dead >> 10,
        place: plan.place.ok().filter(|_| protected).map(|place| (place.at, place.bytes)),
        low: plan.low.filter(|_| protected).map(|low| (low.at, low.bytes)),
        holes: (holes.clone().map(|hole| hole.bytes).sum(), holes.count()),
        left,
        steps: way.steps,
        reasons,
    };
    // Before it is not busy any more, or it would call itself protected in between.
    let wrong = Path::new(WRONG);
    if grown.reasons.is_empty() { replaced(wrong) } else { write_down(wrong, &grown.reasons) }.map_err(one)?;
    let text = serde_json::to_vec_pretty(&grown).map_err(|error| one(error.to_string()))?;
    put(RECORD, &text).map_err(one)?;
    fs::remove_file(BUSY).map_err(|error| one(format!("{BUSY}: {error}")))?;
    Ok(grown)
}

fn set_aside(door: &Door, place: Span, low: Option<Span>) -> Result<(), String> {
    door.give(place, &[], Use::Place(address("crashk_res")?))?;
    match low {
        Some(low) => door.give(low, &[], Use::Low(address("crashk_low_res")?)).map(drop),
        None => Ok(()),
    }
}

/// The kernel writes its list for the next second Linux anew with each block, unless somebody else is at it just then.
/// Memory that is not in the list could not be read or taken after a crash.
fn forgotten(plan: &Plan) -> Option<String> {
    let listed = match load::listed() {
        Ok(listed) => listed,
        Err(reason) => return Some(reason),
    };
    let there = |at: u64| listed.iter().any(|(from, bytes)| (*from..from + bytes).contains(&at));
    let missing = plan.blocks.iter().filter(|block| !there(block.at) || !there(block.at + plan.size - 1)).count();
    (missing > 0).then(|| format!("{missing} blocks of memory are not in the list for the second Linux"))
}

fn put(path: &str, bytes: &[u8]) -> Result<(), String> {
    let write = || -> std::io::Result<()> {
        if let Some(folder) = Path::new(path).parent() {
            DirBuilder::new().recursive(true).mode(0o700).create(folder)?;
        }
        let new = Path::new(path).with_extension("new");
        fs::write(&new, bytes)?;
        fs::rename(new, path)
    };
    write().map_err(|error| format!("{path}: {error}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_second_call_waits_for_the_first() {
        let file = std::env::temp_dir().join(format!("raise-lock-{}", std::process::id())).join("grow.lock");
        let first = alone(&file).expect("nobody else is there");
        let (word, said) = std::sync::mpsc::channel();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                let second = alone(&file).expect("the first one ends");
                word.send("in").expect("heard");
                drop(second);
            });
            assert!(said.recv_timeout(std::time::Duration::from_millis(300)).is_err(), "both at the same time");
            drop(first);
            assert_eq!(said.recv_timeout(std::time::Duration::from_secs(20)), Ok("in"));
        });
        fs::remove_dir_all(file.parent().expect("a folder")).expect("removed");
    }

    #[test]
    fn its_owner_can_switch_it_off() {
        let folder = std::env::temp_dir().join(format!("raise-switch-{}", std::process::id()));
        let file = folder.join("grow");
        assert_eq!(switched_off(&file), None, "without a word it is done");
        fs::create_dir_all(&folder).expect("a folder");
        let said = |word: &str| {
            fs::write(&file, word).expect("written");
            switched_off(&file)
        };
        assert_eq!(said("on\n"), None);
        assert!(said("off\n").is_some_and(|why| why.contains("grow says off), so this Linux keeps")));
        // Whoever wrote one of these wanted something, and not doing it is the side that can be repaired.
        for word in ["", "of\n", "OFF\n", "off # until Monday\n"] {
            assert!(said(word).is_some_and(|why| why.contains("only on and off mean something")), "{word:?}");
        }
        assert!(switched_off(&folder).is_some_and(|why| why.contains("directory")), "what cannot be read is no yes");
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn the_command_line_of_a_second_linux_names_the_list() {
        let second = "elfcorehdr=0x40000000 memmap=1024M$0x100000000 console=ttyS0 quiet";
        assert_eq!(list(second), Some(0x4000_0000));
        // The first Linux had none, and what stands behind the two dashes is for its first program.
        for other in ["root=UUID=1 ro quiet", "ro -- elfcorehdr=0x40000000", "elfcorehdr=0x", "elfcorehdr=1G", ""] {
            assert_eq!(list(other), None, "{other}");
        }
    }

    #[test]
    fn what_an_earlier_linux_left_keeps_its_name() {
        let folder = std::env::temp_dir().join(format!("raise-left-{}", std::process::id()));
        let file = folder.join("left.json");
        let one = |at: u64, why: &str| grow::Left { at, bytes: 9, why: why.into(), free: Vec::new() };
        let names = |left: Vec<Left>| left.into_iter().map(|left| (left.at, left.by)).collect::<Vec<_>>();
        let leave = |file: &Path, by: &str, new| leave(file, by, earlier(file, by)?, new, &[]);
        assert_eq!(
            names(leave(&file, "b", vec![one(1, "x"), one(2, "y")]).expect("a list")),
            [(1, "b".into()), (2, "b".into())]
        );
        // The next one leaves something else, and is asked twice.
        for at in [3, 4] {
            let all = leave(&file, "c", vec![one(at, "z")]).expect("a list");
            assert_eq!(names(all), [(1, "b".into()), (2, "b".into()), (at, "c".into())]);
        }
        assert_eq!(names(leave(&file, "d", Vec::new()).expect("a list")).len(), 3);
        fs::write(&file, "half").expect("written");
        assert!(leave(&file, "d", Vec::new()).expect_err("no list").contains("left.json: "));
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn a_program_that_ends_between_its_last_two_steps_leaves_no_server_unprotected() {
        let folder = std::env::temp_dir().join(format!("raise-done-{}", std::process::id()));
        let (record, busy) = (folder.join("grow.json"), folder.join("growing"));
        fs::create_dir_all(&folder).expect("a folder");
        fs::write(&busy, "").expect("written");
        // One that ended before has done only a part of it, and that is not known to be done.
        assert_eq!(done(&record, &busy), Ok(None));
        assert!(busy.exists());
        let grown = Grown { cpus: 3, ..Default::default() };
        fs::write(&record, serde_json::to_vec(&grown).expect("a text")).expect("written");
        for _ in 0..2 {
            assert_eq!(done(&record, &busy), Ok(Some(grown.clone())));
            assert!(!busy.exists());
        }
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn a_free_piece_that_a_later_linux_takes_is_not_left_any_more() {
        let folder = std::env::temp_dir().join(format!("raise-free-{}", std::process::id()));
        let file = folder.join("left.json");
        let span = |at: u64, bytes: u64| Span { at, bytes };
        let new = |bytes: u64, free: Vec<Span>| vec![grow::Left { at: 0, bytes, why: "x".into(), free }];
        // As a Linux wrote it that knew nothing of free pieces.
        fs::create_dir_all(&folder).expect("a folder");
        fs::write(&file, r#"[{"at":0,"bytes":7,"why":"old","by":"a"}]"#).expect("written");
        let before = earlier(&file, "b").expect("a list");
        assert!(spare(&before).is_empty());
        leave(&file, "b", before, new(90, vec![span(10, 50), span(70, 10)]), &[span(0, 5)]).expect("a list");
        let before = earlier(&file, "c").expect("a list");
        assert_eq!(spare(&before), [span(10, 50), span(70, 10)]);
        let taken = [span(20, 30), span(75, 50)];
        let all = leave(&file, "c", before, new(4, vec![span(5, 4)]), &taken).expect("a list");
        let said: Vec<_> = all.iter().map(|left| (left.bytes, left.free.as_slice())).collect();
        assert_eq!(said, [(7, &[][..]), (55, &[(10, 10), (50, 10), (70, 5)]), (4, &[(5, 4)])]);
        let before = earlier(&file, "d").expect("a list");
        assert_eq!(before, all);
        // All of what the third one had left: then nothing of it has a name any more.
        let all = leave(&file, "d", before, Vec::new(), &[span(0, 10)]).expect("a list");
        assert_eq!(all.iter().map(|left| left.bytes).collect::<Vec<_>>(), [7, 55]);
        fs::remove_dir_all(folder).expect("removed");
    }

    #[test]
    fn nothing_is_taken_when_a_part_of_it_may_be_broken() {
        let line = Some("mce: [Hardware Error]: Machine check events logged");
        assert_eq!(broken(0, 0, None), None);
        for (pages, checks, reported, why) in [
            (0, 0, line, "the hardware of the dead Linux had reported an error (mce: [Hardware Error]: Machine check"),
            // The page that killed it is not among the counted ones.
            (0, 1, None, "the dead Linux died of a machine check, and which memory"),
            (0, 2, line, "the dead Linux died of a machine check, and which memory"),
            (3, 0, None, "3 pages of the dead Linux' memory were broken, and which memory"),
            (3, 1, line, "3 pages"),
        ] {
            let said = broken(pages, checks, reported).expect("a reason");
            assert!(said.starts_with(why), "{said}");
            assert!(said.ends_with("is broken is not known here"), "{said}");
        }
    }

    #[test]
    fn why_it_did_not_end_well_is_said_until_something_else_is_loaded() {
        let folder = std::env::temp_dir().join(format!("raise-grow-{}", std::process::id()));
        let file = folder.join("unready/grow");
        assert!(missing(&file, None)[0].starts_with("this Linux is the second one"));
        write_down(&file, &["a card without a driver".into(), "no room\nat all".into()]).expect("written");
        assert_eq!(missing(&file, None), ["a card without a driver", "no room at all"]);
        assert_eq!(missing(&file, Some("busy".into())), ["busy"]);
        for _ in 0..2 {
            assert_eq!(replaced(&file), Ok(()));
            assert!(missing(&file, None)[0].starts_with("this Linux is the second one"));
        }
        // It broke off in the middle: that is over, and the reason is what counts.
        let busy = folder.join("growing");
        fs::write(&busy, "").expect("written");
        assert_eq!(broke_off(&file, &busy, vec!["no list".into()]), ["no list"]);
        assert!(!busy.exists());
        assert_eq!(missing(&file, None), ["no list"]);
        assert_eq!(broke_off(&file, &busy, vec!["before the first byte".into()]), ["before the first byte"]);
        assert_eq!(replaced(&file), Ok(()));
        // One that cannot be read is no silence.
        fs::create_dir(&file).expect("a folder there");
        assert!(missing(&file, None)[0].contains("unready/grow: "));
        assert!(write_down(&file, &[]).is_err());
        // Without the reason it stays busy, so nothing calls itself protected.
        fs::write(&busy, "").expect("written");
        assert_eq!(broke_off(&file, &busy, vec!["no list".into()]).len(), 2);
        assert!(busy.exists());
        assert!(replaced(&file).is_err());
        fs::remove_dir_all(folder).expect("removed");
    }
}
