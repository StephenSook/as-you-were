//! What goes on with the machines of a server whose Linux crashed. The first program of the second Linux (raise/first)
//! runs it once nobody can write into their memory any more, and starts the server's own system beside the machines
//! when it ends well. On a server without a machine it brings back the network alone, for the connections that go through
//! it. As `/mount` it only mounts that system, for a server on which no machine goes on.

mod bare;
mod cause;
mod door;
mod drive;
mod files;
mod grow;
mod machines;
mod processors;
mod programs;
mod raid;
mod ready;
mod steps;
mod whole;
mod words;

use cause::Cause;
use drive::{REAL, SETTING, Setting};
use files::Files;
use machines::{Back, Way};
use programs::MACHINES;
use raise_first::order::Order;
use raise_first::{consoles, host};
use raise_state::record::Record;
use raise_state::room::Room;
use raise_state::state;
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{PermissionsExt, symlink};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitCode, ExitStatus};
use std::sync::Arc;
use std::time::{Duration, Instant};
use steps::Steps;
use tokio::sync::watch;
use virtax_host_module::Control;
use virtax_machine::Bytes;

const USAGE: &str = "usage: raise-next check\n\
                     Whether this server's own system could be brought back in the second Linux: one line with what \
                     that has to know of its drives, or one that says why not.\n\
                     usage: raise-next image <folder>\n\
                     It puts this program and what it has to know of this server into a folder for the image of the \
                     second Linux\n(raise/image/build.sh --add <folder>), and prints the drivers that the image needs \
                     for it.\n\
                     usage: raise-next unprotected\n\
                     The machines that run in this server and that a crash would end, one in a line, with a tab before \
                     the reason. Then \"monitor\" and the process of each one that does not say which machine it \
                     has, and why.\n\
                     usage: raise-next region\n\
                     How many bytes the kept region has left, and how many its machines may still take of it. Nothing \
                     where no region is kept.";
const PROCESSES: &str = "/proc";
/// Where virtax's module says whose processors a crash would write down.
const WRITTEN: &str = "/sys/module/virtax_host/parameters/crash_kept";
/// Brings the network back (raise/net), and what it goes by. Its two outputs go into the file.
const NET: &str = "/bin/raise-net";
const NET_FILE: &str = "/keep/raise/net.json";
const NET_LOG: &str = "/run/raise/net.txt";
const NETWORK: &str = "the network is there";
/// One line for each time a second Linux woke up. The first program has written this one down before it starts this program.
const WAKES: &str = "/keep/raise/wakes.jsonl";
/// Why this program did not bring back what this server is kept for. The first program takes it into its own reason, as
/// that is what stays when the server starts again.
const WHY: &str = "/run/raise/why";
/// How many bytes such a reason may have, and how much of the end of the network's log is read: it has a line for each
/// machine that was left out.
const WHY_MOST: usize = 4000;
const NET_END: u64 = 256 << 10;
/// What the server's own system shares with this one. The first program takes the same along when it goes over there.
const ALONG: [&str; 5] = ["/dev", "/proc", "/sys", "/run", "/keep"];
/// The first program's word for what this server is kept for, and the one for a server that has no worker.
const KEEPS: &str = "RAISE_KEEPS";
const CONNECTIONS: &str = "connections";
/// And the boot id of the Linux that died, which is empty when nobody knows it.
const BOOT: &str = "RAISE_BOOT";
/// How long one step of a machine may take.
const PATIENCE: Duration = Duration::from_secs(30);
/// How long the network's program may take, and how much longer for each tap. It took 0.6 s for two taps, and 2.5 s for
/// eleven on a server that did much else. But it waits up to 10 s itself for a card that its driver finds late, and has
/// all its other work beside that. A network that comes late still has its connections, while one that was ended has none.
const NETWORK_PATIENCE: Duration = Duration::from_secs(20);
const TAP_PATIENCE: Duration = Duration::from_millis(200);
/// How long the list of this start may still take once the rest is done: so long the server's own system waits for it at
/// most. The kernel walks over all rows of virtax's tables for it, which took 8 ms to 1.1 s in the lists of results/, and
/// it runs beside the rest. One that takes longer is ended, and then mostly the list of the start that crashed stays.
const TAKE_PATIENCE: Duration = Duration::from_secs(2);
/// The steps' word for it, and the beginning of the one when it was not written.
const TAKEN: &str = "this start's list of the network is written";
const NOT_TAKEN: &str = "this start's list of the network is not written";
/// How long this program waits for what only a kernel that is stuck does not do at once.
const AT_ONCE: Duration = Duration::from_secs(1);

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let name = Path::new(words.first().unwrap_or(&"")).file_name().unwrap_or_default();
    if matches!((name.to_str(), &words[1..]), (Some("next" | "mount"), [])) {
        // In the second Linux. Whoever started this program still has them open, and sees to it that all is sent.
        consoles::open();
        // Before all else: with this program ended between two machines, the monitor of the second one waits for ever.
        programs::spare_self();
    }
    let done = match (name.to_str(), &words[1..]) {
        (Some("next"), []) => next(),
        (Some("next"), ["living"]) => living(),
        (Some("mount"), []) => mount(),
        (_, ["check"]) => check(),
        (_, ["unprotected"]) => unprotected(),
        (_, ["region"]) => region(),
        (_, ["image", folder]) => image(Path::new(folder)),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(why) => {
            let why = programs::brief(&why, WHY_MOST);
            consoles::say(&format!("raise-next: {why}"));
            if name == "next"
                && words.len() == 1
                && let Err(error) = leave(Path::new(WHY), &why)
            {
                consoles::say(&format!("raise-next: {error}"));
            }
            ExitCode::FAILURE
        }
    }
}

fn leave(file: &Path, why: &str) -> Result<(), String> {
    let folder = file.parent().unwrap_or(Path::new("/"));
    let done = fs::create_dir_all(folder).and_then(|()| fs::write(file, why));
    done.map_err(|error| format!("{}: {error}", file.display()))
}

fn read(path: &str) -> Result<String, String> {
    fs::read_to_string(path).map(|text| text.trim().to_owned()).map_err(|error| format!("{path}: {error}"))
}

/// Prints the machines that run. The first program asks for them when this one was ended before it had said it itself.
fn living() -> Result<(), String> {
    let mut runtime = tokio::runtime::Builder::new_current_thread();
    let runtime = runtime.enable_all().build().map_err(|error| format!("no runtime: {error}"))?;
    let living = runtime.block_on(machines::living(Path::new(programs::MONITORS), AT_ONCE))?;
    living.iter().for_each(|machine| println!("{machine}"));
    Ok(())
}

/// For `raise status`, on the running server.
fn unprotected() -> Result<(), String> {
    let mut runtime = tokio::runtime::Builder::new_current_thread();
    let runtime = runtime.enable_all().build().map_err(|error| format!("no runtime: {error}"))?;
    let told =
        runtime.block_on(machines::unprotected(Path::new(PROCESSES), Path::new(MACHINES), Path::new(WRITTEN)))?;
    // It goes to a terminal, and a line is one of them.
    let line = |who: &str, why: &str| println!("{who}\t{}", why.replace(char::is_control, " "));
    told.without.iter().for_each(|(machine, why)| line(machine, why));
    told.silent.iter().for_each(|(process, why)| line(&format!("monitor {process}"), why));
    Ok(())
}

/// For `raise status`, on the running server.
fn region() -> Result<(), String> {
    let failed = |error| format!("{}: {error}", virtax_host_module::CONTROL);
    let control = Control::open().map_err(failed)?;
    // First: what a machine takes between the two questions is in neither number then, and nobody is accused for it.
    let kept = control.keep_status().map_err(failed)?;
    let regions = control.regions().map_err(failed)?.ok_or("virtax's module does not list its regions")?;
    if kept.armed {
        println!("{} {}", kept.free.0, may_take(regions.iter().map(|region| (region.size, region.held))));
    }
    Ok(())
}

/// A machine gets a page of the region when it first writes there, and then it has it. What it only reads of a snapshot or
/// a template is there once for all of them, and it gets a page of its own there too when it writes.
fn may_take(regions: impl Iterator<Item = (Bytes, Bytes)>) -> u64 {
    regions.map(|(size, held)| size.0.saturating_sub(held.0)).sum()
}

/// Without machines. The server is restarted soon after it, so what it needs for long is left to its next start.
fn mount() -> Result<(), String> {
    Setting::read(Path::new(SETTING))?.mount()?.iter().for_each(|wrong| consoles::say(&format!("raise-next: {wrong}")));
    Ok(())
}

/// On the running server.
fn describe() -> Result<Setting, String> {
    let mounts = read("/proc/self/mountinfo")?;
    drive::describe(&mounts, &drive::NEEDED, Path::new("/sys"), Path::new("/dev"))
}

/// raise-watch asks for it each minute. With another answer the image has to be made anew.
fn check() -> Result<(), String> {
    let setting = serde_json::to_string(&describe()?).map_err(|error| error.to_string())?;
    println!("{setting}");
    Ok(())
}

/// On the running server.
fn image(folder: &Path) -> Result<(), String> {
    let setting = describe()?;
    let write = || -> std::io::Result<()> {
        fs::create_dir_all(folder.join("raise"))?;
        fs::write(drive::under(folder, Path::new(SETTING)), serde_json::to_vec_pretty(&setting)?)?;
        fs::copy(std::env::current_exe()?, folder.join("next"))?;
        fs::set_permissions(folder.join("next"), fs::Permissions::from_mode(0o755))?;
        let mount = folder.join("mount");
        if mount.symlink_metadata().is_ok() {
            fs::remove_file(&mount)?;
        }
        symlink("next", mount)
    };
    write().map_err(|error| format!("{}: {error}", folder.display()))?;
    setting.drivers.iter().for_each(|driver| println!("{driver}"));
    Ok(())
}

fn next() -> Result<(), String> {
    if std::env::var(KEEPS).is_ok_and(|keeps| keeps == CONNECTIONS) {
        return without_machines(&Steps::since_start(Path::new(steps::FILE))?, None);
    }
    let order = Order::read(&read("/proc/cmdline")?)?;
    let room = Path::new(host::ROOM);
    let steps = Arc::new(Steps::begin(room, order.number, Path::new(steps::FILE))?);
    let kept = raise_first::went::kept(Path::new(MACHINES))?;
    if kept.is_empty() {
        return without_machines(&steps, Some((&order, room)));
    }
    let boot = read("/proc/sys/kernel/random/boot_id")?;
    let handed_out = |machine: &&String| machines::handed_out(&Path::new(MACHINES).join(machine));
    let handed_out = kept.iter().filter(handed_out).cloned().collect();
    let files = Files { folder: files::FOLDER.into(), from: order.boot.clone(), boot, handed_out };
    let (kept, down) = apart(kept, |machine| files.stayed_down(machine));
    for (machine, why) in &down {
        steps.done(&format!("machine {machine} was down before this crash and stays down: {why}"));
        files.write(machine, Some(why), None)?;
    }
    if kept.is_empty() {
        return without_machines(&steps, Some((&order, room)));
    }
    // Before anything can go wrong with one of them, and without it none may go on.
    kept.iter().try_for_each(|machine| files.write(machine, None, Some(&programs::socket(machine))))?;
    steps.done(&format!("the worker is told of {} machines", kept.len()));
    let score = read("/proc/self/oom_score_adj").unwrap_or_else(|why| why);
    steps.done(&format!("this program's place among those that are ended when memory runs out: {score}"));

    let done = go_on(&order, room, &kept, &files, &steps).map_err(|why| programs::brief(&why, WHY_MOST));
    if let Err(why) = &done {
        for machine in &kept {
            if let Err(error) = files.write(machine, Some(why), None) {
                steps.done(&error);
            }
        }
        steps.done(why);
    }
    done
}

/// The machines that ran when the server crashed, and those that were down since an earlier crash, with the reason.
fn apart(kept: Vec<String>, stayed_down: impl Fn(&str) -> Option<String>) -> (Vec<String>, BTreeMap<String, String>) {
    let down: BTreeMap<_, _> =
        kept.iter().filter_map(|machine| Some((machine.clone(), stayed_down(machine)?))).collect();
    (kept.into_iter().filter(|machine| !down.contains_key(machine)).collect(), down)
}

/// An ingress node, a control server, or a worker on which no machine ran. The callers' connections that go through it
/// need its network, and its own system does the rest. `crash` is what the crash path left, on a server that has one.
fn without_machines(steps: &Steps, crash: Option<(&Order, &Path)>) -> Result<(), String> {
    // Its name leads to nothing any more once this program has gone over to the server's own drive.
    let cause = crash.map(|(order, room)| cause(Room::open(room).as_deref(), order, steps));
    let list = Path::new(NET_FILE).exists();
    steps.done(nothing_kept(list));
    // Its own machines' connections stay away. Those that go through to machines of other servers come back.
    let network = list.then(|| network(&[]));
    let program = File::open(NET).map_err(|error| format!("{NET}: {error}"));
    let rest = go_over(steps)?;
    let mut taking = None;
    if let Some(network) = network {
        // Without its network the server's own system makes a new one, as after any start.
        let network = network.and_then(|network| wait(network, patience(0)));
        steps.done(network.as_ref().map_or_else(|why| &**why, |()| NETWORK));
        // The connections through it to machines elsewhere need this start's list as much as those of its own machines.
        taking = network.ok().map(|()| program.as_ref().map_err(String::clone).and_then(take));
    }
    if let Some(cause) = cause {
        cause.over().1.iter().for_each(|line| steps.done(line));
    }
    after_one_more(ready::anew(), steps);
    later(rest, steps);
    taking.into_iter().for_each(|taking| steps.done(&taken(taking)));
    Ok(())
}

fn cause(room: Result<&[u8], &String>, order: &Order, steps: &Steps) -> Cause {
    let (cause, why) = Cause::find(room, order.number, &order.boot);
    if let Some(why) = why {
        steps.done(&why);
    }
    cause
}

/// This crash is over. `raise loaded` says too when nothing would write the machines down in the next one.
fn after_one_more(ready: Result<(), String>, steps: &Steps) {
    if let Err(why) = ready {
        steps.done(&format!("after one more crash no machine would go on: {why}"));
    }
}

fn nothing_kept(list: bool) -> &'static str {
    if list {
        "no machine was kept: the network comes back, then the server's own system starts"
    } else {
        "no machine was kept and there is no list of the network: the server's own system starts"
    }
}

/// What is still to be done when the server's own system is there, and what no machine waits for.
struct Rest {
    /// Wakes the processors meanwhile: a big server has many, and nothing waits for the last one.
    waking: std::thread::JoinHandle<(usize, Vec<String>)>,
    setting: Setting,
}

/// From here on everything has the name that it had in the dead Linux, for this program and for what it starts.
fn go_over(steps: &Steps) -> Result<Rest, String> {
    let waking = std::thread::spawn(|| processors::wake(Path::new(processors::FOLDER)));
    let setting = Setting::read(Path::new(SETTING))?;
    setting.mount()?.iter().for_each(|wrong| steps.done(wrong));
    for from in ALONG {
        // What the network's program mounts there from now on is at both places.
        drive::attach(Path::new("none"), Path::new(from), "", libc::MS_SHARED | libc::MS_REC)?;
        let to = drive::under(Path::new(REAL), Path::new(from));
        drive::attach(Path::new(from), &to, "", libc::MS_BIND | libc::MS_REC)?;
    }
    let over = std::os::unix::fs::chroot(REAL).and_then(|()| std::env::set_current_dir("/"));
    over.map_err(|error| format!("{REAL}: {error}"))?;
    steps.done("the server's own drives are there");
    Ok(Rest { waking, setting })
}

fn later(rest: Rest, steps: &Steps) {
    // It takes much of what the drives can do.
    if let Err(why) = rest.setting.release() {
        steps.done(&format!("the server's drives are NOT made equal again: {why}"));
    }
    let (run, asleep) = rest.waking.join().unwrap_or_else(|_| (1, vec!["waking the processors broke off".into()]));
    asleep.iter().for_each(|why| steps.done(why));
    let left_out = read(WAKES).and_then(|wakes| processors::left_out(&wakes)).unwrap_or_else(|error| {
        steps.done(&format!("whether Linux left a processor out is not known: {error}"));
        None
    });
    steps.done(&processors::count(run, asleep.len(), left_out));
    match words::keep(&std::env::var(BOOT).unwrap_or_default()) {
        // Not the words: whoever counts panics on this console would count each one twice.
        Ok(Some(_)) => steps.done("what the dead Linux died of is kept"),
        Ok(None) => steps.done("the dead Linux said nothing of a panic"),
        Err(why) => steps.done(&format!("the last words of the dead Linux cannot be read: {why}")),
    }
    grow::grow(steps);
}

/// Who waits for whom. A machine goes on only after both, so this ends when both are there or did not come. The storage
/// server waits for the network only when its pool is behind it: it ends when it finds no way to its pool. A pool on
/// this server's own drives needs no network, and the storage server uses that time.
async fn before_machines<N, S>(far: bool, network: impl Future<Output = N>, storage: impl FnOnce() -> S) -> (N, S) {
    let (over, heard) = tokio::sync::oneshot::channel();
    let network = async {
        let done = network.await;
        // ignored: nobody hears it when the storage server did not wait
        let _ = over.send(());
        done
    };
    let storage = async {
        if far {
            // ignored: the network did not come back, and the storage server says itself what it does not reach
            let _ = heard.await;
        }
        storage()
    };
    tokio::join!(network, storage)
}

fn go_on(order: &Order, room: &Path, kept: &[String], files: &Files, steps: &Arc<Steps>) -> Result<(), String> {
    let room = Arc::new(Room::open(room)?);
    let record = Record::read(&room, order.number);
    let written = |number| record.as_ref().is_ok_and(|record| state::only(record, number).is_ok());
    let taps_of = |machine: &String| (machine.clone(), machines::taps_of(&Path::new(MACHINES).join(machine), written));
    let taps: BTreeMap<_, _> = kept.iter().map(taps_of).collect();
    // Its name leads to nothing any more once this program has gone over to the server's own drive.
    let program = File::open(NET).map_err(|error| format!("{NET}: {error}"));
    let all: Vec<_> = taps.values().flatten().cloned().collect();
    let network = network(&all);
    let rest = go_over(steps)?;
    let far = programs::pool_is_far(fs::read_to_string(programs::CONFIG).as_deref().unwrap_or_default());
    let cause = Arc::new(cause(Ok(&room), order, steps));
    after_one_more(ready::again(&room), steps);
    // No machine waits for the reading of another one.
    let mut runtime = tokio::runtime::Builder::new_multi_thread();
    let runtime = runtime.worker_threads(4).enable_all().build().map_err(|error| format!("no runtime: {error}"))?;
    let (back, refused, storage) = runtime.block_on(async {
        let network = async {
            let most = patience(all.len());
            let network = tokio::task::spawn_blocking(move || or_bare(network, most, &all, bare::taps)).await;
            let (network, closed) = network.unwrap_or_else(|error| (Err(vec![error.to_string()]), BTreeMap::new()));
            if network.is_ok() {
                steps.done(NETWORK);
            }
            let (Ok(said) | Err(said)) = &network;
            said.iter().for_each(|said| steps.done(said));
            (network.is_ok(), closed)
        };
        let storage = || {
            let storage = programs::storage();
            steps.done(storage.as_ref().map_or_else(|why| &**why, |_| "the storage server is started"));
            storage
        };
        let (over, heard) = watch::channel(None);
        let before = async {
            let ((back, closed), storage) = before_machines(far, network, storage).await;
            over.send_replace(Some(Arc::new(closed)));
            (back, storage)
        };
        let way = Way {
            room: room.clone(),
            number: order.number,
            cause: cause.clone(),
            patience: PATIENCE,
            network: heard,
            // It has a limit of its own, which is over before this one. What else comes before the machines has none.
            network_patience: patience(taps.values().flatten().count()) + PATIENCE,
            steps: steps.clone(),
        };
        // One that ran again and was ended keeps its file as it is: its monitor is still there, and tells the worker why.
        let said = |machine: &str, result: &Result<Back, String>| {
            steps.done(&told_with(machine, result, &programs::socket(machine).with_extension("log")));
            if let Err(why) = result
                && let Err(error) = files.write(machine, Some(why), None)
            {
                steps.done(&error);
            }
        };
        let machines = machines::each(kept, |machine| machines::go_on(machine, way.clone()), said);
        let ((back, storage), refused) = tokio::join!(before, machines);
        let storage = storage.map_or_else(Some, |mut server| {
            let status = server.try_wait().ok()??;
            let ended = format!("the storage server ended: {status}");
            let why = programs::with_last_words(&ended, Path::new(programs::STORAGE_LOG));
            steps.done(&why);
            Some(why)
        });
        Ok::<_, String>((back, refused, storage))
    })?;
    let (down, said) = cause.over();
    said.iter().for_each(|what| steps.done(what));
    // A start of the whole server would start the one that stays down from its disks, and it would crash the server again.
    let restarts = refused.len() == kept.len() && !(kept.len() == 1 && down.is_some());
    // One that ran again and was ended is not among the refused: to start the server again would bring nothing back.
    let left = unanswered(&refused, &taps, &files.handed_out);
    let program = program.as_ref().map_err(String::clone);
    let (lines, taking) = after_machines(
        back && !restarts,
        &left,
        |left| program.clone().and_then(|program| end(program, left)),
        || program.clone().and_then(take),
    );
    lines.iter().for_each(|line| steps.done(line));
    // The list is written while the rest goes on. The server's own system waits for it only if it takes longer than that.
    later(rest, steps);
    taking.into_iter().for_each(|taking| steps.done(&taken(taking)));
    if restarts { Err(none(&refused, storage)) } else { Ok(()) }
}

/// What comes once the machines are back and the server does not start again (`goes_on`): the connections of those that
/// did not go on are ended, each answer a line of the steps, and then the list of this start is begun (`take`), which is
/// waited for later. After the machines, so that none waits for it. And only once those connections are ended: else they
/// could be in the list, and after the next crash their far ends would wait for ever.
fn after_machines<T>(
    goes_on: bool,
    left: &[String],
    end: impl FnOnce(&[String]) -> Result<(), String>,
    take: impl FnOnce() -> Result<T, String>,
) -> (Vec<String>, Option<Result<T, String>>) {
    if !goes_on {
        return (Vec::new(), None);
    }
    let mut lines = Vec::new();
    if !left.is_empty() {
        if let Err(why) = end(left) {
            lines.push(why);
            let still = format!("the connections over {} could not be ended", left.join(", "));
            return (lines, Some(Err(still)));
        }
        lines.push(format!("the connections over {} are ended", left.join(", ")));
    }
    (lines, Some(take()))
}

/// The line of the steps for it. One that is not written leaves the list of the start that crashed as it is, and the next
/// Linux refuses that one.
fn taken(taking: Result<Child, String>) -> String {
    let done = taking.and_then(|program| wait(program, TAKE_PATIENCE));
    done.map_or_else(|why| format!("{NOT_TAKEN}: {why}"), |()| TAKEN.to_owned())
}

/// The taps of the machines that do not go on. Their connections came back with the network, and nobody would answer in
/// them. Those of a machine that may run on another server are not among them: there it may answer in them.
fn unanswered(
    refused: &BTreeMap<String, String>,
    taps: &BTreeMap<String, Vec<String>>,
    elsewhere: &BTreeSet<String>,
) -> Vec<String> {
    let here = refused.keys().filter(|machine| !elsewhere.contains(*machine));
    here.filter_map(|machine| taps.get(machine)).flatten().cloned().collect()
}

/// raise-first and `raise status` read these words, with `NETWORK` and the ones of `nothing_kept`.
fn told(machine: &str, result: &Result<Back, String>) -> String {
    match result {
        Ok(Back::On) => format!("machine {machine} goes on"),
        Ok(Back::Still) => format!("machine {machine} is back, and stands still as it did"),
        Ok(Back::Waits(disks)) => {
            let (long, disks) = (machines::DISKS.as_millis(), disks.join(", "));
            format!(
                "machine {machine} still waits for its disks after {long} ms, and nothing here waits with it: {disks}"
            )
        }
        Ok(Back::Ended(why)) => format!("machine {machine} does NOT go on: it ran again, and was ended: {why}"),
        Err(why) => format!("machine {machine} does NOT go on: {why}"),
    }
}

/// `told`, with the last line of its monitor's `log` for a machine that waits: there stands what a disk waits for.
fn told_with(machine: &str, result: &Result<Back, String>, log: &Path) -> String {
    let told = told(machine, result);
    match result {
        Ok(Back::Waits(_)) => programs::with_last_words(&told, log),
        _ => told,
    }
}

/// Why the server starts again although machines were kept: what became of the storage server, when it did not stay, and
/// of as many machines as have room.
fn none(refused: &BTreeMap<String, String>, storage: Option<String>) -> String {
    let mut said = String::from("no machine goes on");
    let machines = refused.iter().map(|(machine, why)| format!("{machine}: {why}"));
    let storage = storage.map(|why| programs::brief(&why, WHY_MOST / 2));
    for (at, why) in storage.into_iter().chain(machines).enumerate() {
        if said.len() + why.len() > WHY_MOST - 100 {
            let machines = refused.len();
            return format!("{said}; and more, {machines} machines in all ({} has each one)", steps::FILE);
        }
        said += if at == 0 { ": " } else { "; " };
        said += &why;
    }
    said
}

/// Starts to bring the network back. It has to be there before the first machine: a packet for one whose way is not
/// there yet is answered with an error. Of the machines only those with `taps` get their connections back.
fn network(taps: &[String]) -> Result<Child, String> {
    net(Path::new(NET), "put", named(taps))
}

/// Without a word raise-net brings back the connections of every machine.
fn named(taps: &[String]) -> Vec<&str> {
    if taps.is_empty() { vec!["--none"] } else { taps.iter().map(String::as_str).collect() }
}

/// Takes the connections of machines away that did not go on after all, so that their far ends do not wait for ever.
fn end(program: &File, taps: &[String]) -> Result<(), String> {
    net(&opened(program), "end", named(taps)).and_then(|program| wait(program, patience(taps.len())))
}

/// Begins to write this start's list of the network from the tables that the network's program has just made, and only
/// if the cards and virtax's settings are those of the list that it made them from. Until virtax's network is open
/// again `raise-net follow` writes none, and the next Linux refuses the list of a start that crashed: so a crash in that
/// time would lose every connection.
fn take(program: &File) -> Result<Child, String> {
    net(&opened(program), "take", vec!["after-put"])
}

fn net(program: &Path, word: &str, taps: Vec<&str>) -> Result<Child, String> {
    let failed = |error: std::io::Error| format!("{NET}: {error}");
    let log = File::options().create(true).append(true).open(NET_LOG).map_err(failed)?;
    let errors = log.try_clone().map_err(failed)?;
    let mut command = Command::new(program);
    // The programs that it starts are in its group, so they can be ended with it.
    command.args([word, NET_FILE]).args(taps).stdout(log).stderr(errors).process_group(0);
    command.spawn().map_err(failed)
}

fn patience(taps: usize) -> Duration {
    NETWORK_PATIENCE + TAP_PATIENCE * u32::try_from(taps).unwrap_or(u32::MAX)
}

type Said = Vec<String>;

/// Waits for the network. Without it the machines go on all the same, each with taps that lead nowhere: what they have
/// in their memory and on their disks lives, and what they send is lost until virtax has made its network anew. So does
/// a machine that a network that is back leaves out, as that makes no tap for one that it is not sure of. The answer is
/// what to write down, and why a tap could not be made: its machine does not go on.
fn or_bare<B>(
    network: Result<Child, String>,
    most: Duration,
    taps: &[String],
    bare: B,
) -> (Result<Said, Said>, BTreeMap<String, String>)
where
    B: FnOnce(&[String]) -> Vec<bare::Made> + Send + 'static,
{
    let network = network.and_then(|network| wait(network, most));
    // The kernel may still be stuck where it was for the network's program.
    let (done, heard) = std::sync::mpsc::channel();
    let names = taps.to_vec();
    // ignored: nobody hears an answer that came too late
    std::thread::spawn(move || done.send(bare(&names)));
    let (mut made, mut closed) = (Vec::new(), BTreeMap::new());
    let mut late = None;
    match heard.recv_timeout(AT_ONCE) {
        Ok(taps) => taps.into_iter().for_each(|(tap, done)| match done {
            Ok(()) => made.push(tap),
            Err(why) => drop(closed.insert(tap, why)),
        }),
        // One that the network made is up all the same, and its machine asks for that.
        Err(_) => {
            let why = format!("it was not there after {} ms", AT_ONCE.as_millis());
            closed.extend(taps.iter().map(|tap| (tap.clone(), why.clone())));
            late = Some(format!("their taps were not there after {} ms", AT_ONCE.as_millis()));
        }
    }
    let failed = late.map_or_else(|| closed.values().cloned().collect(), |late| vec![late]);
    let said = match network {
        Ok(()) => {
            let log = programs::end_of(Path::new(NET_LOG), NET_END).unwrap_or_default();
            let left = made.iter().map(|tap| format!("tap {tap} leads nowhere yet: {}", left_out(&log, tap)));
            Ok(left.chain(failed).collect())
        }
        Err(why) => {
            let without = "the machines go on without their network until virtax makes it anew";
            Err([vec![why, without.to_owned()], failed].concat())
        }
    };
    (said, closed)
}

/// Why the network's program made no tap of this name, in its own words. It names each one that its list has.
fn left_out<'log>(log: &'log str, tap: &str) -> &'log str {
    let line = log.lines().rfind(|line| line.split([' ', '(', ')']).any(|word| word == tap));
    line.map_or("it is not in the list of the network", |line| line.trim_start_matches("LEFT OUT: "))
}

/// Where an opened program can be started, whatever became of its name.
fn opened(program: &File) -> PathBuf {
    format!("/proc/self/fd/{}", program.as_raw_fd()).into()
}

/// Waits for the network's program. One that is not done in time is ended, with every program that it had started.
fn wait(mut program: Child, most: Duration) -> Result<(), String> {
    match ended(&mut program, most)? {
        Some(status) if status.success() => Ok(()),
        Some(status) => {
            let said = programs::end_of(Path::new(NET_LOG), programs::END).unwrap_or_default();
            let last = programs::brief(said.lines().last().unwrap_or_default(), programs::LAST_WORDS);
            Err(format!("{NET} failed, {status}: {last}"))
        }
        None => {
            // SAFETY: a call without memory. The group has this program's number, which stays its own until it is waited for.
            unsafe { libc::kill(-program.id().cast_signed(), libc::SIGKILL) };
            let how = match ended(&mut program, AT_ONCE)? {
                Some(_) => "was ended",
                None => "does not end: the kernel is stuck in what it asked for",
            };
            Err(format!("{NET} was not done after {} ms and {how}", most.as_millis()))
        }
    }
}

fn ended(program: &mut Child, most: Duration) -> Result<Option<ExitStatus>, String> {
    let begun = Instant::now();
    loop {
        let status = program.try_wait().map_err(|error| format!("{NET}: {error}"))?;
        if status.is_some() || begun.elapsed() > most {
            return Ok(status);
        }
        std::thread::sleep(Duration::from_millis(1));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_machine_may_take_what_it_has_not_written_yet() {
        let mib = |mib: u64| Bytes(mib << 20);
        assert_eq!(may_take([(mib(768), mib(100)), (mib(768), mib(0)), (mib(256), mib(256))].into_iter()), 1436 << 20);
        assert_eq!(may_take(std::iter::empty()), 0);
    }

    #[test]
    fn a_machine_that_may_run_elsewhere_keeps_its_connections() {
        let names = |names: &[&str]| -> BTreeSet<String> { names.iter().map(|name| (*name).to_owned()).collect() };
        let refused = names(&["gone", "moved"]).into_iter().map(|machine| (machine, "it is broken".into())).collect();
        let taps = ["back", "gone", "moved"].map(|machine| (machine.to_owned(), vec![format!("tap-{machine}")]));
        let taps = BTreeMap::from(taps);
        assert_eq!(unanswered(&refused, &taps, &names(&["moved", "back"])), ["tap-gone"]);
        assert_eq!(unanswered(&refused, &taps, &names(&[])), ["tap-gone", "tap-moved"]);
    }

    #[test]
    fn the_words_that_others_read_stay() {
        assert_eq!(told("mch_1", &Ok(Back::On)), "machine mch_1 goes on");
        assert_eq!(told("mch_1", &Ok(Back::Still)), "machine mch_1 is back, and stands still as it did");
        let waits = told("mch_1", &Ok(Back::Waits(vec!["boot".into(), "data".into()])));
        assert!(waits.starts_with("machine mch_1 still waits for its disks after 1000 ms, "), "{waits}");
        assert!(waits.ends_with(": boot, data"), "{waits}");
        let runs = machines::waiting("mch_1", &["boot".into(), "data".into()]);
        assert_eq!(runs, "machine mch_1 runs, and waits for its disks: boot, data");
        let ended = told("mch_1", &Ok(Back::Ended("it was on its way to another server".into())));
        let why = "it ran again, and was ended: it was on its way to another server";
        assert_eq!(ended, format!("machine mch_1 does NOT go on: {why}"));
        assert_eq!(told("mch_1", &Err("it is gone".into())), "machine mch_1 does NOT go on: it is gone");
        assert_eq!(NETWORK, "the network is there");
        assert!(nothing_kept(false).contains("there is no list of the network"));
    }

    #[test]
    fn this_starts_list_is_begun_once_the_machines_are_back() {
        let asked = std::cell::RefCell::new(Vec::new());
        let after = |left: &[&str], goes_on: bool, ended: Result<(), String>| {
            asked.borrow_mut().clear();
            let left: Vec<String> = left.iter().map(|tap| (*tap).to_owned()).collect();
            let end = |taps: &[String]| {
                asked.borrow_mut().push(format!("end {}", taps.join(" ")));
                ended
            };
            let take = || {
                asked.borrow_mut().push("take".to_owned());
                Ok::<_, String>("begun")
            };
            let (lines, taking) = after_machines(goes_on, &left, end, take);
            (lines, taking, asked.borrow().clone())
        };
        let words = |words: &[&str]| -> Vec<String> { words.iter().map(|word| (*word).to_owned()).collect() };
        // After the connections of a machine that did not go on are ended: nothing in the list leads to it then.
        let ended = "the connections over tap-gone are ended";
        assert_eq!(
            after(&["tap-gone"], true, Ok(())),
            (words(&[ended]), Some(Ok("begun")), words(&["end tap-gone", "take"]))
        );
        assert_eq!(after(&[], true, Ok(())), (Vec::new(), Some(Ok("begun")), words(&["take"])));
        // Not while those connections are still in the tables: after the next crash their far ends would wait for ever.
        let why = "/bin/raise-net failed, exit status: 1: the pins are locked";
        let still = "the connections over tap-gone could not be ended";
        assert_eq!(
            after(&["tap-gone"], true, Err(why.to_owned())),
            (words(&[why]), Some(Err(still.to_owned())), words(&["end tap-gone"]))
        );
        // A server that starts again, or one whose network did not come back, begins none.
        assert_eq!(after(&["tap-gone"], false, Ok(())), (Vec::new(), None, Vec::new()));
        // One that is not written is a line, and nothing else: the list of the start that crashed stays as it was.
        assert_eq!(taken(Err(still.to_owned())), format!("{NOT_TAKEN}: {still}"));
    }

    #[test]
    fn a_machine_that_waits_for_its_disks_says_what_for() {
        let log = std::env::temp_dir().join(format!("raise-next-waits-{}.log", std::process::id()));
        fs::write(&log, "it runs\nboot: the volume cannot be served yet: a move was bringing it here\n")
            .expect("written");
        let said = |result| told_with("mch_1", &result, &log);
        let waits = said(Ok(Back::Waits(vec!["boot".into()])));
        assert!(waits.starts_with("machine mch_1 still waits for its disks after 1000 ms, "), "{waits}");
        assert!(waits.ends_with("cannot be served yet: a move was bringing it here"), "{waits}");
        assert_eq!(said(Ok(Back::On)), "machine mch_1 goes on");
        assert_eq!(said(Err("it is gone".into())), "machine mch_1 does NOT go on: it is gone");
        fs::remove_file(&log).expect("removed");
    }

    #[test]
    fn the_reason_is_left_where_the_first_program_looks() {
        let folder = std::env::temp_dir().join(format!("raise-next-why-{}", std::process::id()));
        let file = folder.join("raise/why");
        leave(&file, "no machine goes on: one: its tap is not there").expect("written");
        assert_eq!(fs::read_to_string(&file).expect("it"), "no machine goes on: one: its tap is not there");
        assert!(leave(&file.join("below"), "x").is_err_and(|why| why.contains("raise/why/below")));
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[test]
    fn a_server_that_starts_again_says_why_for_each_machine() {
        let refused = [("one", "its tap is not there"), ("two", "the machine was still being started")];
        let refused = refused.map(|(machine, why)| (machine.into(), why.into())).into();
        assert_eq!(
            none(&refused, None),
            "no machine goes on: one: its tap is not there; two: the machine was still being started"
        );
        // The machines' own reasons do not say what the storage server said.
        let storage = Some("the storage server ended: exit status: 1".to_owned());
        assert_eq!(
            none(&refused, storage),
            "no machine goes on: the storage server ended: exit status: 1; one: its tap is not there; two: the machine was \
             still being started"
        );
        let many = (0..200).map(|at| (format!("m{at:03}"), "x".repeat(600))).collect();
        let said = none(&many, None);
        assert!(said.len() <= WHY_MOST && said.contains("m005: x") && !said.contains("m006"), "{}", said.len());
        assert!(said.ends_with("x; and more, 200 machines in all (/run/raise/steps.txt has each one)"));
    }

    #[test]
    fn a_machine_that_was_down_is_not_brought_back() {
        let down = |machine: &str| (machine == "two").then(|| "it crashed the server".to_owned());
        let (kept, down) = apart(["one", "two", "three"].map(String::from).into(), down);
        assert_eq!(kept, ["one", "three"]);
        assert_eq!(down.into_iter().collect::<Vec<_>>(), [("two".into(), "it crashed the server".into())]);
    }

    #[test]
    fn the_network_is_told_when_no_machine_goes_on() {
        assert_eq!(named(&["tap7".into(), "tap9".into()]), ["tap7", "tap9"]);
        assert_eq!(named(&[]), ["--none"]);
    }

    #[test]
    fn a_program_that_was_opened_can_be_started_when_its_name_leads_to_nothing() {
        let name = std::env::temp_dir().join(format!("raise-next-opened-{}", std::process::id()));
        symlink("/bin/true", &name).expect("a name");
        let program = File::open(&name).expect("a program");
        fs::remove_file(&name).expect("removed");
        assert!(Command::new(&name).status().is_err());
        assert!(Command::new(opened(&program)).status().expect("started").success());
    }

    /// A program that starts another one, writes down its number and waits for it.
    fn stuck(file: &Path) -> Child {
        let words = format!("sleep 60 & echo $! > {0}.new; mv {0}.new {0}; wait", file.display());
        let program = Command::new("sh").args(["-c", &words]).process_group(0).spawn().expect("started");
        while !file.exists() {
            std::thread::sleep(Duration::from_millis(1));
        }
        program
    }

    #[tokio::test]
    async fn a_network_that_never_comes_back_holds_up_no_machine() {
        let file = std::env::temp_dir().join(format!("raise-next-stuck-{}", std::process::id()));
        let network = stuck(&file);
        let started = fs::read_to_string(&file).expect("a number");
        fs::remove_file(&file).expect("removed");
        let (over, heard) = watch::channel(None);
        let taps = ["tap7".to_owned()];
        let bare = |names: &[String]| vec![(names.join(" "), Err(format!("asked for {}", names.join(" "))))];
        let network = tokio::task::spawn_blocking(move || or_bare(Ok(network), AT_ONCE / 20, &taps, bare));
        let before = async {
            let (network, ()) = before_machines(true, network, || ()).await;
            let (network, closed) = network.expect("it did not break off");
            over.send_replace(Some(Arc::new(closed)));
            network
        };
        let go_on = |_| {
            let mut heard = heard.clone();
            async move { heard.wait_for(Option::is_some).await.map(drop).map_err(|error| error.to_string()) }
        };
        let machines = ["one", "two"].map(String::from);
        let machines = machines::each(&machines, go_on, |_, _| ());
        let both = async { tokio::join!(before, machines) };
        let (network, refused) = tokio::time::timeout(AT_ONCE * 5, both).await.expect("no machine waits for ever");
        assert_eq!(refused, BTreeMap::new());
        assert_eq!(
            network.expect_err("it did not come back"),
            [
                "/bin/raise-net was not done after 50 ms and was ended",
                "the machines go on without their network until virtax makes it anew",
                "asked for tap7",
            ]
        );
        // What it had started is ended with it, or it would go on with half a network.
        let stat = format!("/proc/{}/stat", started.trim());
        let runs = || fs::read_to_string(&stat).is_ok_and(|stat| !stat.contains(") Z "));
        for _ in 0..1000 {
            if !runs() {
                return;
            }
            std::thread::sleep(Duration::from_millis(1));
        }
        panic!("it still runs");
    }

    #[test]
    fn the_taps_are_asked_for_however_the_network_ended() {
        let run = |words: &str| Command::new("sh").args(["-c", words]).process_group(0).spawn().map_err(|_| "".into());
        let taps = ["tap7".to_owned()];
        // One that is back can have left a machine out.
        let made = or_bare(run("exit 0"), AT_ONCE * 5, &taps, |names| vec![(names.join(" "), Ok(()))]);
        let left = "tap tap7 leads nowhere yet: it is not in the list of the network".to_owned();
        assert_eq!(made, (Ok(vec![left]), BTreeMap::new()));
        assert_eq!(or_bare(run("exit 0"), AT_ONCE * 5, &taps, |_| vec![]), (Ok(vec![]), BTreeMap::new()));
        // One at which no door could be put: its machine hears why.
        let shut = |names: &[String]| vec![(names.join(" "), Err("no door".to_owned()))];
        let (said, closed) = or_bare(run("exit 0"), AT_ONCE * 5, &taps, shut);
        assert_eq!((said, &*closed["tap7"]), (Ok(vec!["no door".to_owned()]), "no door"));
        let log = "LEFT OUT: machine 10.64.0.3 (tap7) has no network: why\nLEFT OUT: machine 10.64.0.2 (tap70)\n{}\n";
        assert_eq!(left_out(log, "tap7"), "machine 10.64.0.3 (tap7) has no network: why");
        let log = "LEFT OUT: tap7 is not in the list, so its machine has no network\n";
        assert_eq!(left_out(log, "tap7"), "tap7 is not in the list, so its machine has no network");
        let said = or_bare(run("exit 3"), AT_ONCE * 5, &taps, |_| vec![]).0.expect_err("it failed");
        assert!(said.len() == 2 && said[0].starts_with("/bin/raise-net failed, exit status: 3"), "{said:?}");
        let said = or_bare(Err("not started".into()), AT_ONCE, &taps, |_| {
            std::thread::sleep(AT_ONCE * 2);
            vec![]
        });
        let (said, closed) = (said.0.expect_err("it was not started"), said.1);
        assert_eq!((&*said[0], &*said[2]), ("not started", "their taps were not there after 1000 ms"));
        assert_eq!(closed["tap7"], "it was not there after 1000 ms");
    }

    /// What happened in which order, when the network takes a while.
    async fn order(far: bool) -> Vec<&'static str> {
        let heard = std::cell::RefCell::new(Vec::new());
        let say = |what| heard.borrow_mut().push(what);
        let network = async {
            tokio::time::sleep(Duration::from_millis(20)).await;
            say("network");
        };
        before_machines(far, network, || say("storage")).await;
        say("machines");
        heard.into_inner()
    }

    #[tokio::test]
    async fn the_storage_server_waits_for_the_network_only_when_its_pool_is_behind_it() {
        assert_eq!(order(true).await, ["network", "storage", "machines"]);
        assert_eq!(order(false).await, ["storage", "network", "machines"]);
    }

    #[test]
    fn a_server_without_a_machine_says_what_it_does() {
        assert!(nothing_kept(true).contains("the network comes back"));
        assert!(nothing_kept(false).contains("there is no list of the network"));
    }

    #[test]
    fn a_folder_for_the_image_has_all_that_this_program_needs_there() {
        let folder = std::env::temp_dir().join(format!("raise-next-image-{}", std::process::id()));
        // This computer's own drive may be one that the program refuses; then it says so and leaves no folder.
        match image(&folder) {
            Err(why) => {
                println!("{why}");
                assert!(!folder.exists(), "{why}");
            }
            Ok(()) => {
                let setting = Setting::read(&drive::under(&folder, Path::new(SETTING))).expect("a setting");
                assert_eq!(setting.mounts[0].at, Path::new("/"));
                assert!(!setting.cards.is_empty());
                // `raise arm` takes no image without this one, and none with another one beside it.
                let said =
                    fs::read_dir(folder.join("raise")).expect("a folder").map(|file| file.expect("a file").path());
                assert_eq!(said.collect::<Vec<_>>(), [folder.join(raise_first::keeps::DRIVES)]);
                assert_eq!(fs::read_link(folder.join("mount")).expect("a link"), Path::new("next"));
                assert_eq!(fs::metadata(folder.join("next")).expect("a program").permissions().mode() & 0o777, 0o755);
                fs::remove_dir_all(folder).expect("removed");
            }
        }
    }
}
