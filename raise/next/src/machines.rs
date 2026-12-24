//! The machines that were kept, each one brought back on its own: one that cannot go on is named with its reason and
//! holds up none of the others.

use crate::{programs, whole};
use prost::Message;
use raise_state::record::Record;
use raise_state::room::Room;
use raise_state::state;
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::OsStr;
use std::fs;
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::net::UnixStream;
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

/// The file without which nothing in a machine's folder is a machine (docs/KEPT.md). The folder of one that ended stays,
/// and so does the one of a machine that was never kept: they are not here to go on, and virtax starts what is to run.
const ORDER: &str = "order";
/// How many bytes the reason of one machine may have.
const REASON: usize = 700;

/// The names of all machines that were kept. A name that begins with a dot is none (docs/KEPT.md).
pub fn kept(folder: &Path) -> Result<Vec<String>, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", folder.display());
    let mut names = Vec::new();
    let entries = match fs::read_dir(folder) {
        // The monitor of a kept machine makes it, and none ran here yet.
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(names),
        entries => entries.map_err(failed)?,
    };
    for entry in entries {
        let entry = entry.map_err(failed)?;
        let name = entry.file_name();
        let name = name.to_str().ok_or_else(|| format!("{name:?} is no name of a machine"))?;
        if !name.starts_with('.') && entry.path().join(ORDER).exists() {
            names.push(name.to_owned());
        }
    }
    names.sort();
    Ok(names)
}

/// The taps of a machine's network, or none when its monitor had written down that it cannot go on, or when the crash
/// wrote nothing down about it. `written` says that by the number that the record has for a machine: the folder of one
/// that an earlier crash ended can still be there. The network does not wait for the rest of a machine to be read, and
/// what that shows is not known here.
pub fn taps_of(directory: &Path, written: impl Fn(u64) -> bool) -> Vec<String> {
    let order = record::newest(&directory.join(ORDER)).ok().flatten();
    let order = order.and_then(|(_, order)| Order::decode(&order[..]).ok()).unwrap_or_default();
    let runs = matches!(order.phase(), Phase::Running | Phase::Paused);
    if !runs || !order.unprotected.is_empty() || !written(order.crash) {
        return Vec::new();
    }
    // One whose devices cannot be read does not go on either, and says so itself.
    keep::taps(order, directory).unwrap_or_default()
}

/// Has each machine go on by `go_on`, all at the same time. `said` hears of each one as soon as it is over, and the
/// answer has why the others do not go on.
pub async fn each<F, Work>(
    machines: &[String],
    go_on: F,
    mut said: impl FnMut(&str, &Result<(), String>),
) -> BTreeMap<String, String>
where
    F: Fn(String) -> Work,
    Work: Future<Output = Result<(), String>> + Send + 'static,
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
    UnixStream::connect(socket).is_ok()
}

/// The process that listens there.
fn listener(socket: &Path) -> Option<u32> {
    let stream = UnixStream::connect(socket).ok()?;
    let mut peer = libc::ucred { pid: 0, uid: 0, gid: 0 };
    let mut size = size_of_val(&peer) as libc::socklen_t;
    // SAFETY: the socket is open, and the kernel writes at most `size` bytes into `peer`, which is that large.
    let failed = unsafe {
        libc::getsockopt(stream.as_raw_fd(), libc::SOL_SOCKET, libc::SO_PEERCRED, (&raw mut peer).cast(), &mut size)
    };
    if failed == 0 { u32::try_from(peer.pid).ok() } else { None }
}

/// What all machines share on their way back.
#[derive(Clone)]
pub struct Way {
    /// The room of the crash path, and the number of the record in it that counts.
    pub room: Arc<Room>,
    pub number: u64,
    /// How long one step of a machine may take. The network has patience of its own.
    pub patience: Duration,
    /// Whether it is over with the network, and how long a machine waits for that word.
    pub network: watch::Receiver<Over>,
    pub network_patience: Duration,
}

/// Brings one machine back: what the monitor kept of it, what the crash wrote down of its processors, and a new
/// monitor that goes on with both (docs/KEPT.md).
///
/// All that needs no network is done while that comes up. The monitor opens its taps as soon as they are there: a frame
/// that comes before the machine runs then waits in the tap, and is not lost.
pub async fn go_on(machine: String, way: Way) -> Result<(), String> {
    let log = programs::socket(&machine).with_extension("log");
    bring(machine, way).await.map_err(|why| programs::with_last_words(&why, &log))
}

async fn bring(machine: String, way: Way) -> Result<(), String> {
    let refused = |what: &'static str| move |status: tonic::Status| format!("{what}: {}", status.message());
    let begun = async {
        let directory = Path::new(programs::MACHINES).join(&machine);
        let kept = load(&directory, After::Panic).map_err(|why| why.to_string())?;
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
/// virtax's program that runs one machine, as the kernel names its process.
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
/// itself, so it is looked up here whether that is still there.
pub async fn unprotected(processes: &Path, monitors: &Path, kept: &Path) -> Result<Told, String> {
    let mut told = ask(processes, monitors, kept).await?;
    // One that starts or ends does not listen for a moment. What is silent at two looks one after the other stays so.
    for _ in 0..AGAIN {
        if told.silent.is_empty() {
            break;
        }
        tokio::time::sleep(LATER).await;
        let next = ask(processes, monitors, kept).await?;
        let same = next.silent.keys().eq(told.silent.keys());
        told = next;
        if same {
            break;
        }
    }
    Ok(told)
}

async fn ask(processes: &Path, monitors: &Path, kept: &Path) -> Result<Told, String> {
    let running = running(processes)?;
    let mut sockets: BTreeSet<PathBuf> = running.values().cloned().collect();
    match fs::read_dir(monitors) {
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
        there => {
            for socket in there.map_err(|error| format!("{}: {error}", monitors.display()))? {
                let socket = socket.map_err(|error| format!("{}: {error}", monitors.display()))?.path();
                if socket.extension().is_some_and(|end| end == "sock") {
                    sockets.insert(socket);
                }
            }
        }
    }
    let mut asked = JoinSet::new();
    for socket in sockets {
        // One that has ended leaves its name behind.
        let Some(process) = listener(&socket) else { continue };
        let kept = kept.to_owned();
        asked.spawn(async move { (process, lacking(&socket, &kept).await) });
    }
    let (mut told, mut heard) = (Told::default(), BTreeSet::new());
    for (process, said) in asked.join_all().await {
        match said {
            Ok(machine) => {
                heard.insert(process);
                told.without.extend(machine);
            }
            Err(why) => {
                told.silent.insert(process, why);
            }
        }
    }
    for (process, socket) in running {
        if !heard.contains(&process) {
            told.silent.entry(process).or_insert_with(|| format!("it does not listen at {}", socket.display()));
        }
    }
    Ok(told)
}

/// The monitors that run here, each with the socket at which it should listen.
fn running(processes: &Path) -> Result<BTreeMap<u32, PathBuf>, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", processes.display());
    let mut running = BTreeMap::new();
    for entry in fs::read_dir(processes).map_err(failed)? {
        let entry = entry.map_err(failed)?;
        let Some(process) = entry.file_name().to_str().and_then(|name| name.parse().ok()) else { continue };
        // One that has ended meanwhile does not read, and has no words any more.
        let Ok(name) = fs::read_to_string(entry.path().join("comm")) else { continue };
        let Ok(words) = fs::read(entry.path().join("cmdline")) else { continue };
        if name.trim_end() != MONITOR || words.is_empty() {
            continue;
        }
        let mut words = words.split(|byte| *byte == 0).skip_while(|word| *word != b"--orders").skip(1);
        running.insert(process, words.next().map(|socket| OsStr::from_bytes(socket).into()).unwrap_or_default());
    }
    Ok(running)
}

/// The machine at this monitor that a crash would end, with the reason, or why the monitor does not say.
async fn lacking(socket: &Path, kept: &Path) -> Result<Option<(String, String)>, String> {
    let channel = || virtax_program::unix_channel(socket);
    let holding = match tokio::time::timeout(ANSWER, VmmClient::new(channel()).holding(HoldingRequest::default())).await
    {
        Err(_) => return Err(format!("it gives no answer in {} s", ANSWER.as_secs())),
        Ok(Err(status)) => return Err(format!("it does not say what it has: {}", status.message())),
        Ok(Ok(answer)) => answer.into_inner().holding,
    };
    let Some(busy) = holding.and_then(at_work) else { return Ok(None) };
    let machine = busy.holding.unwrap_or_default().id;
    let mut keeping = KeepingClient::new(channel());
    let said = match tokio::time::timeout(ANSWER, keeping.protection(ProtectionRequest {})).await {
        Err(_) => Err(format!("no answer in {} s", ANSWER.as_secs())),
        Ok(said) => said.map(tonic::Response::into_inner).map_err(|status| status.message().into()),
    };
    let there = kept.join(&machine).join(ORDER).exists();
    Ok(lacks(said, there).map(|why| (machine, why)))
}

/// `there`: what its monitor writes of the machine is where the second Linux looks for it.
fn lacks(said: Result<Protection, String>, there: bool) -> Option<String> {
    match said {
        Err(why) => Some(format!("its monitor does not say: {why}")),
        Ok(said) if !said.lacks.is_empty() => Some(said.lacks.join("; ")),
        Ok(_) => (!there).then(|| "nothing of it is kept any more".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_folders_of_machines_are_machines() {
        let folder = std::env::temp_dir().join(format!("raise-next-machines-{}", std::process::id()));
        for name in ["two", "one", ".assets", "ended"] {
            fs::create_dir_all(folder.join(name)).expect("a folder");
            fs::write(folder.join(name).join(if name == "ended" { "access" } else { ORDER }), "").expect("a file");
        }
        fs::write(folder.join("note"), "").expect("a file");
        assert_eq!(kept(&folder), Ok(vec!["one".into(), "two".into()]));
        assert!(kept(&folder.join("note")).is_err_and(|why| why.contains("raise-next-machines")));
        fs::remove_dir_all(&folder).expect("removed");
        assert_eq!(kept(&folder), Ok(vec![]));
    }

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

    #[tokio::test]
    async fn a_monitor_that_does_not_say_what_it_holds_is_named() {
        let folder = std::env::temp_dir().join(format!("raise-next-unprotected-{}", std::process::id()));
        let (processes, monitors, elsewhere) = (folder.join("proc"), folder.join("vmm"), folder.join("other"));
        let silent = async || {
            let told = unprotected(&processes, &monitors, &folder).await.expect("the folders read");
            assert_eq!(told.without, BTreeMap::new(), "a monitor is no machine");
            told.silent
        };
        assert!(unprotected(&processes, &monitors, &folder).await.is_err(), "nobody knows which monitors run");
        let runs = |process: u32, name: &str, words: &str| {
            let process = processes.join(process.to_string());
            fs::create_dir_all(&process).expect("a folder");
            fs::write(process.join("comm"), format!("{name}\n")).expect("a name");
            fs::write(process.join("cmdline"), words.replace(' ', "\0")).expect("its words");
        };
        let orders = |socket: &Path| format!("/usr/local/bin/virtax-vmm --orders {} --storage b ", socket.display());
        runs(12, "virtax-worker", "/usr/local/bin/virtax-worker --orders gone.sock ");
        // This one has ended, and its parent has not heard of it yet.
        runs(13, MONITOR, "");
        assert_eq!(silent().await, BTreeMap::new(), "nothing was started");
        for folder in [&monitors, &elsewhere] {
            fs::create_dir(folder).expect("a folder");
        }
        let listens = |socket: &Path| std::os::unix::net::UnixListener::bind(socket).expect("a socket");
        drop(listens(&monitors.join("vmm.1.sock")));
        assert_eq!(silent().await, BTreeMap::new(), "that one has ended");
        // Its name is there and nobody listens, a file has its name, another one listens there, and nothing is there.
        fs::write(monitors.join("vmm.2.sock"), "").expect("a file");
        let here = std::process::id();
        let (mute, _other) = (listens(&monitors.join("vmm.3.sock")), listens(&monitors.join("assets")));
        for (process, name) in [(21, "vmm.1.sock"), (22, "vmm.2.sock"), (23, "vmm.3.sock"), (24, "vmm.4.sock")] {
            runs(process, MONITOR, &orders(&monitors.join(name)));
        }
        runs(25, MONITOR, "/usr/local/bin/virtax-vmm --other ");
        let said = silent().await;
        assert_eq!(said.keys().copied().collect::<BTreeSet<_>>(), BTreeSet::from([21, 22, 23, 24, 25, here]));
        assert!(said[&22].starts_with("it does not listen at ") && said[&22].ends_with("vmm.2.sock"), "{said:?}");
        assert_eq!(said[&here], "it gives no answer in 2 s");
        drop(mute);
        for process in 21..=25 {
            fs::remove_dir_all(processes.join(process.to_string())).expect("removed");
        }
        // Where virtax's worker puts the sockets is a setting of it.
        let _mute = listens(&elsewhere.join("vmm.5.sock"));
        runs(here, MONITOR, &orders(&elsewhere.join("vmm.5.sock")));
        assert_eq!(silent().await, BTreeMap::from([(here, "it gives no answer in 2 s".into())]));
        fs::remove_dir_all(&folder).expect("removed");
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
        assert_eq!(lacks(said(&[]), true), None);
        assert_eq!(lacks(said(&["x", "y"]), true).as_deref(), Some("x; y"));
        assert_eq!(lacks(said(&[]), false).as_deref(), Some("nothing of it is kept any more"));
        // The makers' own monitor does not know the question.
        assert_eq!(
            lacks(Err("unknown service".into()), true).as_deref(),
            Some("its monitor does not say: unknown service")
        );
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
        assert!(named(Phase::Starting, &[], 0x57).is_empty());
        assert!(named(Phase::HandedOut, &[], 0x57).is_empty());
        assert!(named(Phase::Running, &["it has a shadow stack"], 0x57).is_empty());
        assert!(named(Phase::Running, &[], 0x58).is_empty(), "the crash wrote another one down");
        // As when the Linux ended between the order for a net and its device.
        has(&["eth0"]);
        assert_eq!(named(Phase::Running, &[], 0x57), ["tap7"]);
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
