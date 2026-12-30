//! Puts the second Linux into the place that is set aside for it, writes down what lies there, and says later whether
//! that is still so. `/sys/kernel/kexec_crash_loaded` only says that something is loaded, by whomever.

use std::ffi::CString;
use std::fs::{self, DirBuilder, File, OpenOptions};
use std::io::{self, Write};
use std::num::TryFromIntError;
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::process;

use raise_first::devices::{self, Card};
use raise_first::keeps::{self, Keeps};
use raise_first::order::Order;
use raise_first::{host, processor, watchdogs};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::archive;
use crate::gap;
use crate::kernel::{Held, Memory, Types, address};
use crate::pace::{self, sha256};
use crate::release::Release;

pub const RECORD: &str = "/run/raise/load.json";
/// Whether the kernel holds any second Linux.
pub const LOADED: &str = "/sys/kernel/kexec_crash_loaded";
const BOOT: &str = "/proc/sys/kernel/random/boot_id";
const RELEASE: &str = "/proc/sys/kernel/osrelease";
const STILL: &str = "/sys/module/virtax_host/parameters/still";
/// How many processors would have to answer.
const WATCHED: &str = "/sys/module/virtax_host/parameters/still_watched";
const ONLINE: &str = "/sys/devices/system/cpu/online";
/// "armed", or why the machines' pages do not lie in kept memory.
const KEPT: &str = "/sys/module/virtax_host/parameters/keep_state";

/// The reason when there is neither a record nor a second Linux.
pub const NONE: &str = "no second Linux is loaded: raise arm";
/// The reason when there is one that `put` has not put there. Only a person knows what it is for.
const STRANGE: &str =
    "the kernel holds a second Linux that raise has not loaded, and it stays until a person says: kexec -p -u";

/// What of the image puts the network back.
const NETWORK: &str = "bin/raise-net";
/// What of the image goes on after the checks.
const NEXT: &str = "next";
/// The first program that Linux starts from an image.
const FIRST: &str = "init";

const UNLOAD: libc::c_ulong = 1;
const ON_CRASH: libc::c_ulong = 2;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Source {
    pub path: PathBuf,
    pub sha256: String,
    pub bytes: u64,
}

/// A piece of memory of the loaded Linux. `sha256` is empty for the one piece that the kernel itself writes again,
/// each time a processor or memory comes or goes: the list of what the dead Linux had.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Range {
    pub at: u64,
    pub bytes: u64,
    pub sha256: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Record {
    /// "machines" or "connections".
    pub keeps: String,
    pub kernel: Source,
    /// The image, and the few files that go in front of it, as they were loaded together.
    pub initramfs: Source,
    /// Of the image alone, as it lay in its file.
    pub image_sha256: String,
    pub line: String,
    pub ranges: Vec<Range>,
    /// Every setting of KVM's modules, as `kvm_amd.avic=N`.
    pub kvm: Vec<String>,
    /// The hash of what the processor and KVM offered to machines then. The second Linux compares the list itself, and gives
    /// back no machine when it is another one.
    #[serde(default)]
    pub abilities: Option<String>,
    /// The words with which virtax's module loads again, as `virtax_host.keep_at=N`.
    pub module: Vec<String>,
    /// The words of the running Linux' own command line that change the processor.
    pub switches: Vec<String>,
    /// The cards that could write then, as `raise_first::devices::list` has them: these the second Linux will stop.
    pub cards: Vec<String>,
    /// Lines of the lists before this one, of cards that were taken away from this Linux since.
    #[serde(default)]
    pub gone: Vec<String>,
    /// Which cards nothing but the second Linux will hold back, in words for a person.
    pub reach: Vec<String>,
    /// The drivers of the watchdogs that were there then: these it will take over.
    pub watchdogs: Vec<String>,
    /// Whether the image can put the network of the machines back.
    pub network: bool,
    /// The boot id of the Linux that loaded it.
    pub boot: String,
}

pub fn boot() -> Result<String, String> {
    fs::read_to_string(BOOT).map(|text| text.trim().to_owned()).map_err(|error| format!("{BOOT}: {error}"))
}

/// The version of the Linux that runs.
pub fn release() -> Result<String, String> {
    fs::read_to_string(RELEASE).map(|text| text.trim().to_owned()).map_err(|error| format!("{RELEASE}: {error}"))
}

/// Where raise/install/arm.sh puts the image for this Linux. It makes a new one when a drive or a driver is another one.
pub fn image(release: &str) -> PathBuf {
    PathBuf::from(format!("/usr/lib/raise/second-{release}.img"))
}

/// Which answers of the processors will count, from the module that watches them.
pub fn order() -> Result<Order, String> {
    match fs::read_to_string(KEPT) {
        Ok(state) if state.trim() == "armed" => {}
        Ok(state) => return Err(format!("the module has no kept region: {}", state.trim())),
        Err(error) => return Err(format!("the module has no kept region: {KEPT}: {error}")),
    }
    let text = fs::read_to_string(STILL)
        .map_err(|error| format!("the kernel module does not say whether it watches the stop: {STILL}: {error}"))?;
    let (number, at) = text
        .trim()
        .split_once(' ')
        .ok_or("the kernel module does not watch the stop of the processors, its reason is in the kernel's log")?;
    let order = Order::read(&format!("raise.still={number}@{at} raise.boot={}", boot()?))?;
    let read = |path: &str| fs::read_to_string(path).map_err(|error| format!("{path}: {error}"));
    let (watched, online) = (read(WATCHED)?, read(ONLINE)?);
    if watched.trim().parse() != Ok(count(&online)) {
        return Err(format!("the stop of {} processors is watched, and running are {}", watched.trim(), online.trim()));
    }
    Ok(order)
}

/// How many processors run.
pub fn running() -> Result<usize, String> {
    processors(ONLINE)
}

/// How many processors one of the kernel's lists has.
pub fn processors(list: &str) -> Result<usize, String> {
    fs::read_to_string(list).map(|text| count(&text)).map_err(|error| format!("{list}: {error}"))
}

/// How many processors a list as `0-3,6` has.
fn count(list: &str) -> usize {
    let spans = list.trim().split(',').filter_map(|span| {
        let (first, last) = span.split_once('-').unwrap_or((span, span));
        Some(last.parse::<usize>().ok()? + 1 - first.parse::<usize>().ok()?)
    });
    spans.sum()
}

/// The part of a kernel file that goes into memory: what follows its code for the old way of starting.
fn payload(kernel: &[u8]) -> Result<&[u8], String> {
    if kernel.get(0x202..0x206) != Some(b"HdrS") {
        return Err("the kernel file is no bzImage".into());
    }
    let sectors = match kernel[0x1f1] {
        0 => 4,
        count => usize::from(count),
    };
    kernel.get((sectors + 1) * 512..).ok_or("the kernel file is cut off".into())
}

/// The version text inside of a kernel file, which starts with the release.
pub fn version(kernel: &[u8]) -> Option<&str> {
    let at = 0x200 + usize::from(u16::from_le_bytes(kernel.get(0x20e..0x210)?.try_into().ok()?));
    let text = kernel.get(at..)?.split(|byte| *byte == 0).next()?;
    std::str::from_utf8(text).ok()
}

/// What the kernel holds for the case of a crash, piece by piece, and its bytes.
fn held() -> Result<Vec<(Range, Vec<u8>)>, String> {
    let (types, memory) = (Types::open()?, Memory::open()?);
    let image = memory.long(address("kexec_crash_image")?)?;
    if image == 0 {
        return Err("the kernel holds no second Linux".into());
    }
    let field = |name| Ok::<u64, String>(image + types.offset("kimage", name)? as u64);
    let count = memory.long(field("nr_segments")?)?;
    if count == 0 || count > 16 {
        return Err(format!("the kernel holds a second Linux of {count} pieces, which cannot be"));
    }
    let list = memory.long(field("elf_load_addr")?)?;
    let first = field("segment")?;
    let [filled, at, whole] =
        ["bufsz", "mem", "memsz"].map(|name| types.offset("kexec_segment", name).map(|offset| offset as u64));
    let (filled, at, whole) = (filled?, at?, whole?);
    let size = whole + 8;
    (0..count)
        .map(|number| {
            let piece = first + number * size;
            let (at, bytes, most) =
                (memory.long(piece + at)?, memory.long(piece + filled)?, memory.long(piece + whole)?);
            let read = |bytes| {
                memory.physical(at, usize::try_from(bytes).map_err(|error: TryFromIntError| error.to_string())?)
            };
            // The kernel makes its list longer when memory comes, and goes on naming the size that it had at the load.
            let content = if at == list { whole_list(most, read)? } else { read(bytes)? };
            let sha256 = (at != list).then(|| sha256(&content));
            Ok((Range { at, bytes, sha256 }, content))
        })
        .collect()
}

/// The memory that the second Linux would find of this one, as the kernel has it in the list for it: address and bytes.
pub fn listed() -> Result<Vec<(u64, u64)>, String> {
    let held = held()?;
    let list = held.iter().find(|(range, _)| range.sha256.is_none()).ok_or("the kernel holds no list of memory")?;
    pieces(&list.1).ok_or("the kernel's list of memory is cut off".into())
}

/// The kernel's list as long as its own head says, but not longer than its place.
fn whole_list(most: u64, read: impl Fn(u64) -> Result<Vec<u8>, String>) -> Result<Vec<u8>, String> {
    let head = read(HEAD)?;
    let entries = || Some((head.get(32..)?.first_chunk()?, head.get(56..)?.first_chunk()?));
    let (first, count) = entries().ok_or("the kernel's list of memory has no head")?;
    let end = u64::from_le_bytes(*first).saturating_add(u64::from(u16::from_le_bytes(*count)) * ENTRY as u64);
    if end > most {
        return Err(format!("the kernel's list of memory says that it has {end} bytes, and its place has {most}"));
    }
    read(end.max(HEAD))
}

/// The head of an ELF file of 64 bits, and an entry in its list of pieces.
const HEAD: u64 = 64;
const ENTRY: usize = 56;

/// The pieces of memory in an ELF file of 64 bits.
fn pieces(list: &[u8]) -> Option<Vec<(u64, u64)>> {
    const MEMORY: u32 = 1;
    let first = usize::try_from(u64::from_le_bytes(*list.get(32..)?.first_chunk()?)).ok()?;
    let count = u16::from_le_bytes(*list.get(56..)?.first_chunk()?);
    let mut pieces = Vec::new();
    for number in 0..usize::from(count) {
        let entry = list.get(first + number * ENTRY..)?.first_chunk::<ENTRY>()?;
        let long = |at: usize| Some(u64::from_le_bytes(*entry[at..].first_chunk()?));
        if entry[..4] == MEMORY.to_le_bytes() {
            pieces.push((long(24)?, long(40)?));
        }
    }
    Some(pieces)
}

fn ranges() -> Result<Vec<Range>, String> {
    Ok(held()?.into_iter().map(|(range, _)| range).collect())
}

/// A piece of this size is hashed at each look.
const SMALL: u64 = 1 << 20;

/// What tells the second Linux that is loaded from any other one, without reading the whole of it: what the kernel knows of
/// it, and its small pieces. One of them checks the others after a crash and has the hashes of all of them in it.
pub fn mark(held: &Held, ranges: &[Range]) -> Result<String, String> {
    let memory = Memory::open()?;
    let image = memory.long(held.pointer)?;
    if image == 0 {
        return Ok("none".into());
    }
    let mut hash = Sha256::new();
    hash.update(image.to_le_bytes());
    hash.update(memory.at(image, held.bytes)?);
    for range in ranges.iter().filter(|range| range.sha256.is_some() && range.bytes <= SMALL) {
        hash.update(memory.physical(range.at, range.bytes as usize)?);
    }
    Ok(pace::hex(hash))
}

fn call(kernel: i32, initramfs: i32, line: &CString, flags: libc::c_ulong) -> io::Result<()> {
    let size = line.as_bytes_with_nul().len();
    // SAFETY: two open files (or none, to unload) and a string with its length; the kernel copies what it needs.
    match unsafe { libc::syscall(libc::SYS_kexec_file_load, kernel, initramfs, size, line.as_ptr(), flags) } {
        0 => Ok(()),
        _ => Err(io::Error::last_os_error()),
    }
}

/// Whether any second Linux is loaded, by whomever.
fn is_loaded() -> Result<bool, String> {
    fs::read_to_string(LOADED).map(|text| text.trim() != "0").map_err(|error| format!("{LOADED}: {error}"))
}

/// What goes in front of the image says what this server was like at that time, so no other load has the same bytes.
fn is_ours(initramfs: &str, held: &[Range]) -> bool {
    held.iter().any(|range| range.sha256.as_deref() == Some(initramfs))
}

/// Takes out the second Linux that `put` has put there, and none of somebody else. A crash after this ends as it would
/// without us. The kernel has no call that looks and unloads, so the look is the last thing before.
pub fn unload() -> Result<(), String> {
    if is_loaded()? {
        // The record can be of another version of this program, and that one had this field too.
        let record = fs::read(RECORD).ok().and_then(|text| serde_json::from_slice::<serde_json::Value>(&text).ok());
        let initramfs = record.as_ref().and_then(|record| record["initramfs"]["sha256"].as_str());
        if !is_ours(initramfs.ok_or(STRANGE)?, &ranges()?) {
            return Err(STRANGE.into());
        }
        // Before it is so: nobody may read "protected" while there is none.
        gap::tell(&["the second Linux was taken out, and no other one is loaded yet".into()])?;
        call(-1, -1, &CString::default(), UNLOAD | ON_CRASH).map_err(|error| format!("cannot unload: {error}"))?;
    }
    match fs::remove_file(RECORD) {
        Err(error) if error.kind() != io::ErrorKind::NotFound => return Err(format!("{RECORD}: {error}")),
        _ => {}
    }
    gap::begun()
}

/// What to load, and what to write down about the Linux that it stands in for.
pub struct Plan<'a> {
    pub keeps: Keeps,
    /// Where the kernel's bytes are from.
    pub kernel: &'a Path,
    pub kernel_bytes: Vec<u8>,
    pub image: &'a Path,
    /// The few files that go in front of the image.
    pub front: &'a [u8],
    pub line: &'a str,
    pub kvm: Vec<String>,
    pub abilities: Option<String>,
    pub module: Vec<String>,
    /// The note of the build of that module, which the image has to have. None on a server without it.
    pub build: Option<Vec<u8>>,
    pub release: Option<Release>,
    pub switches: Vec<String>,
    pub cards: Vec<String>,
    pub reach: Vec<String>,
    pub watchdogs: Vec<String>,
}

/// Loads it and writes the record, but only when the kernel then really holds what the files have. Whatever was loaded
/// before stays until everything that can be looked at has been: also one that is out of date is better than none,
/// because its first program looks for itself whether it may go on.
pub fn load(plan: Plan) -> Result<Record, Vec<String>> {
    let new = read(plan).map_err(|reason| vec![reason])?;
    unload().map_err(|reason| vec![reason])?;
    put(new).map_err(|reason| [Some(reason), unload().err()].into_iter().flatten().collect())
}

/// The bytes that the kernel gets, and the record of them, which knows no ranges yet.
struct New {
    kernel: Vec<u8>,
    initramfs: Vec<u8>,
    record: Record,
}

fn read(plan: Plan) -> Result<New, String> {
    let Plan {
        keeps,
        kernel,
        kernel_bytes,
        image,
        front,
        line,
        kvm,
        abilities,
        module,
        build,
        release,
        switches,
        cards,
        reach,
        watchdogs,
    } = plan;
    let image_bytes = read_file(image)?;
    let image_sha256 = sha256(&image_bytes);
    if let Some(name) = archive::files(&image_bytes).and_then(|files| keeps::older(files.into_keys())) {
        return Err(format!("{} has a {name} of its own, which would count and not the one of now", image.display()));
    }
    let mut initramfs_bytes = front.to_vec();
    initramfs_bytes.extend(image_bytes);
    let Some(made_for) = archive::find(&initramfs_bytes, keeps::FILE) else {
        return Err(format!("{} is empty, cut off, or not made by raise/image/build.sh", image.display()));
    };
    if Keeps::read(&String::from_utf8_lossy(made_for)) != Ok(keeps) {
        return Err(format!("{} is not made for a server that keeps {keeps}", image.display()));
    }
    if build.is_some_and(|build| !has_build(&initramfs_bytes, &build)) {
        return Err(format!("{} does not have the build of {} that runs here", image.display(), host::NAME));
    }
    let has = |name: &str, so: &str| {
        if archive::is_program(&initramfs_bytes, name) {
            return Ok(());
        }
        Err(match archive::find(&initramfs_bytes, name) {
            Some(_) => format!("{name} in {} is empty or without the right to run, {so}", image.display()),
            None => format!("{} has no {name}, {so}", image.display()),
        })
    };
    has(FIRST, "so nothing would start there")?;
    has(NEXT, "so nothing would go on after the checks")?;
    if archive::find(&initramfs_bytes, keeps::DRIVES).is_none_or(|drives| !tells(drives)) {
        let without = "so the server's own drives would not be found";
        return Err(format!("{} has no {} that can be read, {without}", image.display(), keeps::DRIVES));
    }
    let network = has(NETWORK, "and this server keeps nothing but connections");
    if keeps == Keeps::Connections {
        network.clone()?;
    }
    let strangers = release.map(|release| release.image(&initramfs_bytes, keeps)).unwrap_or_default();
    if !strangers.is_empty() {
        return Err(strangers.join("; "));
    }
    let source =
        |path: &Path, bytes: &[u8]| Source { path: path.to_owned(), sha256: sha256(bytes), bytes: bytes.len() as u64 };
    let boot = boot()?;
    // Without the list from before nothing is known of them, and what is loaded does not depend on it.
    let last = record().ok().filter(|last| last.boot == boot);
    let gone = last.map(|last| taken_away(&[&last.cards, &last.gone], Path::new(devices::PCI))).unwrap_or_default();
    let record = Record {
        keeps: keeps.name().into(),
        kernel: source(kernel, &kernel_bytes),
        initramfs: source(image, &initramfs_bytes),
        image_sha256,
        line: line.to_owned(),
        ranges: Vec::new(),
        kvm,
        abilities,
        module,
        switches,
        cards,
        gone,
        reach,
        watchdogs,
        network: network.is_ok(),
        boot,
    };
    Ok(New { kernel: kernel_bytes, initramfs: initramfs_bytes, record })
}

/// Whether something is said of at least one drive.
fn tells(drives: &[u8]) -> bool {
    serde_json::from_slice::<serde_json::Value>(drives)
        .is_ok_and(|drives| drives["mounts"].as_array().is_some_and(|mounts| !mounts.is_empty()))
}

fn read_file(path: &Path) -> Result<Vec<u8>, String> {
    fs::read(path).map_err(|error| format!("{}: {error}", path.display()))
}

fn put(New { kernel, initramfs, mut record }: New) -> Result<Record, String> {
    let failed = |what: &'static str| move |error: io::Error| format!("{what}: {error}");
    // From memory, so that what is hashed here is what the kernel gets, whatever happens to the files meanwhile.
    let kernel_file = in_memory(&kernel).map_err(failed("the kernel's copy"))?;
    let initramfs_file = in_memory(&initramfs).map_err(failed("the image's copy"))?;
    let words = CString::new(record.line.as_str()).map_err(|error| error.to_string())?;
    // Before the call, still without the pieces: when this program is ended now, the next one finds that it is ours.
    write_record(&record)?;
    call(kernel_file.as_raw_fd(), initramfs_file.as_raw_fd(), &words, ON_CRASH)
        .map_err(failed("the kernel does not take the second Linux"))?;

    let held = held()?;
    for (what, bytes) in
        [("kernel", payload(&kernel)?), ("image", &initramfs), ("command line", record.line.as_bytes())]
    {
        let there = held.iter().any(|(_, content)| match what {
            "command line" => content.windows(bytes.len()).any(|part| part == bytes),
            _ => content == bytes,
        });
        if !there {
            return Err(format!("the kernel holds a second Linux without the {what} that was given to it"));
        }
    }
    record.ranges = held.into_iter().map(|(range, _)| range).collect();
    write_record(&record)?;
    gap::ended()?;
    Ok(record)
}

fn write_record(record: &Record) -> Result<(), String> {
    let text = serde_json::to_vec_pretty(record).map_err(|error| error.to_string())?;
    write(Path::new(RECORD), &text).map_err(|error| format!("{RECORD}: {error}"))
}

/// Only the same build of the module reads what the one before it left in kept memory.
fn has_build(image: &[u8], build: &[u8]) -> bool {
    let file = archive::find(image, &format!("modules/{}.ko", host::NAME));
    file.is_some_and(|file| file.windows(build.len()).any(|part| part == build))
}

fn in_memory(bytes: &[u8]) -> io::Result<File> {
    // SAFETY: a name that ends with a zero.
    let number = unsafe { libc::memfd_create(c"raise".as_ptr(), libc::MFD_CLOEXEC) };
    if number < 0 {
        return Err(io::Error::last_os_error());
    }
    // SAFETY: a new open file that nothing else owns.
    let mut file = unsafe { File::from_raw_fd(number) };
    file.write_all(bytes)?;
    Ok(file)
}

/// A file under /run/raise, for root alone.
pub fn write(path: &Path, text: &[u8]) -> io::Result<()> {
    if let Some(folder) = path.parent() {
        DirBuilder::new().recursive(true).mode(0o700).create(folder)?;
    }
    // Not the file of another call that runs now. One from a call that was stopped keeps its mode, and was made here too.
    let new = path.with_extension(format!("new{}", process::id()));
    let mut file = OpenOptions::new().write(true).create(true).truncate(true).mode(0o600).open(&new)?;
    file.write_all(text)?;
    fs::rename(&new, path)
}

pub fn record() -> Result<Record, String> {
    let text = fs::read_to_string(RECORD).map_err(|error| match error.kind() {
        io::ErrorKind::NotFound if is_loaded() == Ok(true) => STRANGE.into(),
        io::ErrorKind::NotFound => NONE.into(),
        _ => format!("{RECORD}: {error}"),
    })?;
    serde_json::from_str(&text).map_err(|error| format!("{RECORD}: {error}"))
}

/// Why a crash now would not wake exactly the Linux of this record; empty when it would.
pub fn check(record: &Record) -> Vec<String> {
    let mut reasons = own(record);
    reasons.extend(whole(record));
    reasons.extend(cards(record));
    reasons
}

/// The same without the bytes of what is loaded, which `mark` stands for.
pub fn at_once(record: &Record) -> Vec<String> {
    let mut reasons = own(record);
    reasons.extend(cards(record));
    reasons
}

/// Whether this Linux, its module and its KVM are the ones that it was loaded for.
fn own(record: &Record) -> Vec<String> {
    let mut reasons = Vec::new();
    let machines = record.keeps == Keeps::Machines.name();
    match boot() {
        Ok(boot) if boot == record.boot => {}
        Ok(_) => reasons.push("the second Linux was loaded before this server started, so it is gone".into()),
        Err(error) => reasons.push(error),
    }
    if machines {
        match (order(), Order::read(&record.line)) {
            (Ok(now), Ok(then)) if now.number == then.number && now.at == then.at => {}
            (Ok(_), Ok(_)) => reasons.push("the kernel module was loaded again after the second Linux".into()),
            (Err(error), _) | (_, Err(error)) => reasons.push(error),
        }
        match processor::settings(Path::new(processor::MODULES)) {
            Ok(now) => reasons.extend(changed(&record.kvm, &now)),
            Err(error) => reasons.push(error),
        }
        match processor::abilities() {
            Ok(now) => reasons.extend(offers_other(record.abilities.as_deref(), &now)),
            Err(error) => reasons.push(error),
        }
    }
    reasons
}

/// Whether the kernel holds each byte of it, and the image on the drive is the one that it was made from.
pub fn whole(record: &Record) -> Vec<String> {
    let mut reasons = Vec::new();
    match ranges() {
        Ok(held) if !is_ours(&record.initramfs.sha256, &held) => reasons.push(STRANGE.into()),
        Ok(held) if held != record.ranges => {
            reasons.push("the second Linux is not loaded as it was written down: raise arm".into());
        }
        Ok(_) => {}
        Err(error) => reasons.push(error),
    }
    // Where nothing makes an image for this server, the one that was loaded is the one that is wanted.
    let wanted = release().map(|release| Some(image(&release)).filter(|made| made.exists()));
    let wanted = wanted.map(|made| made.unwrap_or_else(|| record.initramfs.path.clone()));
    match wanted.and_then(|image| Ok((sha256(&read_file(&image)?), image))) {
        Ok((sha256, _)) if sha256 == record.image_sha256 => {}
        Ok((_, image)) => {
            reasons.push(format!("the second Linux was loaded from another image than {}", image.display()))
        }
        Err(error) => reasons.push(error),
    }
    reasons
}

/// Whether it knows each card and each watchdog that is there now.
fn cards(record: &Record) -> Vec<String> {
    let mut reasons = Vec::new();
    match devices::writers(Path::new(devices::PCI)) {
        Ok(now) => reasons.extend(new_cards(&record.cards, &now)),
        Err(error) => reasons.push(error),
    }
    reasons.extend(gone_cards(&record.cards, Path::new(devices::PCI)));
    let (now, strikes) = watchdogs::drivers(Path::new(watchdogs::SYS));
    reasons.extend(strikes);
    reasons.extend(new_watchdogs(&record.watchdogs, &now));
    reasons
}

/// The second Linux stops only the cards that it was told about, and does not go on when it finds another one, unless a
/// driver of its own kernel has stopped that one for sure.
fn new_cards(then: &[String], now: &[Card]) -> Vec<String> {
    let told = |card: &Card| then.iter().any(|line| line.starts_with(&format!("{} {} ", card.at, card.id)));
    now.iter()
        .filter_map(|card| {
            card.unknown().or_else(|| {
                let Card { at, id, .. } = card;
                (!told(card)).then(|| format!("card {at} ({id}) may write only since the second Linux was loaded"))
            })
        })
        .collect()
}

/// It stops each card of its list, and does not go on when one of them is not there: nobody can say then that it is quiet.
fn gone_cards(then: &[String], pci: &Path) -> Vec<String> {
    then.iter()
        .filter_map(|line| {
            let mut words = line.split(' ');
            let (at, id) = (words.next()?, words.next()?);
            let there = pci.join(at).join("config").exists();
            (!there)
                .then(|| format!("card {at} ({id}) was there when the second Linux was loaded, and is not any more"))
        })
        .collect()
}

/// The lines of these lists whose card this Linux does not have any more. The second Linux finds one that is still in the
/// server, and does not go on when it writes, unless a driver of its own kernel shows that it stopped.
pub fn taken_away(lists: &[&[String]], pci: &Path) -> Vec<String> {
    let gone = lists.iter().copied().flatten().filter(|line| {
        let mut words = line.split(' ');
        let there = words.next().is_none_or(|at| pci.join(at).join("config").exists());
        !there && !words.nth(1).is_some_and(devices::stops)
    });
    gone.cloned().collect()
}

/// A watchdog that it was not told about would restart the server with the machines on it.
fn new_watchdogs(then: &[String], now: &[&str]) -> Vec<String> {
    now.iter()
        .filter(|driver| !then.iter().any(|told| told == *driver))
        .map(|driver| format!("the watchdog of {driver} came only after the second Linux was loaded"))
        .collect()
}

/// The hash of such a list, as the record has it.
pub fn offered(abilities: &[String]) -> String {
    sha256(abilities.join("\n").as_bytes())
}

/// New microcode in a running server can do this. A record without the hash is of an older version of this program.
fn offers_other(then: Option<&str>, now: &[String]) -> Option<String> {
    let Some(then) = then else {
        return Some(
            "an older raise loaded the second Linux and did not write down what the processor and KVM offered: raise arm"
                .into(),
        );
    };
    (then != offered(now)).then(|| {
        "the processor and KVM offer something else to machines than when the second Linux was loaded, and none would go \
         on: raise arm"
            .into()
    })
}

fn changed(then: &[String], now: &[String]) -> Option<String> {
    let differences = processor::differences(&then.join("\n"), &now.join("\n"));
    let first = differences.first()?.replace("before the crash", "when the second Linux was loaded");
    Some(format!("KVM was set in another way since then, first {first}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bz_image(sectors: u8) -> Vec<u8> {
        let mut kernel = vec![0; 8192];
        kernel[0x1f1] = sectors;
        kernel[0x202..0x206].copy_from_slice(b"HdrS");
        kernel[0x20e..0x210].copy_from_slice(&0x300u16.to_le_bytes());
        kernel[0x500..0x50f].copy_from_slice(b"7.0.0-56-x (y) ");
        kernel
    }

    #[test]
    fn a_kernel_file_is_read() {
        assert_eq!(payload(&bz_image(3)).map(<[u8]>::len), Ok(8192 - 4 * 512));
        assert_eq!(payload(&bz_image(0)).map(<[u8]>::len), Ok(8192 - 5 * 512));
        assert!(payload(&bz_image(200)).is_err());
        assert!(payload(&[0; 100]).is_err());
        assert_eq!(version(&bz_image(3)), Some("7.0.0-56-x (y) "));
        assert_eq!(version(&[0; 100]), None);
    }

    #[test]
    fn only_what_has_our_image_is_ours() {
        let range = |at, sha256: Option<&str>| Range { at, bytes: 8, sha256: sha256.map(str::to_owned) };
        assert!(is_ours("a", &[range(1, Some("b")), range(2, None), range(3, Some("a"))]));
        assert!(!is_ours("a", &[range(1, Some("b")), range(2, None)]));
        assert!(!is_ours("a", &[]));
    }

    #[test]
    fn a_list_that_grew_is_read_to_its_end() {
        // Its place, as the kernel leaves it when it had written seven pieces at the load and forty after it.
        let mut place = vec![0; 1 << 16];
        place[32] = 64;
        place[56] = 40;
        for number in 0..40_u64 {
            let entry = &mut place[64 + usize::try_from(number).expect("small") * ENTRY..];
            entry[0] = 1;
            entry[24..32].copy_from_slice(&(number << 27).to_le_bytes());
            entry[40..48].copy_from_slice(&(1_u64 << 27).to_le_bytes());
        }
        let read = |bytes: u64| Ok(place[..usize::try_from(bytes).expect("small")].to_vec());
        assert_eq!(pieces(&read(64 + 7 * 56).expect("read")), None);
        let all = pieces(&whole_list(1 << 16, read).expect("read")).expect("whole");
        assert_eq!((all.len(), all[39]), (40, (39 << 27, 1 << 27)));
        // The last byte still counts, and the one behind the place does not.
        assert!(whole_list(64 + 40 * 56, read).is_ok());
        let words = "the kernel's list of memory says that it has 2304 bytes, and its place has 2303";
        assert_eq!(whole_list(64 + 40 * 56 - 1, read), Err(words.into()));
    }

    #[test]
    fn the_list_of_memory_is_read() {
        let mut list = vec![0; 64 + 3 * 56];
        list[32..40].copy_from_slice(&64u64.to_le_bytes());
        list[56..58].copy_from_slice(&3u16.to_le_bytes());
        // The first one is about the processors and no memory.
        for (number, kind, at, bytes) in [(0, 4u32, 7u64, 7u64), (1, 1, 0x1000, 0x2000), (2, 1, 1 << 32, 1 << 27)] {
            let entry = 64 + number * 56;
            list[entry..entry + 4].copy_from_slice(&kind.to_le_bytes());
            list[entry + 24..entry + 32].copy_from_slice(&at.to_le_bytes());
            list[entry + 40..entry + 48].copy_from_slice(&bytes.to_le_bytes());
        }
        assert_eq!(pieces(&list), Some(vec![(0x1000, 0x2000), (1 << 32, 1 << 27)]));
        list.pop();
        assert_eq!(pieces(&list), None);
        assert_eq!(pieces(&[]), None);
    }

    #[test]
    fn the_module_in_the_image_is_the_one_that_runs() {
        let image = archive::pack(&[("modules/virtax_host.ko", b"a module of build 1234 for tests")]);
        assert!(has_build(&image, b"build 1234"));
        assert!(!has_build(&image, b"build 1235"));
        assert!(!has_build(&archive::pack(&[("modules/other.ko", b"build 1234")]), b"build 1234"));
    }

    /// What `read` says of an image with these files, on a server that keeps connections.
    fn of_image(name: &str, files: &[(&str, &[u8])]) -> Result<(), String> {
        of_packed(name, &archive::pack_as(0o755, files))
    }

    fn of_packed(name: &str, packed: &[u8]) -> Result<(), String> {
        let folder = std::env::temp_dir().join(format!("raise-image-{name}-{}", std::process::id()));
        fs::create_dir_all(&folder).expect("a folder");
        let image = folder.join("image");
        fs::write(&image, packed).expect("an image");
        let read = read(Plan {
            keeps: Keeps::Connections,
            kernel: Path::new("/a kernel"),
            kernel_bytes: Vec::new(),
            image: &image,
            front: &archive::pack(&[("raise/cards", b"a card"), ("raise/counted", b"places")]),
            line: "",
            kvm: Vec::new(),
            abilities: None,
            module: Vec::new(),
            build: None,
            release: None,
            switches: Default::default(),
            cards: Vec::new(),
            reach: Vec::new(),
            watchdogs: Vec::new(),
        });
        fs::remove_dir_all(&folder).expect("removed");
        read.map(drop).map_err(|why| why.replace(&*image.to_string_lossy(), "the image"))
    }

    #[test]
    fn an_image_that_was_made_by_hand_has_to_have_each_program_and_nothing_of_this_server() {
        let keeps = format!("{}\n", Keeps::Connections.name());
        let drives = br#"{"mounts": [{"at": "/", "kind": "ext4", "id": "a"}], "cards": [], "drivers": []}"#;
        // As raise/install/arm.sh has it made.
        let whole: Vec<(&str, &[u8])> = vec![
            (keeps::FILE, keeps.as_bytes()),
            (FIRST, b"first"),
            (NEXT, b"next"),
            (NETWORK, b"network"),
            (keeps::DRIVES, drives),
        ];
        assert_eq!(of_image("whole", &whole), Ok(()));
        for (name, says) in [
            (FIRST, "the image has no init, so nothing would start there"),
            (NEXT, "the image has no next, so nothing would go on after the checks"),
            (NETWORK, "the image has no bin/raise-net, and this server keeps nothing but connections"),
        ] {
            let without: Vec<_> = whole.iter().copied().filter(|(file, _)| *file != name).collect();
            assert_eq!(of_image("without", &without), Err(says.into()));
            // A folder of that name is no program.
            let inside = format!("{name}/a");
            let folder: Vec<_> = without.iter().copied().chain([(&*inside, &b"a"[..])]).collect();
            assert_eq!(of_image("folder", &folder), Err(says.into()));
            // Nor is an empty one, or one that no program may start.
            let so = says.split_once(", ").expect("what follows from it").1;
            let says = format!("{name} in the image is empty or without the right to run, {so}");
            for (rights, content) in [(0o755, &b""[..]), (0o644, b"a program")] {
                let last = archive::pack_as(rights, &[(name, content)]);
                let packed = [archive::pack_as(0o755, &whole), last].concat();
                assert_eq!(of_packed("bad", &packed), Err(says.clone()));
            }
        }
        let without: Vec<_> = whole.iter().copied().filter(|(file, _)| *file != keeps::DRIVES).collect();
        let says = "the image has no raise/next.json that can be read, so the server's own drives would not be found";
        assert_eq!(of_image("no drives", &without), Err(says.into()));
        for bad in [&b""[..], &drives[..drives.len() - 1], b"{}", br#"{"mounts": []}"#] {
            let bad: Vec<_> = without.iter().copied().chain([(keeps::DRIVES, bad)]).collect();
            assert_eq!(of_image("bad drives", &bad), Err(says.into()));
        }
        for name in ["raise/counted", "raise/host", "raise/kvm"] {
            let older: Vec<_> = whole.iter().copied().chain([(name, &b"of another day"[..])]).collect();
            let says = format!("the image has a {name} of its own, which would count and not the one of now");
            assert_eq!(of_image("older", &older), Err(says));
        }
    }

    #[test]
    fn a_processor_that_offers_something_else_is_a_reason() {
        let list =
            |microcode: &str| ["cpuid 00000001 0 0 00a20f12".to_owned(), format!("ability 0000008b {microcode}")];
        let then = offered(&list("0a201205"));
        assert_eq!(offers_other(Some(&then), &list("0a201205")), None);
        let why = offers_other(Some(&then), &list("0a20120e")).expect("other microcode");
        assert!(why.contains("offer something else"), "{why}");
        // An older raise wrote none down. Then nobody knows whether they are the same, and the reason says no more.
        let why = offers_other(None, &list("0a201205")).expect("an older record");
        assert!(why.starts_with("an older raise loaded the second Linux") && why.ends_with("raise arm"), "{why}");
    }

    #[test]
    fn processors_are_counted() {
        for (list, wanted) in [("0\n", 1), ("0-3\n", 4), ("0-3,6,8-9\n", 7), ("\n", 0)] {
            assert_eq!(count(list), wanted, "{list}");
        }
    }

    #[test]
    fn what_came_later_is_named() {
        let told = ["iTCO_wdt".to_owned()];
        assert_eq!(new_watchdogs(&told, &["iTCO_wdt"]), Vec::<String>::new());
        assert_eq!(new_watchdogs(&told, &[]), Vec::<String>::new());
        assert_eq!(
            new_watchdogs(&told, &["hpwdt", "iTCO_wdt"]),
            ["the watchdog of hpwdt came only after the second Linux was loaded"]
        );
    }

    #[test]
    fn a_card_of_the_list_that_is_gone_is_named() -> std::io::Result<()> {
        let pci = std::env::temp_dir().join(format!("raise-gone-{}", std::process::id()));
        fs::create_dir_all(pci.join("0000:00:1f.2"))?;
        fs::write(pci.join("0000:00:1f.2/config"), [])?;
        let told = ["0000:00:1f.2 8086:2922 ahci free".to_owned(), "0000:01:00.0 1af4:1041 virtio-pci held".to_owned()];
        assert_eq!(
            gone_cards(&told, &pci),
            ["card 0000:01:00.0 (1af4:1041) was there when the second Linux was loaded, and is not any more"]
        );
        // Also when the list was made anew without it, until it is back. A driver of the second Linux resets the second one.
        let kept = |line: &str| vec![line.to_owned()];
        let usb = kept("0000:00:14.0 8086:a36d xhci_hcd free");
        let gone = kept("0000:02:00.0 8086:159b ice held");
        assert_eq!(taken_away(&[&told[..1], &usb, &gone], &pci), gone);
        fs::create_dir_all(pci.join("0000:02:00.0"))?;
        fs::write(pci.join("0000:02:00.0/config"), [])?;
        assert_eq!(taken_away(&[&told[..1], &gone], &pci), Vec::<String>::new());
        // Only the other three of these drivers show that such a card has stopped.
        let drivers = ["ehci-pci", "ohci-pci", "uhci_hcd", "virtio-pci", "xhci_hcd"];
        let old = drivers.map(|driver| format!("0000:03:00.0 1af4:1041 {driver} free"));
        assert_eq!(taken_away(&[&old], &pci), [&*old[2], &*old[3]]);
        fs::remove_dir_all(&pci)
    }

    #[test]
    fn the_hash_is_the_usual_one() {
        assert_eq!(sha256(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }
}
