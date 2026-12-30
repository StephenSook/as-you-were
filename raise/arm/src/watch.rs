//! What raise-watch does each minute. A whole look starts some seventy programs and reads five hundred MiB, and on a slow
//! server that takes seconds from the machines. So it is made only when something of what it looks at has changed. A quiet
//! look counts no hash of a file: it asks the kernel, the module, the cards and raise-next, and holds the size, the times
//! and the number of each file against those before the last whole look. Once a day some of the quiet looks take a part of
//! the whole one with them, slowly: a drive can lose what is in a file, and the file looks as before.
//! Nothing here decides that this server is protected. Whoever finds a difference makes the whole look, and that says it.

use std::collections::BTreeMap;
use std::fs;
use std::io::{self, ErrorKind, Read};
use std::os::fd::AsRawFd;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, ExitStatus};
use std::time::{Duration, SystemTime};

use raise_first::keeps::Keeps;
use raise_first::processor;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::pace::{self, hex};
use crate::{gap, kernel, load, release, server};

/// What was found by the last whole look, and what it looked at.
const LOOKED: &str = "/run/raise/looked.json";
const ARM: &str = "/usr/lib/raise/arm.sh";
/// A unit of a person in the place of ours.
const THEIRS: &str = "/etc/systemd/system/raise-arm.service";
/// When raise/install/arm.sh made an image the last time.
const TRIED: &str = "/run/raise/tried";
/// Since when that is the one that would be made: from when on it was made, when that came to its end.
const MADE: &str = "/run/raise/made";
/// How `arm.sh same` ends while somebody else makes one.
const BUSY: i32 = 75;
const OTHER: &str = "somebody else had asked and got another answer";
const MINUTE: u64 = 60_000;
/// So often all of it is looked at though nothing has changed. The moment is drawn anew each time, so servers that started
/// together do not look together.
const DAY: u64 = 24 * 60 * MINUTE;
/// As long as this server is not protected. What is in the way can go away and leave no mark here.
const AGAIN: u64 = 10 * MINUTE;
/// The worker takes no answer that is older (virtax/worker/bin/src/second_linux.rs), so no look makes one new again
/// without asking.
const OLD: u64 = 5 * MINUTE;
/// So often a new image is made at most, and so often the log gets reasons that stay.
const HOUR: u64 = 60 * MINUTE;
/// When it got them the last time (raise/install/arm.sh).
const SAID: &str = "/run/raise/told";
/// raise-net says so often that its list is right (raise/net/src/follow.rs), or it does not look any more.
const FOLLOWED: &str = "/run/raise/followed";
const FRESH: u64 = MINUTE;
/// Locked for as long as that program runs.
const KEEPER: &str = "/keep/raise/net.lock";
/// Below a folder of units are folders of drop-ins, and no more. A link can lead back.
const DEEP: usize = 6;
/// Without this program systemd has none of our units after its next look at them (raise/install/generator.sh).
const HANGS_IN: &str = "usr/lib/systemd/system-generators/raise";
/// systemd looks into these folders before that one, and one of the same name there takes its place.
const INSTEAD: [&str; 3] = [
    "run/systemd/system-generators/raise",
    "etc/systemd/system-generators/raise",
    "usr/local/lib/systemd/system-generators/raise",
];
/// Units that a program made for this start. Each login puts one there too, and that is no service.
const TRANSIENT: &str = "run/systemd/transient";
const SERVICE: &str = ".service";

/// These three have a check of their own, and what they are about changes with each machine.
const MACHINES: &str = "the machines on the kept disk";
const TABLES: &str = "the tables of virtax's network";
const FOLLOWS: &str = "whether the list of the network is looked after";
/// Below the root.
const KEPT_MACHINES: &str = "keep/machines";
const PINNED: &str = "sys/fs/bpf";
const CRASHES: &str = "what is known of crashes";
/// These two are reasons, a line each, and nothing when all is right there.
const AT_ONCE: &str = "what can be asked at once";
const DRIVES: &str = "what the server's own system needs of its drives";

/// What a whole look depends on, by its name, and how it was.
type Marks = BTreeMap<String, String>;

#[derive(Debug, Clone, Default, Serialize, Deserialize)]
struct Looked {
    boot: String,
    /// When the last whole look was over.
    at_ms: u64,
    /// From when on all of it is looked at though nothing has changed, and how many parts of that are done. A whole look
    /// for another reason leaves both as they are: it does not make the image anew.
    due_ms: u64,
    parts: usize,
    /// From when on the reasons may be gone.
    #[serde(default)]
    again_ms: Option<u64>,
    /// Why the next look has to be a whole one, whatever the marks say.
    #[serde(default)]
    doubt: Option<String>,
    looks: Looks,
    lacks: Vec<String>,
    marks: Marks,
    /// What the image was made from the last time, and nothing when nobody knows. A new one is made at most once in an hour.
    made: String,
    /// Where the kernel has what it holds for a crash. To find it takes reading all of the kernel's names.
    #[serde(default)]
    held: Option<kernel::Held>,
}

/// The whole looks since the start, for `raise status`: each one takes some of this server's time.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Looks {
    pub whole: u64,
    /// When the last few of them were, in milliseconds since the start.
    recent: Vec<u64>,
    /// Why the last one was made.
    pub because: String,
}

/// So many whole looks in so short a time are not what a person did: something changes by itself.
const MANY: usize = 5;
const SHORT: u64 = HOUR / 2;

impl Looks {
    pub fn read() -> Option<Looks> {
        Looked::read(&load::boot().ok()?).map(|looked| looked.looks)
    }

    fn one_more(mut self, now: u64, because: String) -> Looks {
        self.recent.push(now);
        let old = self.recent.len().saturating_sub(MANY);
        self.recent.drain(..old);
        Looks { whole: self.whole + 1, because, ..self }
    }

    pub fn too_many(&self, now: u64) -> Option<String> {
        let first = self.recent.first().filter(|_| self.recent.len() == MANY)?;
        let ago = now.saturating_sub(*first);
        (ago < SHORT).then(|| {
            format!(
                "raise-watch has looked at everything {MANY} times in the last {} minutes, and each time takes some of \
                 this server's time. The last time it was because {}",
                ago.div_ceil(MINUTE),
                self.because
            )
        })
    }
}

impl Looked {
    fn read(boot: &str) -> Option<Looked> {
        let looked: Looked = serde_json::from_slice(&fs::read(LOOKED).ok()?).ok()?;
        (looked.boot == boot).then_some(looked)
    }

    /// Whether this moment has come. The clock cannot go back in one start.
    fn is_due(&self, at: u64, now: u64) -> bool {
        now >= at || now < self.at_ms
    }
}

/// Why the answer that is there now, and when it was found, cannot stand for another minute.
fn outdated(told: Option<&gap::Told>, lacks: &[String], now: u64) -> Option<&'static str> {
    match told {
        Some((_, others)) if others != lacks => Some(OTHER),
        Some(&(at, _)) if at <= now && now - at <= OLD => None,
        _ => Some("the answer from before was too old"),
    }
}

/// Whether this answer is the one that the look at everything ended with. Others give theirs at any time, and one of them can
/// have begun long before.
fn is_its_own(alone: bool, ended: Option<i32>, lacks: &[String]) -> bool {
    match ended {
        // In a second Linux that is alone it ends well with the reason that there is none behind it.
        Some(0) => alone || lacks.is_empty(),
        Some(1) => !lacks.is_empty(),
        // It was ended by somebody, or did not begin.
        _ => false,
    }
}

/// Whether a new image was compared with the one that is there, or put in its place, and all of that after this moment.
fn is_since(made: Option<&str>, asked: u64) -> bool {
    made.and_then(|at| at.trim().parse::<u64>().ok()).is_some_and(|at| at >= asked)
}

/// The names of what is not as it was.
fn changed<'a>(before: &'a Marks, now: &'a Marks) -> Vec<&'a str> {
    let names = before.keys().chain(now.keys().filter(|name| !before.contains_key(*name)));
    names.filter(|name| before.get(*name) != now.get(*name)).map(String::as_str).collect()
}

/// Why the marks from after a look do not belong to the answer that was found between these two.
fn doubt(before: &Marks, after: &Marks, lacks: &[String], stands: impl Fn(&str) -> bool) -> Option<String> {
    let wrong = |name: &&&str| before.get(**name).is_some_and(|reasons| !reasons.is_empty());
    if lacks.is_empty()
        && let Some(name) = [AT_ONCE, DRIVES].iter().find(wrong)
    {
        return Some(format!("something was wrong in {name} right before the last look at everything"));
    }
    let mut moved = changed(before, after);
    // As many machines as before can have been fewer when they were counted.
    if lacks.is_empty() && after.contains_key(MACHINES) && !moved.contains(&MACHINES) {
        moved.push(MACHINES);
    }
    let moved = moved.into_iter().find(|name| !stands(name))?;
    Some(format!("something changed in {moved} during the last look at everything"))
}

/// Whether a change of this is nothing new: the check that is about it finds what is known, and since these marks were taken
/// it has not changed again. Else what was found would belong to other marks than these.
fn stands(name: &str, marks: &Marks, lacks: &[String]) -> bool {
    let root = Path::new("/");
    let is_as_marked = |now: String| marks.get(name) == Some(&now);
    match name {
        MACHINES => is_known(lacks, &server::too_many()) && is_as_marked(machines(&root.join(KEPT_MACHINES))),
        TABLES => is_known(lacks, &server::network()) && is_as_marked(names(&root.join(PINNED))),
        // This one says only who looks after the list, and is asked again as long as nobody does.
        FOLLOWS => is_known(lacks, &server::network()),
        // What has no check of its own needs the whole look.
        _ => false,
    }
}

/// When all of it is looked at though nothing has changed. `drawn` is any number.
fn day(now: u64, drawn: u64) -> u64 {
    now + DAY / 2 + drawn % (DAY / 2)
}

/// `alone` is a second Linux that has no place yet for the next one. There nothing can be loaded, and nothing is looked at
/// but what is known of crashes. One that has a place is a server as any other, and its first look finds all marks new.
pub fn watch(alone: bool) -> ExitCode {
    server::look_begins();
    let (code, came_to_its_end) = looks(alone);
    if came_to_its_end {
        server::look_ends();
    }
    code
}

/// The same, and whether it came to its end: the look at everything can be ended by somebody, or not begin.
fn looks(alone: bool) -> (ExitCode, bool) {
    let usual = Share::now();
    Share::LAST.set();
    let boot = load::boot().unwrap_or_default();
    let last = Looked::read(&boot);
    let held = last.as_ref().and_then(|last| last.held).or_else(|| (!alone).then(kernel::Held::find)?.ok());
    // One that is alone has no image to make, and whoever put another unit in the place of ours makes one too.
    let is_ours = !alone && !Path::new(THEIRS).exists();
    // Before it is asked from what one would be made now.
    let asked = gap::now();
    let drives = || if alone { Ok(String::new()) } else { server::drives() };
    let look = |drives| if alone { crashes(Path::new("/")).into() } else { marks(held.as_ref(), drives) };
    let needed = drives();
    let made = if is_ours { made_from(Path::new("/"), needed.as_deref().unwrap_or_default()) } else { String::new() };
    let marks = look(&needed);
    let mut next = last.clone();
    let because = match next.as_mut() {
        None => "it was the first time since the start".into(),
        Some(next) => match quiet(next, &marks, &made, alone) {
            Ok(done) => return (done, true),
            Err(because) => because,
        },
    };
    // Now protection comes first.
    usual.set();
    // Before the look: whoever ends it with all of this unit leaves no word, and somebody else can say something meanwhile.
    if let Some(last) = last {
        keep(&Looked { doubt: Some("the last look at everything did not come to its end".into()), ..last });
    }
    // An answer from before this is none of this look, also when it is one that a quiet look gave a moment ago.
    let began = gap::now();
    let done = Command::new("bash").args([ARM, "watch"]).env(server::IN_A_LOOK, "1").status();
    let ended = done.as_ref().ok().and_then(ExitStatus::code);
    // Else it did not come to its end, or somebody else has said something else since.
    if let Some((at_ms, lacks)) = gap::told()
        && at_ms > began
        && is_its_own(alone, ended, &lacks)
    {
        let now = gap::now();
        // It can be too early for a new one, and who makes it can be ended. Then the image is still made from what it was.
        let old = is_ours && !is_since(fs::read_to_string(MADE).ok().as_deref(), asked);
        let after = look(&drives());
        let next = next.unwrap_or_else(|| Looked { due_ms: day(now, drawn()), ..Looked::default() });
        keep(&Looked {
            boot,
            at_ms: now,
            // One that is alone keeps its reason, and nothing can be done about it here.
            again_ms: (!lacks.is_empty() && !alone).then_some(now + AGAIN),
            // The look itself took some time, and what it found is of one moment in that.
            doubt: doubt(&marks, &after, &lacks, |name| stands(name, &after, &lacks)),
            looks: next.looks.one_more(now, because),
            made: if old { next.made } else { made },
            lacks,
            marks: after,
            held,
            ..next
        });
    }
    let code = match done {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(_) => ExitCode::FAILURE,
        Err(error) => {
            println!("{ARM}: {error}");
            ExitCode::FAILURE
        }
    };
    (code, matches!(ended, Some(0 | 1)))
}

/// How this look ends when a whole one is not needed, or why one is.
fn quiet(last: &mut Looked, marks: &Marks, made: &str, alone: bool) -> Result<ExitCode, String> {
    let now = gap::now();
    let right = last.lacks.is_empty();
    if let Some(doubt) = last.doubt.take() {
        return Err(doubt);
    }
    let changed = changed(&last.marks, marks);
    if let Some(name) = changed.iter().find(|name| !stands(name, marks, &last.lacks)) {
        return Err(format!("something changed in {name}"));
    }
    let told = gap::told();
    if let Some(why) = outdated(told.as_ref(), &last.lacks, gap::now()) {
        return Err(why.into());
    }
    if !right && (!younger(SAID, HOUR) || last.again_ms.is_some_and(|at| last.is_due(at, now))) {
        return Err("the reasons from before may be gone".into());
    }
    if last.made != made && !younger(TRIED, HOUR) {
        return Err("the image may be made from other drives or drivers than this server has now".into());
    }
    // Before a part of the daily look, which takes its time.
    match told.as_ref().map(gap::renew) {
        Some(Err(error)) => println!("{error}"),
        Some(Ok(true)) => {}
        _ => return Err(OTHER.into()),
    }
    let found = |what: &str| format!("the look of each day found this: {what}");
    let mut write = !changed.is_empty();
    if right && last.is_due(last.due_ms, now) {
        match part(last.parts) {
            Part::Right => last.parts += 1,
            // The whole look that comes now sees to it, and this part is done with that.
            Part::Wrong(reasons) => {
                // At once: that look takes some time, and can be ended before it says so itself.
                if let Err(error) = gap::tell(&reasons) {
                    println!("{error}");
                }
                last.parts += 1;
                return Err(found(&reasons.join("; ")));
            }
            Part::Other(why) => {
                // What is loaded is still as good as it was, so nobody is told.
                last.parts += 1;
                // The next one is made for this, and not for other drives. Until it is there the looks ask for it.
                last.made.clear();
                return Err(found(&why));
            }
            Part::Later => {}
            Part::Over => (last.parts, last.due_ms) = (0, day(now, drawn())),
        }
        write = true;
    }
    if write {
        last.marks = marks.clone();
        keep(last);
    }
    Ok(if alone || right { ExitCode::SUCCESS } else { ExitCode::FAILURE })
}

/// One part of the look that comes once a day. Together they are the whole look and a new image. What one of them finds,
/// the whole look says, so none needs to be fast.
enum Part {
    Right,
    Wrong(Vec<String>),
    /// A new image would be another one.
    Other(String),
    /// It could not be looked at now, and the next look asks again.
    Later,
    /// There are no more.
    Over,
}

impl From<Vec<String>> for Part {
    fn from(reasons: Vec<String>) -> Part {
        if reasons.is_empty() { Part::Right } else { Part::Wrong(reasons) }
    }
}

fn part(number: usize) -> Part {
    pace::slowly();
    let record = match load::record() {
        Ok(record) => record,
        Err(why) => return Part::Wrong(vec![why]),
    };
    let keeps = kept(&record);
    let mut checks = server::checks(keeps, record.network, server::System::Runs);
    if keeps == Keeps::Machines {
        checks.push(server::too_many);
    }
    match number.checked_sub(checks.len()) {
        None => checks[number]().into(),
        Some(0) => server::made_together(keeps).into(),
        Some(1) => load::whole(&record).into(),
        Some(2) => same_image(),
        Some(_) => Part::Over,
    }
}

/// Whether a new image would be the one that is there.
fn same_image() -> Part {
    // Whoever put another unit in the place of ours makes the image too.
    if Path::new(THEIRS).exists() {
        return Part::Right;
    }
    let why = match Command::new("bash").args([ARM, "same"]).output() {
        Ok(output) if output.status.success() => return Part::Right,
        Ok(output) if output.status.code() == Some(BUSY) => return Part::Later,
        Ok(output) => String::from_utf8_lossy(&output.stdout).trim().to_owned(),
        Err(error) => format!("{ARM}: {error}"),
    };
    // Else the whole look makes none in the hour after the last one, and says that all is right.
    // ignored: it may not be there, and then one is made too.
    drop(fs::remove_file(TRIED));
    Part::Other(why)
}

fn kept(record: &load::Record) -> Keeps {
    if record.keeps == Keeps::Connections.name() { Keeps::Connections } else { Keeps::Machines }
}

/// How much of a processor and of a drive this program gets when others want them too, and all that it starts from then on.
#[derive(Clone, Copy)]
struct Share {
    nice: libc::c_int,
    drive: libc::c_long,
}

impl Share {
    /// After everybody else.
    const LAST: Share = Share { nice: 19, drive: 3 << 13 };
    /// The kernel's word for one process, and 0 is this one.
    const PROCESS: libc::c_int = 1;

    fn now() -> Share {
        // SAFETY: numbers alone. Neither can fail for the program that asks, and -1 is a right answer of the first.
        unsafe {
            Share {
                nice: libc::getpriority(libc::PRIO_PROCESS, 0),
                drive: libc::syscall(libc::SYS_ioprio_get, Share::PROCESS, 0),
            }
        }
    }

    /// Nothing waits for this to work: a look that is slower or faster than it should be is still one.
    fn set(self) {
        // SAFETY: numbers alone.
        unsafe {
            libc::setpriority(libc::PRIO_PROCESS, 0, self.nice);
            libc::syscall(libc::SYS_ioprio_set, Share::PROCESS, 0, self.drive);
        }
    }
}

fn keep(looked: &Looked) {
    let text = serde_json::to_vec(looked).unwrap_or_default();
    if let Err(error) = load::write(Path::new(LOOKED), &text) {
        println!("{LOOKED}: {error}");
    }
}

fn drawn() -> u64 {
    let mut bytes = [0; 8];
    // Without it all whole looks come after half a day.
    fs::File::open("/dev/urandom")
        .and_then(|mut file| file.read_exact(&mut bytes))
        .map_or(0, |()| u64::from_le_bytes(bytes))
}

fn written(file: &str) -> Option<SystemTime> {
    fs::metadata(file).and_then(|file| file.modified()).ok()
}

fn younger(file: &str, than: u64) -> bool {
    written(file)
        .is_some_and(|at| SystemTime::now().duration_since(at).unwrap_or(Duration::ZERO) < Duration::from_millis(than))
}

/// Whether a check says what the last whole look found. When it has nothing to say, a reason from it may be gone.
fn is_known(lacks: &[String], said: &[String]) -> bool {
    said.is_empty() == lacks.is_empty() && said.iter().all(|why| lacks.contains(why))
}

fn marks(held: Option<&kernel::Held>, drives: &Result<String, Vec<String>>) -> Marks {
    let root = Path::new("/");
    let record = load::record();
    let keeps = record.as_ref().map_or(Keeps::Machines, kept);
    let mut at_once = match &record {
        Ok(record) => load::at_once(record),
        Err(why) => vec![why.clone()],
    };
    at_once.extend(server::at_once(keeps));
    at_once.extend(server::no_room());
    at_once.extend(server::worn());
    if keeps == Keeps::Machines {
        at_once.extend(server::untold().or_else(server::unwritten));
    }
    let drives = drives.as_ref().err().map_or_else(String::new, |reasons| reasons.join("\n"));
    let mut marks: Marks = [(AT_ONCE.to_owned(), at_once.join("\n")), (DRIVES.to_owned(), drives)].into();
    marks.extend(files(root));
    if let Ok(record) = &record {
        let mut hash = Sha256::new();
        [&record.kernel.path, &record.initramfs.path].into_iter().for_each(|file| tree(file, 0, &mut hash));
        marks.insert("the files that were loaded".into(), hex(hash));
    }
    marks.extend(crashes(root));
    let settings = processor::settings(Path::new(processor::MODULES));
    marks.insert("the settings of KVM".into(), settings.map_or_else(|why| why, |settings| settings.join(" ")));
    marks.insert("what runs of virtax".into(), running(&root.join("proc")));
    let ranges = record.as_ref().map_or(&[][..], |record| &record.ranges);
    let image = held.ok_or_else(|| "it cannot be found".to_owned()).and_then(|held| load::mark(held, ranges));
    // One that cannot be read is no mark: then each look is a whole one, and says why.
    marks.insert("the second Linux in memory".into(), image.unwrap_or_else(|why| format!("{why} {}", gap::now())));
    if keeps == Keeps::Connections || record.is_ok_and(|record| record.network) {
        let followed = fs::read_to_string(FOLLOWED).ok().filter(|_| is_locked(Path::new(KEEPER)));
        let followed = followed.and_then(|at| at.trim().parse().ok());
        marks.insert(FOLLOWS.into(), follows(followed, gap::now()));
    }
    marks
}

/// A list that nobody says he looked after needs to be looked at each time.
fn follows(at: Option<u64>, now: u64) -> String {
    match at {
        Some(at) if at <= now && now - at < FRESH => "yes".into(),
        _ => format!("not at {now}"),
    }
}

/// Whether a program that may write holds this file. What cannot be asked is not held.
fn is_locked(file: &Path) -> bool {
    let Ok(file) = fs::File::open(file) else { return false };
    // SAFETY: numbers alone, and all of them may be 0: the whole file.
    let mut asked: libc::flock = unsafe { std::mem::zeroed() };
    asked.l_type = libc::F_RDLCK as libc::c_short;
    // SAFETY: the file is open, and the kernel writes one such structure.
    let done = unsafe { libc::fcntl(file.as_raw_fd(), libc::F_OFD_GETLK, &raw mut asked) };
    done == 0 && i32::from(asked.l_type) == libc::F_WRLCK
}

/// The files that a whole look reads, or whose names it needs.
fn files(root: &Path) -> Marks {
    let of = |paths: &[&str]| {
        let mut hash = Sha256::new();
        for path in paths {
            tree(&root.join(path), DEEP, &mut hash);
        }
        hex(hash)
    };
    let text = |path: &str| fs::read_to_string(root.join(path)).unwrap_or_else(|error| unread(&error));
    // Those of this folder whose names are like that, and what is in them.
    let named = |folder: &str, like: fn(&str) -> bool| {
        let mut hash = Sha256::new();
        match inside(&root.join(folder)) {
            Ok(names) => names.iter().filter(|name| like(&last(name))).for_each(|name| tree(name, 1, &mut hash)),
            Err(why) => add(&mut hash, why.as_bytes()),
        }
        hex(hash)
    };
    [
        ("this program and all beside it", of(&["usr/lib/raise"])),
        (
            "the units of systemd",
            of(&[
                "etc/systemd/system",
                "run/systemd/system",
                "usr/lib/systemd/system",
                "run/systemd/generator",
                HANGS_IN,
            ]) + &of(&INSTEAD)
                + &named(TRANSIENT, |name| name.contains(SERVICE)),
        ),
        ("the rules of udev", of(&["etc/udev/rules.d", "usr/lib/udev/rules.d"])),
        ("the programs of virtax", named("usr/local/bin", |name| name.starts_with("virtax"))),
        ("what is installed of virtax", named("var/lib/virtax", |name| name.starts_with("installed-server-version"))),
        (
            "what was written down here",
            of(&[
                "run/raise/load.json",
                "run/raise/refused",
                "run/raise/early",
                "run/raise/unready",
                "var/lib/raise/areas",
                "boot/grub/grubenv",
            ]),
        ),
        ("the drives", drives(root)),
        ("the processors", text("sys/devices/system/cpu/online") + &text("sys/devices/system/cpu/present")),
        (
            "the kept disk",
            fs::metadata(root.join("keep"))
                .map_or_else(|error| unread(&error), |keep| format!("{:o} {} {}", keep.mode(), keep.uid(), keep.gid())),
        ),
        (MACHINES, machines(&root.join(KEPT_MACHINES))),
        (TABLES, names(&root.join(PINNED))),
    ]
    .map(|(name, mark)| (name.to_owned(), mark))
    .into()
}

/// Why a file or a folder says nothing. What is not there is not there, and what cannot be read for another reason is never
/// as it was: each look is a whole one then, and that says what is wrong.
fn unread(error: &io::Error) -> String {
    match error.kind() {
        ErrorKind::NotFound => "not there".into(),
        _ => format!("{error} at {}", gap::now()),
    }
}

/// So the kernel answers for a process that ends in this moment.
fn is_gone(error: &io::Error) -> bool {
    error.kind() == ErrorKind::NotFound || error.raw_os_error() == Some(libc::ESRCH)
}

/// What this folder has, in the order of the names. One that is not there has nothing.
fn inside(folder: &Path) -> Result<Vec<PathBuf>, String> {
    let all = match fs::read_dir(folder) {
        Err(error) if error.kind() == ErrorKind::NotFound => return Ok(Vec::new()),
        all => all.and_then(|all| all.map(|entry| entry.map(|entry| entry.path())).collect::<io::Result<Vec<_>>>()),
    };
    let mut all = all.map_err(|error| unread(&error))?;
    all.sort();
    Ok(all)
}

/// Whether this folder has that. A file in the place of the folder has nothing.
fn has(folder: &Path, name: &str) -> io::Result<bool> {
    match folder.join(name).try_exists() {
        Err(error) if error.kind() == ErrorKind::NotADirectory => Ok(false),
        there => there,
    }
}

fn last(path: &Path) -> String {
    path.file_name().unwrap_or_default().to_string_lossy().into_owned()
}

/// How many machines have a folder here. One that is being taken away has a name with a dot before it.
fn machines(folder: &Path) -> String {
    let count = || {
        let mut count = 0;
        for machine in inside(folder)?.iter().filter(|machine| !last(machine).starts_with('.')) {
            count += usize::from(has(machine, "order").map_err(|error| unread(&error))?);
        }
        Ok(count.to_string())
    };
    count().unwrap_or_else(|why| why)
}

/// What is mounted here from a drive. What lies on none has nothing to do with the server's own system.
fn drives(root: &Path) -> String {
    let mounts = match fs::read_to_string(root.join("proc/self/mountinfo")) {
        Ok(mounts) => mounts,
        Err(error) => return unread(&error),
    };
    let mounts = mounts.lines().filter(|line| line.split_once(" - ").is_some_and(|(_, on)| on.contains(" /dev/")));
    mounts.map(|line| format!("{line}\n")).collect()
}

/// What `raise status` says of a crash comes from these. The kept disk can be made anew, so `arm.sh remember` copies what
/// has to outlive it to the server's own drive.
fn crashes(root: &Path) -> [(String, String); 1] {
    let mut hash = Sha256::new();
    for folder in ["keep/raise", "var/lib/raise"] {
        for file in ["wakes.jsonl", "went.json", "words.json", "crashes.jsonl"] {
            tree(&root.join(folder).join(file), 0, &mut hash);
        }
    }
    [(CRASHES.to_owned(), hex(hash))]
}

/// What the image is made from and is neither ours nor virtax's: the drives, and the drivers for them and for the cards.
/// `needed` is what the second Linux has to know of the drives: in a RAID each of them can be another one, and all else is
/// as it was. The image has some programs of this server too. An older one of them goes on working there, so the look of
/// each day is early enough for these.
fn made_from(root: &Path, needed: &str) -> String {
    let mut hash = Sha256::new();
    add(&mut hash, needed.as_bytes());
    add(&mut hash, drives(root).as_bytes());
    let release = load::release().unwrap_or_default();
    tree(&root.join("lib/modules").join(release).join("modules.dep"), 0, &mut hash);
    for (folder, sign) in [("sys/module", "initstate"), ("sys/class/net", "device")] {
        match inside(&root.join(folder)) {
            Ok(names) => names.iter().for_each(|name| match has(name, sign) {
                Ok(false) => {}
                Ok(true) => add(&mut hash, name.as_os_str().as_encoded_bytes()),
                Err(error) => add(&mut hash, unread(&error).as_bytes()),
            }),
            Err(why) => add(&mut hash, why.as_bytes()),
        }
    }
    hex(hash)
}

/// The programs of virtax that run as root. Each monitor runs from the same file, and one more of them is nothing new. The
/// worker starts other programs too, and between fork and exec each of them has the worker's own file.
fn running(processes: &Path) -> String {
    let mut found = Vec::new();
    let there = match fs::read_dir(processes) {
        Ok(there) => there,
        Err(error) => return unread(&error),
    };
    for process in there {
        let process = match process {
            Ok(process) => process,
            Err(error) => return unread(&error),
        };
        let (path, number) = (process.path(), process.file_name().to_string_lossy().into_owned());
        // The kernel has files there too.
        if !number.bytes().all(|sign| sign.is_ascii_digit()) {
            continue;
        }
        let program = match fs::read_link(path.join("exe")) {
            Ok(program) => program,
            // A part of the kernel has none, and what has just ended neither.
            Err(error) if is_gone(&error) => continue,
            Err(error) => return unread(&error),
        };
        let program = program.to_string_lossy().into_owned();
        let name = program.strip_suffix(" (deleted)").unwrap_or(&program).rsplit('/').next().unwrap_or_default();
        if !name.starts_with("virtax-") || release::by_another(&path) {
            continue;
        }
        // Not of the link itself: the kernel makes that anew whenever it likes.
        let file = match fs::metadata(path.join("exe")) {
            Ok(file) => file,
            Err(error) if is_gone(&error) => continue,
            Err(error) => return unread(&error),
        };
        let [parent, started] = stat(&path);
        found.push((number, parent, started, format!("{name} {}", as_it_is(&file)), name == "virtax-vmm"));
    }
    let is_new = |parent: &str, file: &str| !found.iter().any(|(number, _, _, of, _)| number == parent && of == file);
    let mut all: Vec<_> = found
        .iter()
        .filter(|(_, parent, _, file, _)| is_new(parent, file))
        .map(|(number, _, started, file, many)| if *many { file.clone() } else { format!("{file} {number} {started}") })
        .collect();
    all.sort();
    all.dedup();
    all.join("\n")
}

/// The number of the process that started this one, and when that was in the kernel's own count: the number of a process can
/// be given to another one later.
fn stat(process: &Path) -> [String; 2] {
    let stat = fs::read(process.join("stat")).unwrap_or_default();
    let stat = String::from_utf8_lossy(&stat);
    // The name of the process stands before these, and can have spaces and brackets.
    let words: Vec<_> = stat.rsplit_once(')').map(|(_, rest)| rest.split_whitespace().collect()).unwrap_or_default();
    [1, 19].map(|at| (*words.get(at).unwrap_or(&"?")).to_owned())
}

/// Every name below this folder with its number. What is pinned there has no times that mean anything.
fn names(folder: &Path) -> String {
    fn below(folder: &Path, deep: usize, all: &mut Vec<String>) {
        let names = inside(folder).unwrap_or_else(|why| {
            all.push(why);
            Vec::new()
        });
        for name in names {
            let there = name.symlink_metadata();
            let number = there.as_ref().map_or_else(unread, |there| there.ino().to_string());
            all.push(format!("{} {number}", name.display()));
            if deep > 0 && there.is_ok_and(|there| there.is_dir()) {
                below(&name, deep - 1, all);
            }
        }
    }
    let mut all = Vec::new();
    below(folder, DEEP, &mut all);
    let mut hash = Sha256::new();
    all.iter().for_each(|line| add(&mut hash, line.as_bytes()));
    hex(hash)
}

/// A file, or a folder and what is in it. A link counts with what it leads to.
fn tree(path: &Path, deep: usize, hash: &mut Sha256) {
    add(hash, path.as_os_str().as_encoded_bytes());
    add(hash, mark(path).as_bytes());
    if deep == 0 || !path.is_dir() {
        return;
    }
    match inside(path) {
        Ok(names) => names.iter().for_each(|name| tree(name, deep - 1, hash)),
        Err(why) => add(hash, why.as_bytes()),
    }
}

/// Nobody can set the last one of a file's times: it is when the kernel wrote to it or to what it knows of it.
fn mark(path: &Path) -> String {
    let link = path
        .symlink_metadata()
        .ok()
        .filter(|link| link.is_symlink())
        .map(|link| (link.ino(), link.ctime(), link.ctime_nsec()));
    match fs::metadata(path) {
        // When something came or went in a folder does not matter: what is there now has its own marks.
        Ok(folder) if folder.is_dir() => format!("{link:?} {} {} {}", folder.dev(), folder.ino(), folder.mode()),
        Ok(file) => format!("{link:?} {}", as_it_is(&file)),
        Err(error) => format!("{link:?} {}", unread(&error)),
    }
}

fn as_it_is(file: &fs::Metadata) -> String {
    format!(
        "{} {} {} {} {}.{:09} {}.{:09}",
        file.dev(),
        file.ino(),
        file.mode(),
        file.size(),
        file.mtime(),
        file.mtime_nsec(),
        file.ctime(),
        file.ctime_nsec()
    )
}

/// With its length before it, so that two texts never look like two others.
fn add(hash: &mut Sha256, text: &[u8]) {
    hash.update((text.len() as u64).to_le_bytes());
    hash.update(text);
}

#[cfg(test)]
mod tests {
    use std::fs::File;
    use std::os::unix::fs::symlink;

    use super::*;

    /// Files of a server below a folder of this test.
    fn server(name: &str) -> PathBuf {
        let root = std::env::temp_dir().join(format!("raise-watch-{name}-{}", std::process::id()));
        for folder in ["usr/lib/raise/units", "etc/systemd/system/a.service.d", "usr/local/bin", "keep/machines/web"] {
            fs::create_dir_all(root.join(folder)).expect(folder);
        }
        for folder in ["var/lib/virtax", "usr/lib/systemd/system-generators", TRANSIENT] {
            fs::create_dir_all(root.join(folder)).expect(folder);
        }
        for file in [
            "usr/lib/raise/kept.sh",
            "usr/local/bin/virtax-worker",
            "var/lib/virtax/installed-server-version-worker",
            "keep/machines/web/order",
            HANGS_IN,
        ] {
            fs::write(root.join(file), "right").expect(file);
        }
        root
    }

    /// The names of the marks that a change makes other ones.
    fn seen(root: &Path, change: impl FnOnce(&Path)) -> Vec<String> {
        let before = files(root);
        change(root);
        changed(&before, &files(root)).into_iter().map(str::to_owned).collect()
    }

    #[test]
    fn a_change_is_seen_under_its_name() {
        let root = server("changes");
        assert_eq!(seen(&root, |_| {}), [""; 0]);
        let ours = "this program and all beside it";
        assert_eq!(seen(&root, |root| fs::write(root.join("usr/lib/raise/units/new"), "").expect("new")), [ours]);
        assert_eq!(seen(&root, |root| fs::remove_file(root.join("usr/lib/raise/units/new")).expect("gone")), [ours]);
        assert_eq!(
            seen(&root, |root| fs::write(root.join("etc/systemd/system/a.service.d/b.conf"), "").expect("a drop-in")),
            ["the units of systemd"]
        );
        assert_eq!(seen(&root, |root| fs::remove_file(root.join(HANGS_IN)).expect("gone")), ["the units of systemd"]);
        for other in INSTEAD {
            let folder = root.join(other).parent().expect("a folder").to_owned();
            assert_eq!(seen(&root, |_| fs::create_dir_all(&folder).expect("a folder")), [""; 0]);
            // A link to nothing hides ours too: that is how systemd is told to leave one out.
            assert_eq!(
                seen(&root, |root| symlink("/dev/null", root.join(other)).expect("a link")),
                ["the units of systemd"]
            );
        }
        assert_eq!(
            seen(&root, |root| symlink("/nowhere", root.join("usr/local/bin/virtax-vmm")).expect("a link")),
            ["the programs of virtax"]
        );
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn a_new_word_on_a_crash_is_seen() {
        let root = server("crashes");
        for folder in ["keep/raise", "var/lib/raise"] {
            fs::create_dir_all(root.join(folder)).expect(folder);
            for file in ["wakes.jsonl", "went.json", "words.json", "crashes.jsonl"] {
                let before = crashes(&root);
                assert_eq!(crashes(&root), before);
                fs::write(root.join(folder).join(file), "{}").expect(file);
                assert_ne!(crashes(&root), before, "{folder}/{file}");
            }
        }
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn another_file_under_the_name_of_a_program_of_virtax_is_seen() {
        let root = server("replaced");
        let other = |root: &Path| {
            fs::write(root.join("other"), "right").expect("one as long as that");
            fs::rename(root.join("other"), root.join("usr/local/bin/virtax-worker")).expect("in its place");
        };
        assert_eq!(seen(&root, other), ["the programs of virtax"]);
        let empty = |root: &Path| {
            fs::write(root.join("var/lib/virtax/installed-server-version-worker"), "").expect("nothing in it");
        };
        assert_eq!(seen(&root, empty), ["what is installed of virtax"]);
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn a_service_of_this_start_is_seen_and_a_login_is_none() {
        let root = server("transient");
        let made = |name: &str| {
            let file = root.join(TRANSIENT).join(name);
            seen(&root, |_| fs::write(file, "").expect(name))
        };
        assert_eq!(made("session-7.scope"), [""; 0]);
        assert_eq!(made("virtax-worker.service"), ["the units of systemd"]);
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn a_program_that_starts_another_one_is_still_one() {
        let root = server("running");
        let start = |number: u32, parent: u32, program: &Path| {
            let process = root.join("proc").join(number.to_string());
            fs::create_dir_all(&process).expect("a process");
            symlink(program, process.join("exe")).expect("what it runs");
            fs::write(process.join("status"), "Name:\tx\nUid:\t0\t0\t0\t0\n").expect("whose it is");
            let later = vec!["0"; 17].join(" ");
            fs::write(process.join("stat"), format!("{number} (a) b) S {parent} {later} {} 0", number * 10))
                .expect("stat");
        };
        let worker = root.join("usr/local/bin/virtax-worker");
        start(7, 1, &worker);
        // Beside the processes the kernel has files there.
        fs::write(root.join("proc/cmdline"), "quiet").expect("a file");
        let one = running(&root.join("proc"));
        assert_eq!(one.lines().filter(|line| line.starts_with("virtax-worker ")).count(), 1, "{one}");
        // Between fork and exec it has the worker's program for a moment.
        start(8, 7, &worker);
        assert_eq!(running(&root.join("proc")), one);
        // These two are none of that: a second worker, and another file that the worker has started.
        start(9, 1, &worker);
        assert_eq!(running(&root.join("proc")).lines().count(), 2);
        let other = root.join("other/virtax-worker");
        fs::create_dir_all(root.join("other")).and_then(|()| fs::write(&other, "wrong")).expect("another one");
        start(10, 7, &other);
        assert_eq!(running(&root.join("proc")).lines().count(), 3);
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn what_cannot_be_read_is_never_as_before() {
        let root = server("unread");
        let wait = || std::thread::sleep(Duration::from_millis(3));
        assert_eq!(seen(&root, |_| wait()), [""; 0]);
        // Not there is an answer, and both of these are none: a link that leads to itself, and a file in a folder's place.
        let circle = root.join("usr/local/bin/virtax-vmm");
        symlink(&circle, &circle).expect("a circle");
        assert_eq!(seen(&root, |_| wait()), ["the programs of virtax"]);
        fs::remove_file(circle).expect("the circle");
        fs::remove_dir_all(root.join("keep/machines")).expect("the machines");
        assert_eq!(seen(&root, |_| wait()), [""; 0]);
        fs::write(root.join("keep/machines"), "").expect("a file");
        assert_eq!(seen(&root, |_| wait()), [MACHINES]);
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn marks_belong_to_an_answer_only_when_they_are_the_same_after_it() {
        let words = |words: &[&str]| words.iter().map(|word| (*word).to_owned()).collect::<Vec<_>>();
        let marks = |at_once: &str, machines: &str| -> Marks {
            [(AT_ONCE, at_once), (MACHINES, machines), ("the drives", "one")]
                .map(|(name, mark)| (name.to_owned(), mark.to_owned()))
                .into()
        };
        let machines = |name: &str| name == MACHINES;
        let (right, wrong) = (marks("", "1"), marks("a switch is off", "1"));
        assert_eq!(doubt(&right, &right, &[], machines), None);
        assert_eq!(doubt(&wrong, &wrong, &words(&["a switch is off"]), |_| false), None);
        // Off before, on when it was asked, and off again.
        assert!(doubt(&wrong, &wrong, &[], machines).is_some_and(|why| why.contains(AT_ONCE)));
        let mut later = right.clone();
        later.insert("the drives".into(), "two".into());
        assert!(doubt(&right, &later, &[], machines).is_some_and(|why| why.contains("the drives")));
        // A machine more is nothing new as long as its check has nothing to say.
        assert_eq!(doubt(&right, &marks("", "2"), &[], machines), None);
        assert!(doubt(&right, &marks("", "2"), &[], |_| false).is_some());
        // One was away when they were counted, and is back.
        assert!(doubt(&right, &right, &[], |_| false).is_some_and(|why| why.contains(MACHINES)));
    }

    #[test]
    fn an_answer_that_somebody_else_gave_is_not_that_of_the_look() {
        let no = ["one".to_owned()];
        assert!(is_its_own(false, Some(0), &[]) && is_its_own(false, Some(1), &no));
        // Somebody had looked before a change and wrote it down after the look had seen that, and the other way round.
        assert!(!is_its_own(false, Some(1), &[]) && !is_its_own(false, Some(0), &no));
        // It was ended after its first answer.
        for lacks in [&[][..], &no] {
            assert!(!is_its_own(false, None, lacks) && !is_its_own(true, None, lacks));
        }
        assert!(is_its_own(true, Some(0), &no));
    }

    #[test]
    fn an_image_counts_only_when_all_of_it_was_made_in_this_look() {
        assert!(is_since(Some("700\n"), 700) && is_since(Some("701\n"), 700));
        // It was made before, or nobody has said that it was, or who said it was ended in the middle of the word.
        assert!(!is_since(Some("699\n"), 700) && !is_since(None, 700) && !is_since(Some(""), 700));
    }

    #[test]
    fn another_drive_in_a_raid_makes_the_image_another_one() {
        let root = server("raid");
        assert_eq!(made_from(&root, "one, two"), made_from(&root, "one, two"));
        assert_ne!(made_from(&root, "one, two"), made_from(&root, "one, three"));
        // The kernel has files between these folders too, as bonding_masters, and what they say is no driver.
        let module = root.join("sys/module");
        fs::create_dir_all(module.join("nvme")).expect("a module");
        fs::write(module.join("compression"), "zstd").expect("a file");
        let before = made_from(&root, "");
        std::thread::sleep(Duration::from_millis(5));
        assert_eq!(made_from(&root, ""), before);
        fs::write(module.join("nvme/initstate"), "live").expect("it is loaded");
        assert_ne!(made_from(&root, ""), before);
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn an_answer_stands_only_as_long_as_the_worker_takes_it() {
        let lacks = vec!["one".to_owned()];
        let told = |at: u64| Some((at, lacks.clone()));
        let now = 2 * OLD;
        assert_eq!([now, now - OLD].map(|at| outdated(told(at).as_ref(), &lacks, now)), [None; 2]);
        for (told, lacks) in
            [(told(now - OLD - 1), &lacks[..]), (told(now + 1), &lacks), (None, &lacks), (told(now), &[])]
        {
            assert!(outdated(told.as_ref(), lacks, now).is_some());
        }
    }

    #[test]
    fn a_file_with_its_old_size_and_time_is_another_one() {
        let root = server("same");
        let changed = seen(&root, |root| {
            let file = root.join("usr/lib/raise/kept.sh");
            let time = fs::metadata(&file).and_then(|file| file.modified()).expect("its time");
            // The kernel's own time of a change goes on in steps of some milliseconds.
            std::thread::sleep(Duration::from_millis(20));
            fs::write(&file, "wrong").expect("as long as before");
            File::options()
                .write(true)
                .open(&file)
                .and_then(|file| file.set_modified(time))
                .expect("the time from before");
        });
        assert_eq!(changed, ["this program and all beside it"]);
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn only_the_number_of_machines_counts() {
        let root = server("machines");
        let more = |name: &str| {
            let folder = root.join("keep/machines").join(name);
            fs::create_dir(&folder).and_then(|()| fs::write(folder.join("order"), "")).expect(name);
        };
        assert_eq!(seen(&root, |_| more("two")), [MACHINES]);
        assert_eq!(seen(&root, |_| more(".three")), [""; 0]);
        assert_eq!(
            seen(&root, |root| {
                fs::remove_dir_all(root.join("keep/machines/two")).expect("two");
                more("four");
            }),
            [""; 0]
        );
        fs::remove_dir_all(root).expect("the folder of this test");
    }

    #[test]
    fn a_whole_look_comes_after_a_time_that_is_another_one_each_time() {
        let now = 5 * MINUTE;
        for drawn in [0, 1, DAY, u64::MAX] {
            let after = day(now, drawn) - now;
            assert!((DAY / 2..DAY).contains(&after), "{drawn}: {after}");
        }
        assert_ne!(day(now, 0), day(now, 1));
        let looked = Looked { at_ms: now, ..Looked::default() };
        assert_eq!([now - 1, now, now + 9, now + 10].map(|at| looked.is_due(now + 10, at)), [true, false, false, true]);
    }

    #[test]
    fn a_change_that_brings_and_takes_no_reason_is_known() {
        let words = |words: &[&str]| words.iter().map(|word| (*word).to_owned()).collect::<Vec<_>>();
        assert!(is_known(&[], &[]));
        assert!(is_known(&words(&["one", "two"]), &words(&["two"])));
        assert!(!is_known(&[], &words(&["two"])));
        assert!(!is_known(&words(&["one"]), &words(&["one", "two"])));
        // The reason can have been this one.
        assert!(!is_known(&words(&["one"]), &[]));
    }

    #[test]
    fn many_whole_looks_in_a_short_time_are_named_with_their_reason() {
        let looks = |times: &[u64]| {
            times.iter().fold(Looks::default(), |looks, at| looks.one_more(at * MINUTE, format!("of {at}")))
        };
        let said = |times: &[u64], now: u64| looks(times).too_many(now * MINUTE);
        assert_eq!(said(&[1, 2, 3, 4], 4), None);
        let named = said(&[1, 2, 3, 4, 5], 6).expect("five in five minutes");
        assert!(named.contains("5 times in the last 5 minutes") && named.ends_with("because of 5"), "{named}");
        assert_eq!(said(&[1, 2, 3, 4, 5], 31), None);
        // Reasons that stay bring one each ten minutes.
        assert_eq!(said(&[2, 12, 22, 32, 42, 52, 62], 62), None);
        assert!(said(&[2, 60, 61, 62, 63, 64], 64).is_some());
        assert_eq!(looks(&[2, 60, 61, 62, 63, 64, 65]).whole, 7);
    }

    #[test]
    fn a_list_that_nobody_looks_after_is_never_as_before() {
        assert_eq!(follows(Some(100), 100), follows(Some(200), 200 + FRESH - 1));
        assert_ne!(follows(Some(100), 100 + FRESH), follows(Some(100), 101 + FRESH));
        assert_ne!(follows(None, 1), follows(None, 2));
        // From a clock that this server does not have.
        assert_ne!(follows(Some(9), 1), follows(Some(1), 1));
    }

    #[test]
    fn a_file_is_locked_only_while_another_one_may_write_it() {
        let file = std::env::temp_dir().join(format!("raise-watch-lock-{}", std::process::id()));
        assert!(!is_locked(&file));
        let keeper = File::create(&file).expect("the file");
        assert!(!is_locked(&file));
        let lock = |kind: libc::c_int| {
            // SAFETY: numbers alone, and all of them may be 0.
            let mut asked: libc::flock = unsafe { std::mem::zeroed() };
            asked.l_type = kind as libc::c_short;
            // SAFETY: an open file, and the kernel reads one such structure.
            assert_eq!(unsafe { libc::fcntl(keeper.as_raw_fd(), libc::F_OFD_SETLK, &raw mut asked) }, 0);
        };
        lock(libc::F_WRLCK);
        assert!(is_locked(&file));
        lock(libc::F_UNLCK);
        assert!(!is_locked(&file));
        fs::remove_file(file).expect("the file of this test");
    }
}
