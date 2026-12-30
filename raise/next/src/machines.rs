//! The machines that were kept, each one brought back on its own: one that cannot go on is named with its reason and
//! holds up none of the others.

use crate::cause::Cause;
use crate::steps::Steps;
use crate::{programs, whole};
use prost::Message;
use raise_first::went::ORDER;
use raise_state::record::Record;
use raise_state::room::Room;
use raise_state::state;
use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::fs;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Duration;
use tokio::process::Child;
use tokio::sync::watch;
use tokio::task::JoinSet;
use virtax_machine::proto::Phase as Now;
use virtax_vmm::Busy;
use virtax_vmm::holding_answer::Holding;
use virtax_vmm::keep::{self, After, load, record};
use virtax_vmm::proto::kept::keeping_client::KeepingClient;
use virtax_vmm::proto::kept::{ComeBack, Exit, KeepRequest, Order, Phase, Protection, ProtectionRequest};
use virtax_vmm::proto::saved;
use virtax_vmm::vmm_client::VmmClient;
use virtax_vmm::{HoldingRequest, RestoreRequest};

/// How many bytes the reason of one machine may have.
const REASON: usize = 700;

/// The taps of a machine's network, or none when its monitor had written down that it cannot go on, or when the crash
/// wrote nothing down about it. `written` says that by the number that the record has for a machine: the folder of one
/// that an earlier crash ended can still be there. The network does not wait for the rest of a machine to be read, and
/// what that shows is not known here.
pub fn taps_of(directory: &Path, written: impl Fn(u64) -> bool) -> Vec<String> {
    let Some(order) = order_in(directory) else { return Vec::new() };
    let whole = order.phase() != Phase::Starting;
    if !whole || !order.unprotected.is_empty() || !written(order.crash) {
        return Vec::new();
    }
    // One whose devices cannot be read does not go on either, and says so itself.
    keep::taps(order, directory).unwrap_or_default()
}

/// Whether the machine may run on another server: its state was handed out for a move, or its order does not read. A read
/// can fail once and not again when the machine is brought back, and only by this word does the worker ask the cluster
/// whether it left.
pub fn handed_out(directory: &Path) -> bool {
    order_in(directory).is_none_or(|order| order.phase() == Phase::HandedOut)
}

/// What the monitor wrote down to start the machine with again, or none when that does not read.
fn order_in(directory: &Path) -> Option<Order> {
    let (_, order) = record::newest(&directory.join(ORDER)).ok()??;
    Order::decode(&order[..]).ok()
}

/// What became of a machine that its monitor had back.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Back {
    /// It runs, and each of its disks is attached.
    On,
    /// It stands still, as it did when the server's Linux ended. Its disks are attached when it is told to run.
    Still,
    /// It runs, and what it asks of these disks waits.
    Waits(Vec<String>),
    /// It ran again, and its monitor ended it: that happens when a disk is not this server's any more.
    Ended(String),
}

/// Has each machine go on by `go_on`, all at the same time. `said` hears of each one as soon as it is over, and the
/// answer has why the others do not go on.
pub async fn each<F, Work, T>(
    machines: &[String],
    go_on: F,
    mut said: impl FnMut(&str, &Result<T, String>),
) -> BTreeMap<String, String>
where
    F: Fn(String) -> Work,
    Work: Future<Output = Result<T, String>> + Send + 'static,
    T: Send + 'static,
{
    let mut all = JoinSet::new();
    let mut names = BTreeMap::new();
    for machine in machines {
        let task = all.spawn(go_on(machine.clone()));
        names.insert(task.id(), machine.clone());
    }
    let mut refused = BTreeMap::new();
    while let Some(ended) = all.join_next_with_id().await {
        let (id, result) = match ended {
            Ok(ended) => ended,
            Err(error) => (error.id(), Err(format!("bringing it back broke off: {error}"))),
        };
        let Some(machine) = names.remove(&id) else { continue };
        let result = result.map_err(|why| programs::brief(&why, REASON));
        said(&machine, &result);
        if let Err(why) = result {
            refused.insert(machine, why);
        }
    }
    refused
}

/// Ends a step of one machine that takes for ever.
async fn within<T>(patience: Duration, step: impl Future<Output = Result<T, String>>) -> Result<T, String> {
    let late = |_| Err(format!("it was not back after {} ms", patience.as_millis()));
    tokio::time::timeout(patience, step).await.unwrap_or_else(late)
}

/// There once it is over with the network, whatever became of it: why each tap that this program was to make is not up.
pub type Over = Option<Arc<BTreeMap<String, String>>>;

/// Waits until every one of these taps is up. When it is over with the network and one is not, its machine must not go
/// on: at a tap that is down is no door, and this server's own Linux would hear what the machine sends.
async fn taps(
    devices: &Path,
    taps: impl Iterator<Item = &String>,
    mut network: watch::Receiver<Over>,
) -> Result<(), String> {
    for tap in taps {
        let flags = devices.join(tap).join("flags");
        // IFF_UP is the lowest bit. virtax sets it once the tap can be opened by a monitor.
        let up = |text: String| {
            text.trim()
                .strip_prefix("0x")
                .is_some_and(|flags| flags.ends_with(['1', '3', '5', '7', '9', 'b', 'd', 'f']))
        };
        while !fs::read_to_string(&flags).is_ok_and(up) {
            let over = network.wait_for(Option::is_some);
            let over = tokio::time::timeout(Duration::from_millis(2), over).await;
            // It is asked once more, as it can have come up just before the word.
            if let Ok(over) = over.map(|over| over.ok().and_then(|over| over.clone()))
                && !fs::read_to_string(&flags).is_ok_and(up)
            {
                let why = over.and_then(|closed| closed.get(tap).cloned());
                let why = why.unwrap_or_else(|| "the network left it so".into());
                return Err(format!("its tap {tap} is not up: {why}"));
            }
        }
    }
    Ok(())
}

/// A monitor that is ended when nothing says that its machine runs. Not in an orderly way: that would take away what
/// is kept of the machine.
struct Monitor(Option<Child>);

impl Drop for Monitor {
    fn drop(&mut self) {
        if let Some(mut child) = self.0.take() {
            // ignored: it fails only when the monitor has ended
            let _ = child.start_kill();
        }
    }
}

fn exit(exit: state::Exit) -> Exit {
    Exit {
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

/// Whether a monitor takes orders there. Its socket has a name a moment before anybody listens at it, and an order that
/// comes in between is refused.
fn listens(socket: &Path) -> bool {
    std::os::unix::net::UnixStream::connect(socket).is_ok()
}

/// What all machines share on their way back.
#[derive(Clone)]
pub struct Way {
    /// The room of the crash path, and the number of the record in it that counts.
    pub room: Arc<Room>,
    pub number: u64,
    pub cause: Arc<Cause>,
    /// How long one step of a machine may take. The network has patience of its own.
    pub patience: Duration,
    /// Whether it is over with the network, and how long a machine waits for that word.
    pub network: watch::Receiver<Over>,
    pub network_patience: Duration,
    /// Hears of a machine that runs while its disks are not attached yet.
    pub steps: Arc<Steps>,
}

/// Brings one machine back: what the monitor kept of it, what the crash wrote down of its processors, and a new
/// monitor that goes on with both (docs/KEPT.md).
///
/// All that needs no network is done while that comes up. The monitor opens its taps as soon as they are there: a frame
/// that comes before the machine runs then waits in the tap, and is not lost.
pub async fn go_on(machine: String, way: Way) -> Result<Back, String> {
    let socket = programs::socket(&machine);
    let log = socket.with_extension("log");
    let steps = way.steps.clone();
    bring(machine.clone(), way).await.map_err(|why| programs::with_last_words(&why, &log))?;
    let waits = |disks: &[String]| steps.done(&waiting(&machine, disks));
    Ok(attached(|| asked(&socket), DISKS, waits).await)
}

/// How long this program waits for the disks of a machine that runs. The server's own system starts after it, and that
/// starts another storage server when the first one has ended.
pub const DISKS: Duration = Duration::from_secs(1);

/// raise-first reads these words. A machine that runs has its processors at work, but what it asks of a disk that is not
/// attached waits, and it is ended when the storage server says that the disk is not this server's any more.
pub fn waiting(machine: &str, disks: &[String]) -> String {
    format!("machine {machine} runs, and waits for its disks: {}", disks.join(", "))
}

/// What the monitor at this socket says of the machine that it had back. None while nothing can be said.
async fn asked(socket: &Path) -> Option<Back> {
    let channel = || virtax_program::unix_channel(socket);
    let ended = |why| Some(Back::Ended(programs::with_last_words(why, &socket.with_extension("log"))));
    let holding = VmmClient::new(channel()).holding(HoldingRequest::default()).await;
    match holding.map(|answer| answer.into_inner().holding.and_then(stands)) {
        Ok(Some(Back::Ended(_))) => {
            let said = KeepingClient::new(channel()).protection(ProtectionRequest {}).await;
            let why = said.map(|said| said.into_inner().ended).unwrap_or_default();
            if why.is_empty() { ended("its monitor does not say why") } else { Some(Back::Ended(why)) }
        }
        Ok(back) => back,
        Err(_) if !listens(socket) => ended("its monitor is gone"),
        Err(_) => None,
    }
}

/// None between two states: a monitor lets the disks of a machine go before it says that this one is stopped, and has
/// nothing built meanwhile.
fn stands(holding: Holding) -> Option<Back> {
    let Holding::Busy(busy) = holding else { return Some(Back::Ended(String::new())) };
    match busy.phase() {
        Now::Running | Now::Paused if busy.built.is_none() => None,
        Now::Paused => Some(Back::Still),
        Now::Running if busy.lost.is_empty() => Some(Back::On),
        Now::Running => Some(Back::Waits(busy.lost)),
        Now::Stopped | Now::Hibernated => Some(Back::Ended(String::new())),
    }
}

/// Asks until every disk of a machine that runs is attached, or the machine is ended again, for this long at most.
/// `waits` hears once of the disks that it runs without.
async fn attached<Asked>(ask: impl Fn() -> Asked, long: Duration, waits: impl Fn(&[String])) -> Back
where
    Asked: Future<Output = Option<Back>>,
{
    let until = tokio::time::Instant::now() + long;
    let mut last = None;
    loop {
        match tokio::time::timeout_at(until, ask()).await.unwrap_or_default() {
            Some(Back::Waits(disks)) => {
                if last.is_none() {
                    waits(&disks);
                }
                last = Some(disks);
            }
            Some(back) => return back,
            None => {}
        }
        if tokio::time::Instant::now() >= until {
            return Back::Waits(last.unwrap_or_else(|| {
                let unknown = vec!["its monitor does not say which".into()];
                waits(&unknown);
                unknown
            }));
        }
        tokio::time::sleep(Duration::from_millis(2)).await;
    }
}

async fn bring(machine: String, way: Way) -> Result<(), String> {
    let refused = |what: &'static str| move |status: tonic::Status| format!("{what}: {}", status.message());
    let begun = async {
        let directory = Path::new(programs::MACHINES).join(&machine);
        let kept = load(&directory, After::Panic).map_err(|why| why.to_string())?;
        way.cause.may_go_on(&machine, kept.crash)?;
        let record = Record::read(&way.room, way.number)?;
        let left = state::machine(&record, kept.crash).map_err(|why| why.to_string())?;
        // The reader has virtax's messages from the same file, but not the same types.
        let read = saved::State::decode(&left.state.encode_to_vec()[..]).map_err(|error| error.to_string())?;
        let mut state = kept.state;
        whole::complete(&mut state, read)?;
        let exits = left.exits.into_iter().map(exit).collect();

        let socket = programs::socket(&machine);
        let mut monitor = Monitor(Some(programs::monitor(&socket)?));
        while !listens(&socket) {
            let ended = monitor.0.as_mut().and_then(|child| child.try_wait().ok()?);
            if let Some(status) = ended {
                return Err(format!("its monitor ended: {status}"));
            }
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
        let channel = virtax_program::unix_channel(&socket);
        let back = Some(ComeBack { exits, run: kept.run });
        let request = KeepRequest { directory: directory.display().to_string(), back, or_unprotected: false };
        let taken = KeepingClient::new(channel.clone()).keep(request).await;
        taken.map_err(refused("its monitor does not take it back"))?;
        let restore = RestoreRequest { state: virtax_vmm::saved::encode(&state), paused: Some(kept.paused) };
        Ok((monitor, VmmClient::new(channel), kept.prepare, restore))
    };
    let (mut monitor, mut orders, prepare, restore) = within(way.patience, begun).await?;

    let mut network = way.network;
    let late = tokio::time::Instant::now() + way.network_patience;
    let fittings = prepare.fittings.clone().unwrap_or_default();
    let all = taps(Path::new("/sys/class/net"), fittings.taps.iter().map(|tap| &tap.tap), network.clone());
    let none = |_| Err("its taps were not up, and there was no word of the network".into());
    tokio::time::timeout_at(late, all).await.unwrap_or_else(none)?;
    let prepared = async { orders.prepare(prepare).await.map_err(refused("it cannot be prepared")) };
    within(way.patience, prepared).await?;

    // What it sends while its way is not whole is answered with an error, and that can end a connection. A machine that
    // never goes on is worse.
    // ignored: it fails when nobody brings the network back any more, and then there is nothing to wait for
    let _ = tokio::time::timeout_at(late, network.wait_for(Option::is_some)).await;
    let restored = async { orders.restore(restore).await.map_err(refused("it cannot go on")) };
    within(way.patience, restored).await?;
    // From here on it runs, and its monitor stays when this program ends.
    drop(monitor.0.take());
    Ok(())
}

/// How long a monitor may take to say what it holds.
const ANSWER: Duration = Duration::from_secs(2);
/// How often all are asked once more at most, when a monitor did not say it, and how long after. `raise` waits 20 s for it all.
const AGAIN: usize = 2;
const LATER: Duration = Duration::from_secs(1);
/// virtax's program that runs one machine.
const MONITOR: &str = "virtax-vmm";

/// The machines whose monitors in this folder have them running, or held by an order. One that listens and gives no
/// answer counts too: nothing says that its machine stands still. A monitor whose machine does not run yet is asked
/// again for this long, because the last order of a program that was ended can still be under way.
pub async fn living(folder: &Path, long: Duration) -> Result<Vec<String>, String> {
    let sockets = match fs::read_dir(folder) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        sockets => sockets.map_err(|error| format!("{}: {error}", folder.display()))?,
    };
    let mut asked = JoinSet::new();
    for socket in sockets.flatten().map(|socket| socket.path()) {
        let Some(machine) = programs::whose(&socket).map(str::to_owned) else { continue };
        asked.spawn(async move { runs(&socket, long).await.then_some(machine) });
    }
    let mut living: Vec<_> = asked.join_all().await.into_iter().flatten().collect();
    living.sort();
    Ok(living)
}

async fn runs(socket: &Path, long: Duration) -> bool {
    let until = tokio::time::Instant::now() + long;
    loop {
        let mut monitor = VmmClient::new(virtax_program::unix_channel(socket));
        match tokio::time::timeout(ANSWER, monitor.holding(HoldingRequest::default())).await {
            Err(_) => return true,
            Ok(Ok(answer)) => {
                if answer.into_inner().holding.is_some_and(|holding| at_work(holding).is_some()) {
                    return true;
                }
            }
            // It has ended, or it was started a moment ago and does not listen yet.
            Ok(Err(_)) if !listens(socket) => {}
            // It listens and cannot say it.
            Ok(Err(_)) if tokio::time::Instant::now() >= until => return true,
            Ok(Err(_)) => {}
        }
        if tokio::time::Instant::now() >= until {
            return false;
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

/// The machine that a monitor holds, if it runs or is held by an order.
fn at_work(holding: Holding) -> Option<Box<Busy>> {
    match holding {
        Holding::Busy(busy) if !busy.prepared && matches!(busy.phase(), Now::Running | Now::Paused) => Some(busy),
        _ => None,
    }
}

/// What the monitors of this server say of a crash.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Told {
    /// The machines that run here and that a crash would end, and why.
    pub without: BTreeMap<String, String>,
    /// The processes of the monitors that did not say which machine they have, and why. Some have none: virtax's worker
    /// starts them before it needs them.
    pub silent: BTreeMap<u32, String>,
}

/// Every monitor that runs here is asked, whoever started it and wherever it listens. What it says goes by what it wrote
/// itself, so it is looked up here whether that is still there, and whether virtax's module says the same in `written`.
pub async fn unprotected(processes: &Path, kept: &Path, written: &Path) -> Result<Told, String> {
    let mut told = ask(processes, kept, written).await?;
    // One that starts or ends does not listen for a moment. What is silent at two looks one after the other stays so.
    for _ in 0..AGAIN {
        if told.silent.is_empty() {
            break;
        }
        tokio::time::sleep(LATER).await;
        let next = ask(processes, kept, written).await?;
        let same = next.silent.keys().eq(told.silent.keys());
        told = next;
        if same {
            break;
        }
    }
    Ok(told)
}

async fn ask(processes: &Path, kept: &Path, written: &Path) -> Result<Told, String> {
    let (mut told, mut asked) = (Told::default(), JoinSet::new());
    for (process, socket) in running(processes)? {
        let socket = match socket {
            Ok(socket) => socket,
            Err(why) => {
                told.silent.insert(process, why);
                continue;
            }
        };
        let (kept, written) = (kept.to_owned(), written.to_owned());
        asked.spawn(async move {
            let said = tokio::time::timeout(ANSWER, lacking(process, &socket, &kept, &written)).await;
            (process, said.unwrap_or_else(|_| Err(format!("it gives no answer in {} s", ANSWER.as_secs()))))
        });
    }
    for (process, said) in asked.join_all().await {
        match said {
            Ok(machine) => told.without.extend(machine),
            Err(why) => drop(told.silent.insert(process, why)),
        }
    }
    Ok(told)
}

/// Who we are. On a server that is root, and virtax's worker and raise-next start each monitor as root too.
fn me() -> u32 {
    // SAFETY: it only says who we are.
    unsafe { libc::geteuid() }
}

/// The monitors that run here, each with the socket at which it should listen, or with the reason why that is not known.
/// Its file has to have the name: `sudo` runs as root for everybody while it asks for the password.
fn running(processes: &Path) -> Result<BTreeMap<u32, Result<PathBuf, String>>, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", processes.display());
    let mut running = BTreeMap::new();
    for entry in fs::read_dir(processes).map_err(failed)? {
        let entry = entry.map_err(failed)?;
        let Some(number) = entry.file_name().to_str().and_then(|name| name.parse().ok()) else { continue };
        let process = entry.path();
        let program = program_of(&process);
        if program.as_ref().is_ok_and(|program| !program.as_deref().is_some_and(is_monitor)) {
            continue;
        }
        let socket = match by_another(&process) {
            Ok(true) => continue,
            Ok(false) => program.and_then(|_| orders(&process)),
            Err(why) => Err(why),
        };
        // Or it ended while we looked.
        if socket.is_ok() || program_of(&process) != Ok(None) {
            running.insert(number, socket);
        }
    }
    Ok(running)
}

fn is_monitor(program: &Path) -> bool {
    let program = program.to_string_lossy();
    // After an update of virtax the file is another one, and the kernel says so behind the name.
    Path::new(program.trim_end_matches(" (deleted)")).file_name() == Some(OsStr::new(MONITOR))
}

fn cannot(what: &str, error: &std::io::Error) -> String {
    format!("it cannot be looked at: {what}: {error}")
}

/// What this process runs. One that has ended runs nothing, and the kernel's own neither.
fn program_of(process: &Path) -> Result<Option<PathBuf>, String> {
    let look = || fs::read_link(process.join("exe"));
    // Of one that ends just now Linux says first that nobody may look, and that it is gone only when it is asked again
    // (fs/proc/base.c:1846 to 1854, proc_pid_readlink).
    match look().or_else(|_| look()) {
        Ok(program) => Ok(Some(program)),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound || error.raw_os_error() == Some(libc::ESRCH) => {
            Ok(None)
        }
        Err(error) => Err(cannot("exe", &error)),
    }
}

/// Whether it says that another user than ours runs it. virtax's monitors run as root. Any user can run the installed one,
/// with any words, or a program with a path that is too long to be said, and could make this server look worse with that.
fn by_another(process: &Path) -> Result<bool, String> {
    let status = fs::read(process.join("status")).map_err(|error| cannot("status", &error))?;
    // The name of the process stands there too, and its user can take any bytes for that.
    let status = String::from_utf8_lossy(&status);
    let me = me().to_string();
    // The real one, the effective one, and two more.
    let users = status.lines().find_map(|line| line.strip_prefix("Uid:")).unwrap_or_default();
    Ok(users.split_whitespace().any(|user| user != me))
}

/// Where a monitor takes orders.
fn orders(monitor: &Path) -> Result<PathBuf, String> {
    let words = fs::read(monitor.join("cmdline")).map_err(|error| cannot("cmdline", &error))?;
    let mut words = words.split(|byte| *byte == 0).skip_while(|word| *word != b"--orders").skip(1);
    let socket = words.next().filter(|socket| !socket.is_empty()).ok_or("it does not say where it takes orders")?;
    Ok(OsStr::from_bytes(socket).into())
}

/// The machine of the monitor that is this process, when a crash would end it, with the reason. Or why nobody can say it.
async fn lacking(process: u32, socket: &Path, kept: &Path, written: &Path) -> Result<Option<(String, String)>, String> {
    let nobody = |why: &dyn std::fmt::Display| format!("it cannot be asked at {}: {why}", socket.display());
    let other = tokio::net::UnixStream::connect(socket).await.and_then(|stream| stream.peer_cred());
    let other = other.map_err(|error| nobody(&error))?;
    if other.pid().and_then(|other| u32::try_from(other).ok()) != Some(process) || other.uid() != me() {
        return Err(nobody(&"another program listens there"));
    }
    let channel = || virtax_program::unix_channel(socket);
    let holding = VmmClient::new(channel()).holding(HoldingRequest::default()).await;
    let holding = holding.map_err(|status| format!("it does not say what it has: {}", status.message()))?;
    let Some(busy) = holding.into_inner().holding.and_then(at_work) else { return Ok(None) };
    let machine = busy.holding.unwrap_or_default().id;
    if !is_id(&machine) {
        return Err("what it calls its machine is no name of one".into());
    }
    let said = KeepingClient::new(channel()).protection(ProtectionRequest {}).await;
    let said = said.map(tonic::Response::into_inner).map_err(|status| status.message().into());
    let why = lacks(said, || missing(&kept.join(&machine).join(ORDER), written));
    Ok(why.map(|why| (machine, why)))
}

/// Whether virtax gives a machine such a name. It becomes a part of a path.
fn is_id(name: &str) -> bool {
    name.len() <= 64
        && name.strip_prefix("mch_").is_some_and(|rest| {
            !rest.is_empty() && rest.bytes().all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
        })
}

/// What the second Linux would not find of a machine: what its monitor writes of it, in the file `order`, and what
/// virtax's module writes down of its processors in a crash. `written` lists the machines that it would do that for, with
/// the number that the order has too, and how many processors of each.
fn missing(order: &Path, written: &Path) -> Option<String> {
    if !order.exists() {
        return Some("nothing of it is kept any more".into());
    }
    // Before the list: a machine that the module takes between these two is not accused then.
    let order = record::newest(order).ok().flatten().and_then(|(_, order)| Order::decode(&order[..]).ok());
    let Some(order) = order else { return Some("what is kept of it does not read".into()) };
    let list = match fs::read_to_string(written) {
        Ok(list) => list,
        Err(error) => return Some(format!("{}: {error}", written.display())),
    };
    let same: Vec<u32> = list
        .lines()
        .filter_map(|line| {
            let (number, count) = line.strip_prefix("0x")?.split_once(' ')?;
            (u64::from_str_radix(number, 16) == Ok(order.crash)).then_some(count.trim().parse().ok()?)
        })
        .collect();
    match same[..] {
        [count] if count >= order.processors => None,
        [count] => Some(format!("a crash would write down {count} of its {} processors", order.processors)),
        [] => Some("a crash would write down none of its processors".into()),
        _ => Some("another machine has its number in what a crash would write down".into()),
    }
}

/// `missing`: what of the machine is not where the second Linux looks for it.
fn lacks(said: Result<Protection, String>, missing: impl FnOnce() -> Option<String>) -> Option<String> {
    match said {
        Err(why) => Some(format!("its monitor does not say: {why}")),
        Ok(said) if !said.lacks.is_empty() => Some(said.lacks.join("; ")),
        Ok(_) => missing(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_monitor_is_ready_when_somebody_listens_and_not_when_its_socket_has_a_name() {
        let socket = std::env::temp_dir().join(format!("raise-next-listens-{}", std::process::id()));
        assert!(!listens(&socket));
        // As between bind and listen: the name is there, and nobody listens.
        drop(std::os::unix::net::UnixListener::bind(&socket).expect("a socket"));
        assert!(socket.exists() && !listens(&socket));
        fs::remove_file(&socket).expect("removed");
        let listener = std::os::unix::net::UnixListener::bind(&socket).expect("a socket");
        assert!(listens(&socket));
        drop(listener);
        fs::remove_file(&socket).expect("removed");
    }

    #[tokio::test]
    async fn a_monitor_that_does_not_answer_counts_as_one_whose_machine_runs() {
        let folder = std::env::temp_dir().join(format!("raise-next-living-{}", std::process::id()));
        let moment = Duration::from_millis(50);
        assert_eq!(living(&folder, moment).await, Ok(vec![]), "nothing was started");
        fs::create_dir_all(&folder).expect("a folder");
        let socket = |name: &str| std::os::unix::net::UnixListener::bind(folder.join(name)).expect("a socket");
        drop(socket("raised-ended.sock"));
        let (_silent, _another) = (socket("raised-web-1.sock"), socket("storage.sock"));
        assert_eq!(living(&folder, moment).await, Ok(vec!["web-1".into()]));
        fs::remove_dir_all(&folder).expect("removed");
    }

    /// A folder like /proc, and one for sockets.
    struct Processes(PathBuf);

    impl Processes {
        fn new(name: &str) -> Self {
            let folder = std::env::temp_dir().join(format!("raise-next-{name}-{}", std::process::id()));
            fs::create_dir_all(folder.join("proc")).expect("a folder");
            Self(folder)
        }

        fn runs(&self, process: u32, program: &str, user: u32, words: &str) -> PathBuf {
            let process = self.0.join("proc").join(process.to_string());
            fs::create_dir(&process).expect("a folder");
            fs::write(process.join("comm"), format!("{MONITOR}\n")).expect("a name");
            std::os::unix::fs::symlink(program, process.join("exe")).expect("a link");
            let me = me();
            fs::write(process.join("status"), format!("Name:\tx\nUid:\t{user}\t{me}\t{me}\t{me}\n")).expect("users");
            fs::write(process.join("cmdline"), words.replace(' ', "\0")).expect("its words");
            process
        }

        /// A monitor that gets another `exe` while this file of it is read, and has no words from then on.
        fn changes(&self, process: u32, file: &str, change: impl Fn(&Path) -> std::io::Result<()> + Send + 'static) {
            let monitor = self.runs(process, PROGRAM, me(), "virtax-vmm --orders a ");
            let reads = monitor.join(file);
            fs::remove_file(&reads).expect("removed");
            let name = std::ffi::CString::new(reads.as_os_str().as_bytes()).expect("a name");
            // SAFETY: the name ends with a zero, and it lives until the call is over.
            assert_eq!(unsafe { libc::mkfifo(name.as_ptr(), 0o600) }, 0);
            // This opens once somebody reads it.
            std::thread::spawn(move || {
                let _reads = fs::File::options().write(true).open(reads).expect("it is read");
                change(&monitor.join("exe")).expect("changed");
                fs::write(monitor.join("cmdline"), "").expect("its words");
            });
        }

        /// A socket with this name, and the words of a monitor that should listen there.
        fn orders(&self, socket: &str) -> (PathBuf, String) {
            let socket = self.0.join(socket);
            let words = format!("virtax-vmm --orders {} --storage b ", socket.display());
            (socket, words)
        }

        async fn silent(&self) -> BTreeMap<u32, String> {
            let (processes, written) = (self.0.join("proc"), self.0.join("written"));
            let told = unprotected(&processes, &self.0, &written).await.expect("the folder reads");
            assert_eq!(told.without, BTreeMap::new(), "a monitor is no machine");
            told.silent
        }
    }

    impl Drop for Processes {
        fn drop(&mut self) {
            fs::remove_dir_all(&self.0).expect("removed");
        }
    }

    const PROGRAM: &str = "/usr/local/bin/virtax-vmm";

    #[tokio::test]
    async fn a_monitor_that_does_not_say_what_it_holds_is_named() {
        use std::os::unix::net::UnixListener;
        let here = Processes::new("silent");
        // This one has ended, and its parent has not heard of it yet. The kernel's own threads look like that too.
        fs::remove_file(here.runs(12, PROGRAM, me(), "").join("exe")).expect("removed");
        assert_eq!(here.silent().await, BTreeMap::new(), "nothing was started");
        let ((gone, one), (file, two), (mute, three)) = (here.orders("1"), here.orders("2"), here.orders("3"));
        // Nobody listens any more, a file has the name, another program listens there, and nothing is there.
        drop(UnixListener::bind(gone).expect("a socket"));
        fs::write(file, "").expect("a file");
        let mute = UnixListener::bind(mute).expect("a socket");
        for (process, words) in [(21, &one), (22, &two), (23, &three), (24, &here.orders("4").1)] {
            here.runs(process, PROGRAM, me(), words);
        }
        here.runs(25, "/usr/local/bin/virtax-vmm (deleted)", me(), "virtax-vmm --other ");
        // These run, and cannot be looked at.
        fs::remove_file(here.runs(26, PROGRAM, me(), &one).join("status")).expect("removed");
        fs::remove_file(here.runs(27, PROGRAM, me(), &one).join("cmdline")).expect("removed");
        here.runs(28, PROGRAM, me(), "");
        here.runs(std::process::id(), PROGRAM, me(), &three);
        let said = here.silent().await;
        assert_eq!(said.len(), 9, "{said:?}");
        for (process, what) in [(26, "status"), (27, "cmdline")] {
            let why = format!("it cannot be looked at: {what}: No such file or directory (os error 2)");
            assert_eq!(said[&process], why);
        }
        assert_eq!([25, 28].map(|process| &*said[&process]), ["it does not say where it takes orders"; 2]);
        assert!(said[&21].ends_with("/1: Connection refused (os error 111)"), "{said:?}");
        assert!(said[&23].ends_with("/3: another program listens there"), "{said:?}");
        assert_eq!(said[&std::process::id()], "it gives no answer in 2 s");
        drop(mute);
    }

    #[test]
    fn a_monitor_that_ends_while_it_is_looked_at_is_left_out() {
        let here = Processes::new("ends");
        for (process, file) in [(41, "status"), (42, "cmdline")] {
            here.changes(process, file, |exe| fs::remove_file(exe));
        }
        assert_eq!(running(&here.0.join("proc")), Ok(BTreeMap::new()));
    }

    #[test]
    fn a_process_whose_program_cannot_be_read_is_not_taken_for_one_that_has_ended() {
        let here = Processes::new("unread");
        // Where the link should be is a file: that is neither a program nor the end of a process.
        let unread = |exe: &Path| fs::remove_file(exe).and_then(|()| fs::write(exe, ""));
        unread(&here.runs(43, PROGRAM, me(), "virtax-vmm --orders a ").join("exe")).expect("planted");
        here.changes(44, "cmdline", unread);
        // Any user can bring that about for a program of theirs, with a path that is too long to be said.
        unread(&here.runs(45, PROGRAM, me() + 1, "virtax-vmm --orders a ").join("exe")).expect("planted");
        let said = running(&here.0.join("proc")).expect("the folder reads");
        assert_eq!(said.len(), 2, "{said:?}");
        let [one, two] = [43, 44].map(|process| said[&process].clone().expect_err("it says nothing"));
        assert_eq!(one, "it cannot be looked at: exe: Invalid argument (os error 22)");
        assert_eq!(two, "it does not say where it takes orders");
    }

    #[tokio::test]
    async fn a_socket_that_takes_nobody_any_more_holds_nobody_up() {
        use std::os::{fd::AsRawFd, unix::net::UnixStream};
        let here = Processes::new("full");
        let (socket, words) = here.orders("full");
        let full = std::os::unix::net::UnixListener::bind(&socket).expect("a socket");
        // SAFETY: the socket is open. It lets one wait now, and that one is here.
        assert_eq!(unsafe { libc::listen(full.as_raw_fd(), 0) }, 0);
        let _waits = UnixStream::connect(&socket).expect("it takes one");
        here.runs(std::process::id(), PROGRAM, me(), &words);
        let said = tokio::time::timeout(Duration::from_secs(15), here.silent()).await.expect("an end");
        assert_eq!(said.keys().collect::<Vec<_>>(), [&std::process::id()], "{said:?}");
    }

    #[tokio::test]
    async fn what_other_users_run_is_no_monitor() {
        use std::io::Write;
        let here = Processes::new("others");
        let ((mute, one), (nonsense, two)) = (here.orders("mute"), here.orders("nonsense"));
        let _mute = std::os::unix::net::UnixListener::bind(mute).expect("a socket");
        let nonsense = std::os::unix::net::UnixListener::bind(nonsense).expect("a socket");
        std::thread::spawn(move || nonsense.incoming().flatten().for_each(|mut to| _ = to.write_all(b"\x1b[2Jno")));
        here.runs(31, PROGRAM, me() + 1, &one);
        here.runs(32, PROGRAM, me() + 1, &two);
        // As while it asks for the password.
        here.runs(33, "/usr/bin/sudo", me(), &one);
        // A user can give a process any bytes for a name.
        let status = here.runs(34, PROGRAM, me() + 1, &one).join("status");
        let other = me() + 1;
        fs::write(
            status,
            [&b"Name:\t\xff\n"[..], format!("Uid:\t{other}\t{other}\t{other}\t{other}\n").as_bytes()].concat(),
        )
        .expect("a status");
        assert_eq!(here.silent().await, BTreeMap::new());
        here.runs(std::process::id(), PROGRAM, me(), &two);
        let said = here.silent().await;
        assert!(said[&std::process::id()].starts_with("it does not say what it has: "), "{said:?}");
    }

    #[test]
    fn a_name_of_a_machine_is_no_way_out_of_its_folder() {
        assert!(is_id("mch_455439696e7adde869e0") && is_id("mch_comes_back"));
        for name in ["", "mch_", "web-1", "mch_/../../etc", "mch_\x1b[2J", &format!("mch_{}", "0".repeat(61))] {
            assert!(!is_id(name), "{name:?}");
        }
    }

    #[test]
    fn only_a_running_machine_of_which_nothing_lacks_is_protected() {
        let busy = |phase: Now, prepared| {
            Holding::Busy(Box::new(Busy { phase: phase.into(), prepared, ..Default::default() }))
        };
        for (holding, runs) in [
            (busy(Now::Running, false), true),
            (busy(Now::Paused, false), true),
            (busy(Now::Stopped, false), false),
            (busy(Now::Running, true), false),
            (Holding::Spare(Default::default()), false),
        ] {
            assert_eq!(at_work(holding).is_some(), runs);
        }
        let said = |why: &[&str]| {
            Ok(Protection { lacks: why.iter().map(|why| (*why).to_owned()).collect(), ..Default::default() })
        };
        assert_eq!(lacks(said(&[]), || None), None);
        assert_eq!(lacks(said(&["x", "y"]), || None).as_deref(), Some("x; y"));
        assert_eq!(lacks(said(&[]), || Some("z".into())).as_deref(), Some("z"));
        // The makers' own monitor does not know the question.
        assert_eq!(
            lacks(Err("unknown service".into()), || None).as_deref(),
            Some("its monitor does not say: unknown service")
        );
    }

    #[test]
    fn a_machine_that_a_crash_would_not_write_down_is_named() {
        let folder = std::env::temp_dir().join(format!("raise-next-missing-{}", std::process::id()));
        fs::create_dir_all(&folder).expect("a folder");
        let (file, written) = (folder.join(ORDER), folder.join("written"));
        assert_eq!(missing(&file, &written).as_deref(), Some("nothing of it is kept any more"));
        fs::write(&file, "").expect("written");
        assert_eq!(missing(&file, &written).as_deref(), Some("what is kept of it does not read"));
        fs::remove_file(&file).expect("removed");
        let order = Order { crash: 0x57, processors: 2, written: 2, ..Default::default() };
        let mut kept = record::Record::create(&file, 4096).expect("a record");
        assert!(kept.put(&order.encode_to_vec()));
        assert!(missing(&file, &written).is_some_and(|why| why.contains("written")), "the module says nothing");
        for (list, why) in [
            ("0x9 1\n0x57 2\n", None),
            ("0x57 1\n", Some("a crash would write down 1 of its 2 processors")),
            ("", Some("a crash would write down none of its processors")),
            ("0x9 1\n0x571 2\n", Some("a crash would write down none of its processors")),
            ("0x57 2\n0x57 2\n", Some("another machine has its number in what a crash would write down")),
        ] {
            fs::write(&written, list).expect("written");
            assert_eq!(missing(&file, &written).as_deref(), why, "{list:?}");
        }
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[test]
    fn only_a_machine_that_can_go_on_has_its_taps_named() {
        use virtax_vmm::proto::kept::{Devices, Unprotected};
        use virtax_vmm::{Fittings, PrepareRequest, Tap};
        let folder = std::env::temp_dir().join(format!("raise-next-taps-of-{}", std::process::id()));
        fs::create_dir_all(&folder).expect("a folder");
        assert!(taps_of(&folder, |_| true).is_empty(), "nothing is there");
        let taps = [("eth0", "tap7"), ("eth1", "tap9")];
        let taps = taps.map(|(net, tap)| Tap { net: net.into(), tap: tap.into(), ..Default::default() }).into();
        let prepare = PrepareRequest { fittings: Some(Fittings { taps, ..Default::default() }), ..Default::default() };
        let mut kept = record::Record::create(&folder.join(ORDER), 4096).expect("a record");
        let mut devices = record::Record::create(&folder.join("devices"), 4096).expect("a record");
        let mut has = |nets: &[&str]| {
            let net = |name: &&str| saved::Device {
                name: (*name).into(),
                kind: saved::Kind::Net.into(),
                ..Default::default()
            };
            let devices_now = Devices { devices: nets.iter().map(net).collect(), ..Default::default() };
            assert!(devices.put(&devices_now.encode_to_vec()));
        };
        has(&["eth0", "eth1"]);
        let mut named = |phase: Phase, unprotected: &[&str], written: u64| {
            let unprotected =
                unprotected.iter().map(|why| Unprotected { why: (*why).into(), by_panic: true }).collect();
            let prepare = Some(prepare.clone());
            let order = Order { prepare, phase: phase.into(), unprotected, crash: 0x57, ..Default::default() };
            assert!(kept.put(&order.encode_to_vec()));
            taps_of(&folder, |number| number == written)
        };
        assert_eq!(named(Phase::Running, &[], 0x57), ["tap7", "tap9"]);
        assert_eq!(named(Phase::Paused, &[], 0x57), ["tap7", "tap9"]);
        assert!(!handed_out(&folder));
        assert!(named(Phase::Starting, &[], 0x57).is_empty());
        assert_eq!(named(Phase::HandedOut, &[], 0x57), ["tap7", "tap9"], "it comes back held");
        assert!(handed_out(&folder));
        assert!(named(Phase::Running, &["it has a shadow stack"], 0x57).is_empty());
        assert!(named(Phase::Running, &[], 0x58).is_empty(), "the crash wrote another one down");
        // As when the Linux ended between the order for a net and its device.
        has(&["eth0"]);
        assert_eq!(named(Phase::Running, &[], 0x57), ["tap7"]);
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[test]
    fn a_machine_whose_order_does_not_read_may_run_on_another_server() {
        let folder = std::env::temp_dir().join(format!("raise-next-unread-order-{}", std::process::id()));
        let place = folder.join(ORDER);
        // A read of it fails.
        fs::create_dir_all(&place).expect("a folder");
        assert!(handed_out(&folder));
        fs::remove_dir(&place).expect("removed");
        for bytes in [&b""[..], b"no record"] {
            fs::write(&place, bytes).expect("written");
            assert!(handed_out(&folder), "{bytes:?}");
        }
        fs::remove_file(&place).expect("removed");
        // Nothing in it is whole yet, or what is whole is no order.
        let mut kept = record::Record::create(&place, 4096).expect("a record");
        assert!(handed_out(&folder));
        assert!(kept.put(b"\xff"));
        assert!(handed_out(&folder) && taps_of(&folder, |_| true).is_empty());
        for phase in [Phase::Starting, Phase::Running, Phase::Paused] {
            assert!(kept.put(&Order { phase: phase.into(), ..Default::default() }.encode_to_vec()));
            assert!(!handed_out(&folder), "{phase:?}");
        }
        fs::remove_dir_all(&folder).expect("removed");
    }

    #[tokio::test]
    async fn one_machine_that_cannot_go_on_holds_up_no_other() {
        let machines = ["bad", "good", "late", "long", "wrong"].map(String::from);
        let patience = Duration::from_millis(50);
        let mut heard = Vec::new();
        let go_on = |machine: String| async move {
            match &*machine {
                "bad" => Err("its tap is not there".into()),
                "late" => within(patience, std::future::pending()).await,
                "long" => Err("a line\n".repeat(10_000)),
                "wrong" => panic!("planted by this test"),
                _ => Ok(()),
            }
        };
        let said = |machine: &str, result: &Result<(), String>| heard.push((machine.to_owned(), result.is_ok()));
        let all = tokio::time::timeout(Duration::from_secs(5), each(&machines, go_on, said));
        let refused = all.await.expect("a machine that takes for ever is given up");
        assert_eq!(refused.keys().collect::<Vec<_>>(), ["bad", "late", "long", "wrong"]);
        assert_eq!(refused["bad"], "its tap is not there");
        assert_eq!(refused["late"], "it was not back after 50 ms");
        assert!(refused["wrong"].contains("broke off"), "{}", refused["wrong"]);
        assert_eq!((refused["long"].len(), refused["long"].contains('\n')), (REASON, false));
        // Each one is heard of once, and the good one does not wait for the late one.
        assert_eq!(heard.len(), 5);
        assert_eq!(heard.last(), Some(&("late".into(), false)));
        assert!(heard.contains(&("good".into(), true)));
    }

    #[test]
    fn a_machine_goes_on_only_with_its_disks() {
        let busy = |phase: Now, built: bool, lost: &[&str]| {
            stands(Holding::Busy(Box::new(Busy {
                phase: phase.into(),
                built: built.then(Default::default),
                lost: lost.iter().map(|disk| (*disk).into()).collect(),
                ..Default::default()
            })))
        };
        assert_eq!(busy(Now::Running, true, &[]), Some(Back::On));
        assert_eq!(busy(Now::Running, true, &["boot"]), Some(Back::Waits(vec!["boot".into()])));
        // Its disks are attached when it is told to run.
        assert_eq!(busy(Now::Paused, true, &["boot"]), Some(Back::Still));
        // Its monitor takes it down, and has not said so yet.
        assert_eq!(busy(Now::Running, false, &[]), None);
        assert_eq!(busy(Now::Stopped, false, &[]), Some(Back::Ended(String::new())));
        assert_eq!(stands(Holding::Spare(Default::default())), Some(Back::Ended(String::new())));
    }

    #[tokio::test]
    async fn the_disks_of_a_machine_are_waited_for_and_not_for_ever() {
        use std::cell::{Cell, RefCell};
        let waits = |disks: &[&str]| Some(Back::Waits(disks.iter().map(|disk| (*disk).into()).collect()));
        let ended = Back::Ended("it was on its way to another server".into());
        // What the monitor says from one question to the next, and what is heard of it.
        let run = async |said: &[Option<Back>], long: u64| {
            let (at, heard) = (Cell::new(0), RefCell::new(Vec::new()));
            let ask = || {
                let now = said[at.get().min(said.len() - 1)].clone();
                at.set(at.get() + 1);
                async { now }
            };
            let hears = |disks: &[String]| heard.borrow_mut().push(disks.join(" "));
            let back = attached(ask, Duration::from_millis(long), hears).await;
            (back, heard.into_inner())
        };
        let long = 60_000;
        assert_eq!(run(&[Some(Back::On)], long).await, (Back::On, vec![]), "the usual one says one line");
        let one_by_one = [None, waits(&["boot", "data"]), waits(&["data"]), Some(Back::On)];
        assert_eq!(run(&one_by_one, long).await, (Back::On, vec!["boot data".into()]));
        let refused = [waits(&["boot"]), None, Some(ended.clone())];
        assert_eq!(run(&refused, long).await, (ended, vec!["boot".into()]));
        let late = run(&[waits(&["boot", "data"]), waits(&["data"])], 30).await;
        assert_eq!(late, (Back::Waits(vec!["data".into()]), vec!["boot data".into()]));
        let unknown = "its monitor does not say which";
        assert_eq!(run(&[None], 30).await, (Back::Waits(vec![unknown.into()]), vec![unknown.into()]));
        let silent = attached(std::future::pending::<Option<Back>>, Duration::from_millis(30), |_: &[String]| ());
        assert_eq!(silent.await, Back::Waits(vec![unknown.into()]), "it does not answer at all");
    }

    #[tokio::test]
    async fn a_machine_whose_monitor_is_gone_does_not_go_on() {
        let socket = std::env::temp_dir().join(format!("raise-next-gone-{}", std::process::id()));
        drop(std::os::unix::net::UnixListener::bind(&socket).expect("a socket"));
        assert_eq!(asked(&socket).await, Some(Back::Ended("its monitor is gone".into())));
        fs::remove_file(&socket).expect("removed");
    }

    #[tokio::test]
    async fn a_monitor_opens_its_taps_as_soon_as_they_are_up_and_not_before() {
        let folder = std::env::temp_dir().join(format!("raise-next-taps-{}", std::process::id()));
        let (over, network) = watch::channel(None);
        let names = ["one", "two"].map(String::from);
        let set = |tap: &str, flags: &str| {
            fs::create_dir_all(folder.join(tap)).expect("a folder");
            fs::write(folder.join(tap).join("flags"), flags).expect("the flags");
        };
        let mut wait = Box::pin(taps(&folder, names.iter(), network.clone()));
        let mut soon = async || tokio::time::timeout(Duration::from_millis(40), &mut wait).await;
        set("one", "0x1003\n");
        assert!(soon().await.is_err(), "the second one is not there");
        set("two", "0x1002\n");
        assert!(soon().await.is_err(), "the second one is down");
        set("two", "0x1003\n");
        assert_eq!(soon().await, Ok(Ok(())), "both are up");
        // One that is up is good, whatever was said of it. One that is down has no door.
        let why = names.clone().map(|name| (name, "no door".to_owned()));
        over.send_replace(Some(Arc::new(why.into())));
        assert_eq!(taps(&folder, names.iter(), network.clone()).await, Ok(()));
        set("two", "0x1002\n");
        let refused = taps(&folder, names.iter(), network.clone()).await;
        assert_eq!(refused, Err("its tap two is not up: no door".into()));
        fs::remove_dir_all(&folder).expect("removed");
        over.send_replace(Some(Arc::default()));
        let refused = taps(&folder, names.iter(), network).await;
        assert_eq!(refused, Err("its tap one is not up: the network left it so".into()));
    }
    #[tokio::test]
    async fn the_monitor_of_a_machine_that_does_not_go_on_is_ended() {
        let child = tokio::process::Command::new("sleep").arg("60").spawn().expect("a program");
        let number = child.id().expect("a number");
        let runs = || {
            let stat = fs::read_to_string(format!("/proc/{number}/stat")).unwrap_or_default();
            stat.rsplit_once(") ").is_some_and(|(_, rest)| !rest.starts_with(['Z', 'X']))
        };
        assert!(runs());
        // It holds the machine's taps, and in them what was sent to the machine.
        drop(Monitor(Some(child)));
        for _ in 0..200 {
            if !runs() {
                return;
            }
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        panic!("it still runs");
    }
}
