//! Whether the machines of this worker could go on should this host's Linux
//! end now. Each vmm keeps its machine by itself when its environment names
//! the folder ([`FOLDER`]), and says why when it cannot. An ordinary machine
//! runs all the same, and its `waiting` says that it is not protected; one
//! kept strictly ([`Cluster::kept_strictly`]) is not started without
//! protection. What a vmm says is the machine's half of it. The host's half is
//! that a second Linux stands ready ([`SecondLinux`]): a machine is protected
//! when neither lacks anything.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use anyhow::bail;
use tokio_util::sync::CancellationToken;
use virtax_vmm::proto::kept;
use virtax_vmm::proto::kept::keeping_client::KeepingClient;

use super::known::Known;
use super::{
    ASKING, Cluster, Hand, Held, Holding, Leaving, Orders, Processes, Shared, Steer, Worker, again,
    durable, guard, holding, lock, phase, refused, unless_stopped, vmm,
};
use crate::names::MachineId;
use crate::proto::{MachineProtection, ProtectionSaid};
use crate::second_linux::SecondLinux;
use crate::state::{Machine, Phase, State};
use crate::waiting;

/// The environment variable that names the folder a vmm keeps its machine
/// in, below the machine's id.
pub const FOLDER: &str = "VIRTAX_KEEP_MACHINES";
/// The memory of a Linux that crashed: only the Linux that the crash started
/// has it.
const DEAD: &str = "/proc/vmcore";
/// What stands before the reasons for which a machine is not protected.
pub(super) const UNPROTECTED: &str = "not protected: ";
/// Why a start ends whose vmm does not answer that it let the machine run.
pub(super) const SAYS_NOT_THAT_IT_RUNS: &str = "its vmm does not say in time that it runs";
/// The detail of a start refused because the machine cannot be kept.
const NOT_KEPT: &str = "virtax.vmm.kept.NotKept";
/// Why it is not known whether a host is ready that says nothing of it.
const NOT_TOLD: &str = "the worker was not told whether this server is ready";

/// Why it is not known whether a machine is protected whose vmm names nothing
/// that it lacks and does not say that it is either.
const NOT_IN_WORDS: &str = "its vmm does not say in so many words that it is protected";

/// What the machines here answered when all of them were asked last.
#[derive(Debug)]
struct Round {
    /// When the first of them was asked, and how far this worker followed the
    /// cluster then: of what was agreed later, no answer speaks.
    began: Instant,
    as_of: u64,
    /// What each answered, with the socket that it answered at.
    machines: Vec<(PathBuf, MachineProtection)>,
}

/// Where the machines are kept, and how long the start of one kept strictly
/// is looked at.
#[derive(Debug, Clone)]
pub struct Keeps {
    folder: PathBuf,
    /// What says whether the host itself is ready, if anything does.
    behind: Option<SecondLinux>,
    /// How long it may lack something.
    within: Duration,
    /// How long it has to lack nothing once it runs: what one of its disks
    /// lacks shows only as the machine starts that disk.
    steady: Duration,
    /// How often every vmm is asked while nothing else asks for it.
    every: Duration,
    /// Whether this host's Linux is the one that a crash started.
    after_a_crash: bool,
    /// The last round that ended; none before the first one did.
    round: Arc<Mutex<Option<Round>>>,
    /// Which vmm runs each machine now.
    sockets: super::Sockets,
}

impl Keeps {
    pub fn new(folder: PathBuf, within: Duration, steady: Duration, every: Duration) -> Self {
        Self {
            folder,
            behind: None,
            within,
            steady,
            every,
            after_a_crash: false,
            round: Arc::default(),
            sockets: super::Sockets::default(),
        }
    }

    /// As it is after a round that began at `as_of`, in which the vmms at these
    /// sockets answered this.
    #[cfg(test)]
    pub fn after_a_round(self, as_of: u64, machines: Vec<(PathBuf, MachineProtection)>) -> Self {
        *lock(&self.round) = Some(Round {
            began: Instant::now(),
            as_of,
            machines,
        });
        self
    }

    /// The same for the worker whose machines run at `sockets`.
    pub fn with_sockets(mut self, sockets: super::Sockets) -> Self {
        self.sockets = sockets;
        self
    }

    /// The same on a host that says whether it is ready itself.
    pub fn with_second_linux(mut self, behind: Option<SecondLinux>) -> Self {
        self.behind = behind;
        self
    }

    /// The same on a host whose Linux is, or is not, the one that a crash
    /// started.
    pub fn after_a_crash(mut self, after: bool) -> Self {
        self.after_a_crash = after;
        self
    }

    pub fn from_environment() -> anyhow::Result<Option<Self>> {
        let Some(folder) = std::env::var_os(FOLDER) else {
            return Ok(None);
        };
        anyhow::ensure!(!folder.is_empty(), "{FOLDER} is set and names no folder");
        let keeps = Self::new(
            folder.into(),
            Duration::from_secs(10),
            Duration::from_secs(2),
            super::TICK,
        );
        let keeps = keeps.with_second_linux(SecondLinux::from_environment()?);
        Ok(Some(keeps.after_a_crash(Path::new(DEAD).exists())))
    }

    /// The machines of which something is kept, each with its folder.
    pub(super) fn machines(&self) -> BTreeMap<MachineId, PathBuf> {
        let folders = std::fs::read_dir(&self.folder).into_iter().flatten();
        folders
            .flatten()
            .filter(|entry| entry.file_type().is_ok_and(|is| is.is_dir()))
            .filter_map(|entry| Some((entry.file_name().into_string().ok()?, entry.path())))
            // What the machines share.
            .filter(|(name, _)| !name.starts_with('.'))
            .map(|(name, folder)| (MachineId(name), folder))
            .collect()
    }

    /// What this worker tells a control node that asks of its host, as that is
    /// now, and of its machines, as they were asked last. What is not known is
    /// said to be so: whoever reads it is not to take it for a yes. Of a machine
    /// that another vmm runs since, nothing is said until that one was asked.
    pub fn said(&self) -> ProtectionSaid {
        let known = match &self.behind {
            Some(behind) => behind.known(),
            None => Err(NOT_TOLD.into()),
        };
        let (server_lacks, server_unknown) = match known {
            Ok(lacks) => (lacks, None),
            Err(why) => (Vec::new(), Some(why)),
        };
        let mut said = ProtectionSaid {
            server_ready: server_lacks.is_empty() && server_unknown.is_none(),
            server_lacks,
            server_unknown,
            ..Default::default()
        };
        if let Some(round) = &*lock(&self.round) {
            let runs = self.sockets.read();
            let runs = runs.expect("the sockets are not poisoned");
            let still = |(socket, told): &&(PathBuf, MachineProtection)| {
                runs.get(&MachineId(told.machine.clone())) == Some(socket)
            };
            let ago = round.began.elapsed().as_millis();
            said.asked_ms_ago = Some(u64::try_from(ago).unwrap_or(u64::MAX));
            said.as_of = Some(round.as_of);
            let machines = round.machines.iter().filter(still);
            said.machines = machines.map(|(_, told)| told.clone()).collect();
        }
        said
    }

    fn host_lacks(&self) -> Vec<String> {
        let behind = self.behind.as_ref();
        behind.map(SecondLinux::lacks).unwrap_or_default()
    }

    /// What is told of a machine here that lacks `lacks`, on a host that
    /// itself lacks `host`. A host whose Linux crashed makes itself ready for
    /// another crash. That one which cannot is not ready until it is restarted
    /// is no fault of the machine, and a person has to know what each way
    /// costs.
    fn unprotected(&self, lacks: &[String], host: &[String]) -> String {
        let why = [lacks, host].concat().join("; ");
        let not_written = |lack: &String| lack.starts_with(virtax_vmm::keep::NOT_WRITTEN);
        let needs_one = || {
            let behind = self.behind.as_ref();
            behind.is_some_and(SecondLinux::needs_a_restart)
        };
        let until_restarted = self.after_a_crash && (lacks.iter().any(not_written) || needs_one());
        let costs = match until_restarted {
            false => "",
            true => {
                "a planned restart of this server, whose Linux crashed. The machine goes on as it is, but until that restart another crash would end it. The restart ends it as well, unless it is moved to another server first. It is "
            }
        };
        format!("{costs}{UNPROTECTED}{why}")
    }
}

/// Why a machine kept strictly is not let run, or was ended at its start.
fn not_started(why: &str) -> anyhow::Error {
    anyhow::anyhow!(
        "it has the label recovery=strict, so it is not let run without protection, and it would not be protected: {why}"
    )
}

/// What is told of a machine whose vmm ended it for good.
pub(super) fn ended_it(why: &str) -> String {
    format!("it came back, and its vmm ended it, since it must not run here: {why}")
}

/// Asks the vmm at `socket` how it keeps its machine.
pub(super) async fn asked(socket: &Path) -> Result<kept::Protection, tonic::Status> {
    let mut keeping = KeepingClient::new(virtax_program::unix_channel(socket));
    let asked = keeping.protection(kept::ProtectionRequest {});
    match tokio::time::timeout(ASKING, asked).await {
        Ok(protection) => protection.map(tonic::Response::into_inner),
        Err(_) => Err(tonic::Status::deadline_exceeded("no answer in time")),
    }
}

/// The same, with why it does not say.
async fn answered(socket: &Path) -> Result<kept::Protection, String> {
    let asked = asked(socket).await;
    asked.map_err(|status| format!("its vmm does not say: {}", status.message()))
}

/// The same of the machine `id`: the vmm at `socket` answers for whatever it
/// holds, so it is asked for that too, once it answered.
pub(super) async fn answered_for(
    id: &MachineId,
    socket: &Path,
) -> Result<kept::Protection, String> {
    let protection = answered(socket).await?;
    let names_nothing = protection.lacks.is_empty() && protection.ended.is_empty();
    match holding(&mut crate::vmm::orders(socket)).await {
        Ok(Holding::Machine(held, ..)) if held == *id && names_nothing && !says_so(&protection) => {
            Err(NOT_IN_WORDS.into())
        }
        Ok(Holding::Machine(held, Phase::Running | Phase::Paused, ..)) if held == *id => {
            Ok(protection)
        }
        // It ended the machine, and says why.
        Ok(Holding::Machine(held, ..)) if held == *id && !protection.ended.is_empty() => {
            Ok(protection)
        }
        Ok(Holding::Machine(held, ..)) if held == *id => Err("its vmm does not run it".into()),
        Ok(Holding::Machine(held, ..)) => Err(format!(
            "at its socket the vmm of the machine {held} answers"
        )),
        Ok(Holding::Nothing) => Err("the vmm at its socket holds no machine".into()),
        Err(why) => Err(format!("its vmm does not say what it holds: {why:#}")),
    }
}

/// Asks the vmm at `socket` why its machine could not go on.
async fn lacks(socket: &Path) -> Result<Vec<String>, String> {
    answered(socket).await.map(|protection| protection.lacks)
}

/// Whether a vmm says that its machine would go on: since when, and that the
/// host writes down each of its processors. An answer with nothing in it lacks
/// nothing either and is not that.
fn says_so(protection: &kept::Protection) -> bool {
    protection.lacks.is_empty()
        && protection.ended.is_empty()
        && protection.since > 0
        && protection.processors > 0
        && protection.written >= protection.processors
}

/// What a control node is told of `id`, whose vmm answered `answer`.
pub(super) fn told(id: &MachineId, answer: &Result<kept::Protection, String>) -> MachineProtection {
    let mut told = MachineProtection {
        machine: id.0.clone(),
        ..Default::default()
    };
    match answer {
        Ok(protection) => {
            told.lacks.clone_from(&protection.lacks);
            if !protection.ended.is_empty() {
                told.lacks.push(ended_it(&protection.ended));
            }
            told.ready = says_so(protection);
        }
        Err(why) => told.unknown = Some(why.clone()),
    }
    told
}

/// Which disks and networks the vmm at `socket` does not have yet, though
/// `wanted` has them. They are agreed first and plugged in later, and the vmm
/// knows nothing of them before that.
pub(super) async fn missing(wanted: &Machine, socket: &Path) -> Option<String> {
    let Ok(Holding::Machine(_, _, has, ..)) = holding(&mut crate::vmm::orders(socket)).await else {
        return Some("its vmm does not say what it has".into());
    };
    let disks = wanted.disks.iter().filter(|disk| {
        // The boot disk is there from the start, as where devices are changed.
        disk.name != wanted.shape.boot && !has.blocks.contains(disk)
    });
    let nets = wanted.shape.nets.iter();
    let nets = nets.filter(|net| !has.nets.iter().any(|held| held.is(net)));
    let names: Vec<String> = disks
        .map(|disk| disk.name.to_string())
        .chain(nets.map(|net| net.name.to_string()))
        .collect();
    (!names.is_empty()).then(|| format!("its vmm does not have {} yet", names.join(", ")))
}

/// `told`, unless there is something `missing` that it says nothing of. What a
/// machine lacks already stays said.
pub(super) fn unless(missing: Option<String>, mut told: MachineProtection) -> MachineProtection {
    if let Some(why) = missing.filter(|_| told.ready) {
        told.ready = false;
        told.unknown = Some(why);
    }
    told
}

/// Waits until the machine at `socket` has lacked nothing for as long as it
/// has to, and no longer than `until`: then why it is not so. What the host
/// lacks counts only before the machine `runs`: it is no reason to end one
/// that does.
pub(super) async fn protected(
    keeps: &Keeps,
    socket: &Path,
    runs: bool,
    until: Instant,
) -> Result<(), String> {
    let steady = if runs { keeps.steady } else { Duration::ZERO };
    let mut last = String::from("its vmm does not say in time");
    let looks = async {
        let mut since = None;
        loop {
            let lacks = lacks(socket).await.map(|mut lacks| {
                if !runs {
                    lacks.extend(keeps.host_lacks());
                }
                lacks
            });
            last = match lacks {
                Ok(lacks) if lacks.is_empty() => {
                    let since: &Instant = since.get_or_insert_with(Instant::now);
                    if since.elapsed() >= steady {
                        return;
                    }
                    format!("it was not seen protected for {steady:?} in the time its start has")
                }
                lacks => {
                    since = None;
                    lacks.map_or_else(|why| why, |lacks| lacks.join("; "))
                }
            };
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    };
    let looked = tokio::time::timeout_at(until.into(), looks).await;
    looked.map_err(|_| last)
}

impl<C: Cluster, P: Processes> Hand<C, P> {
    /// Why the vmm of the machine here ended it for good: its storage server
    /// refused one of its disks, which is another server's now. None when the
    /// machine runs or ended in any other way, also with its vmm.
    async fn ended(&self) -> Result<Option<String>, tonic::Status> {
        let Some(running) = &self.running else {
            return Ok(None);
        };
        if self.shared.raised.is_none() || !self.shared.is_there(&running.socket) {
            return Ok(None);
        }
        match asked(&running.socket).await {
            Ok(protection) => Ok(Some(protection.ended).filter(|why| !why.is_empty())),
            Err(status) if status.code() == tonic::Code::Unimplemented => Ok(None),
            Err(status) => Err(status),
        }
    }

    /// Writes down why `id`, which leaves this worker, had ended before.
    pub(super) async fn say_ended(&self, id: &MachineId) {
        if let Ok(Some(why)) = self.ended().await {
            tracing::error!(%id, "its vmm had ended the machine, which must not run here: {why}");
        }
    }

    /// An error for a machine that is to run here and that its vmm ended for
    /// good: what it had in its memory is lost, so it is not started from its
    /// disks before a person stopped it. One that is over for good and runs
    /// still, since the worker before did not come to end it, is ended.
    async fn ended_for_good(&mut self, id: &MachineId, wanted: &Machine) -> anyhow::Result<()> {
        let phase = match &self.running {
            Some(running) if wanted.wanted != Phase::Stopped => running.phase,
            _ => return Ok(()),
        };
        if phase != Phase::Stopped {
            let over = self.shared.over_for_good(id);
            let Some(why) = over.filter(|_| wanted.arriving.is_none()) else {
                return Ok(());
            };
            tracing::error!(%id, "its vmm runs it still and is ended: {why}");
            self.give_up_machine(id, Leaving::Stays).await?;
            bail!("{}", self.shared.stands_still(id).unwrap_or(why));
        }
        match self.ended().await {
            Ok(None) => Ok(()),
            Ok(Some(why)) => {
                let known = self.known(id).await?;
                bail!(
                    "{}",
                    self.shared.stands_for_good(id, ended_it(&why), &known)
                )
            }
            Err(status) => bail!(
                "the machine ended, and its vmm does not say why: it is looked at again later ({})",
                status.message()
            ),
        }
    }

    /// How the machine `id` is looked at before it runs here, if it is one
    /// kept strictly that does not come here with its memory.
    fn strictly(&self, id: &MachineId, wanted: &Machine) -> anyhow::Result<Option<Keeps>> {
        let (keeps, records) = (&self.shared.keeps, &self.shared.raised);
        let none_here = keeps.is_none() && records.is_none();
        if none_here || wanted.arriving.is_some() || !self.parts.cluster.kept_strictly(id) {
            return Ok(None);
        }
        match (keeps, records) {
            (Some(keeps), Some(_)) => Ok(Some(keeps.clone())),
            (None, _) => Err(not_started("this server keeps no machine")),
            (_, None) => Err(not_started(&format!(
                "this server's worker is not told which machines did not come back: {} is not set",
                super::raised::FOLDER
            ))),
        }
    }

    /// Lets the machine `id`, which stands still in its vmm, run. One kept
    /// strictly runs only once it is protected; until then it is not ended,
    /// since it may be one that ran, with what it has in its memory. All of it
    /// takes no longer than a start may, nor goes on once the machine is
    /// wanted stopped, also when its vmm does not answer.
    pub(super) async fn resume_protected(
        &mut self,
        id: &MachineId,
        wanted: &Machine,
    ) -> anyhow::Result<()> {
        let keeps = self.strictly(id, wanted)?;
        let until = keeps.as_ref().map(|keeps| Instant::now() + keeps.within);
        if let (Some(running), Some(keeps), Some(until)) = (&self.running, &keeps, until) {
            let looked = async {
                let looked = protected(keeps, &running.socket, false, until).await;
                looked.map_err(|why| not_started(&why))
            };
            unless_stopped(&self.stopping, looked).await?;
        }
        let known = self.known(id).await?;
        let resumed = self.order(id, Steer::Resume { until, known }).await;
        if let Err(error) = &resumed
            && until.is_some()
            && self.is_at_its_start(id)
            && !self.stopping.is_cancelled()
            && !self.is_held_by_its_vmm().await
        {
            let known = self.known(id).await?;
            let why = format!("{error:#}");
            let why = self.shared.ended_at_its_start(id, &why, &known);
            self.give_up_machine(id, Leaving::Stays).await?;
            return Err(why);
        }
        resumed?;
        self.protected_since_it_runs(id, wanted, until).await
    }

    /// Whether the vmm says that it holds its machine still, so that it does
    /// not run and did not since it was held.
    async fn is_held_by_its_vmm(&mut self) -> bool {
        match &mut self.running {
            Some(running) => matches!(
                holding(&mut running.orders).await,
                Ok(Holding::Machine(_, Phase::Paused, ..))
            ),
            None => false,
        }
    }

    /// Whether `id` was not seen protected yet since its strict start.
    fn is_at_its_start(&self, id: &MachineId) -> bool {
        let held = lock(&self.held);
        held.0.get(id).is_some_and(|held| held.strict_start)
    }

    /// An error for a machine that is not to go on in its vmm: it is over for
    /// good, or its start is and it lacks something.
    pub(super) async fn may_go_on(
        &mut self,
        id: &MachineId,
        wanted: &Machine,
    ) -> anyhow::Result<()> {
        self.ended_for_good(id, wanted).await?;
        self.protected_since_it_runs(id, wanted, None).await
    }

    /// Goes on with the start of the machine `id`, which runs in its vmm, if
    /// it is one kept strictly that was let run and that no worker saw
    /// protected since: the worker that began it ended, or it was started held
    /// and is let run only now. It is ended when it is not protected, as its
    /// start would have ended it, by `until` or in the time a start has.
    async fn protected_since_it_runs(
        &mut self,
        id: &MachineId,
        wanted: &Machine,
        until: Option<Instant>,
    ) -> anyhow::Result<()> {
        let runs = |running: &&super::Running| running.phase == Phase::Running;
        let Some(running) = self.running.as_ref().filter(runs) else {
            return Ok(());
        };
        if wanted.wanted != Phase::Running || !self.is_at_its_start(id) {
            return Ok(());
        }
        if let Some(keeps) = &self.shared.keeps {
            let until = until.unwrap_or_else(|| Instant::now() + keeps.within);
            let looked = async { Ok(protected(keeps, &running.socket, true, until).await) };
            if let Err(why) = unless_stopped(&self.stopping, looked).await? {
                let known = self.known(id).await?;
                let why = self.shared.ended_at_its_start(id, &why, &known);
                self.give_up_machine(id, Leaving::Stays).await?;
                return Err(why);
            }
        }
        self.shared.strict_start_ends(id, &self.known(id).await?);
        Ok(())
    }

    /// Has the vmm at `socket` refuse the start of `id` when it cannot keep
    /// it, if the machine is one kept strictly that starts here. Answers how
    /// its start is looked at.
    pub(super) async fn keep_strictly(
        &self,
        id: &MachineId,
        wanted: &Machine,
        socket: &Path,
    ) -> anyhow::Result<Option<Keeps>> {
        let Some(keeps) = self.strictly(id, wanted)? else {
            return Ok(None);
        };
        let unknown = self.shared.would_not_be_known(id);
        self.shared.start_is_unwritten(id, unknown.as_ref());
        if let Some(why) = unknown {
            return Err(not_started(&why));
        }
        let lacks = keeps.host_lacks();
        if !lacks.is_empty() {
            let why = not_started(&lacks.join("; "));
            bail!("{why}. It is started once this server is ready");
        }
        let request = kept::KeepRequest {
            directory: keeps.folder.join(&id.0).display().to_string(),
            back: None,
            or_unprotected: false,
        };
        let mut keeping = KeepingClient::new(virtax_program::unix_channel(socket));
        match tokio::time::timeout(ASKING, keeping.keep(request)).await {
            Ok(Ok(_)) => Ok(Some(keeps)),
            Ok(Err(status)) => Err(not_started(status.message())),
            Err(_) => Err(not_started("its vmm does not answer")),
        }
    }

    /// Lets the machine `id`, started held in the vmm that was `taken`, run as it
    /// is wanted once it is protected. One that carries on from what it was,
    /// `carried_on`, is not looked at once it runs: ended then, it would lose
    /// that. One that is ended after it began to run is not tried again by
    /// itself.
    pub(super) async fn run_protected(
        &self,
        keeps: &Keeps,
        id: &MachineId,
        wanted: &Machine,
        carried_on: bool,
        taken: &guard::Vmm<P>,
        orders: &mut Orders,
    ) -> anyhow::Result<Option<vmm::Busy>> {
        let (socket, known) = (taken.socket(), Known::at_its_start(id, taken));
        let until = Instant::now() + keeps.within;
        let looked = protected(keeps, socket, false, until).await;
        looked.map_err(|why| not_started(&why))?;
        if wanted.wanted == Phase::Paused {
            return Ok(None);
        }
        let resumed = orders.resume(vmm::ResumeRequest {});
        let resumed = tokio::time::timeout_at(until.into(), resumed).await;
        let ran = match resumed {
            Ok(Ok(resumed)) => {
                let busy = resumed.into_inner();
                match (phase(busy.phase)?, carried_on) {
                    (Phase::Paused, _) => bail!("the vmm does not run the machine"),
                    (Phase::Running, false) => {
                        protected(keeps, socket, true, until).await.map(|()| busy)
                    }
                    (Phase::Running, true) => Ok(busy),
                    (ended, _) => Err(format!("it was {ended:?} as soon as it ran")),
                }
            }
            // The vmm may have let it run and its answer was lost: only the vmm
            // can say that it did not.
            Ok(Err(status)) => match holding(orders).await {
                Ok(Holding::Machine(_, Phase::Paused, ..)) => {
                    return Err(refused("run the machine")(status));
                }
                _ => Err(format!(
                    "its vmm did not say whether it let it run: {}",
                    status.message()
                )),
            },
            Err(_) => Err(SAYS_NOT_THAT_IT_RUNS.into()),
        };
        let busy = ran.map_err(|why| self.shared.ended_at_its_start(id, &why, &known))?;
        self.shared.strict_start_ends(id, &known);
        Ok(Some(busy))
    }
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// Whether `id` waits for its host rather than fails: a host that started
    /// is ready for a crash only a while after its worker runs, and a disk
    /// that is full now may have room later.
    pub(super) fn waits_for_its_host(&self, id: &MachineId) -> bool {
        let keeps = self.keeps.as_ref();
        let lacks = keeps.is_some_and(|keeps| !keeps.host_lacks().is_empty());
        (lacks || lock(&self.start_unwritten).contains(id)) && self.parts.cluster.kept_strictly(id)
    }

    /// Notes whether the strict start of `id` is refused for what was not
    /// written, which is `why`.
    fn start_is_unwritten(&self, id: &MachineId, why: Option<&String>) {
        let mut unwritten = lock(&self.start_unwritten);
        match why {
            Some(_) => unwritten.insert(id.clone()),
            None => unwritten.remove(id),
        };
    }

    /// Writes down that `id` is at a start that ends only once it is seen
    /// protected while it runs: a worker after this one goes on with that. An
    /// error when it is not on disk: that worker would not know.
    pub(super) fn strict_start_begins(&self, id: &MachineId, known: &Known) -> anyhow::Result<()> {
        self.is_at_start(id, true);
        self.keep_held(durable::Keeping::Synced);
        let begins = |bytes: &[u8]| again::held_as(bytes, id, |held| held.strict_start);
        let unwritten = again::says(&self.parts.paths.held, begins);
        self.start_is_unwritten(id, unwritten.as_ref());
        match unwritten {
            None => Ok(()),
            Some(why) => {
                // It may be there all the same, and only not be known to be.
                self.strict_start_ends(id, known);
                Err(not_started(&format!(
                    "should this worker end now, the next would not know of this start: {why}"
                )))
            }
        }
    }

    /// The start of `id`, if it was a strict one, is over: from now on it runs
    /// as any other, or it never ran.
    pub(super) fn strict_start_ends(&self, id: &MachineId, known: &Known) {
        debug_assert!(known.is_of(id), "it is known of {id}");
        if self.is_at_start(id, false) {
            self.write_starts();
        }
    }

    /// Notes whether `id` is at such a start, and answers whether that changed.
    fn is_at_start(&self, id: &MachineId, starts: bool) -> bool {
        let mut held = lock(&self.held);
        let held = held.0.get_mut(id);
        held.is_some_and(|held| std::mem::replace(&mut held.strict_start, starts) != starts)
    }

    /// Writes down which starts are over. As long as the file says of a
    /// machine that it is at its start and it is not, the next worker may end
    /// a machine that runs well: each pass writes it again until it is right.
    pub(super) fn write_starts(&self) {
        self.keep_held(durable::Keeping::Synced);
        let none_too_many = |bytes: &[u8]| {
            let Ok(said) = serde_json::from_slice::<Held>(bytes) else {
                return false;
            };
            let held = lock(&self.held);
            let at_start = |id| held.0.get(id).is_some_and(|held| held.strict_start);
            let mut said = said.0.iter().filter(|(_, said)| said.strict_start);
            said.all(|(id, _)| at_start(id))
        };
        let why = again::says(&self.parts.paths.held, none_too_many);
        if let Some(why) = &why {
            tracing::error!(
                "a strict start that is over is still written down as one, and is written again: {why}"
            );
        }
        self.start_unsaid.store(why.is_some(), Ordering::Relaxed);
    }

    /// The error of a strict start that is ended for `why` after the machine
    /// began to run: what it did meanwhile is not to be done again by itself.
    fn ended_at_its_start(&self, id: &MachineId, why: &str, known: &Known) -> anyhow::Error {
        let why = format!("{}. It had begun to run and was ended", not_started(why));
        anyhow::anyhow!("{}", self.stands_for_good(id, why, known))
    }
}

impl<C: Cluster, P: Processes> Shared<C, P> {
    /// Shows why each machine here could not go on should this host's Linux
    /// end now, for as long as it is so. Every vmm is asked anew after each
    /// pass and every [`Keeps::every`], beside the machines' own work: also
    /// while that lasts, or waits for its next try, and while this worker
    /// cannot follow the cluster. One round ends before the next begins, so no
    /// answer takes the place of a later one.
    pub(super) async fn show_protection(self: Arc<Self>, stop: CancellationToken) {
        let Some(every) = self.keeps.as_ref().map(|keeps| keeps.every) else {
            return;
        };
        loop {
            let (began, as_of) = (Instant::now(), self.parts.cluster.position());
            let known = self.parts.sockets.read();
            let known = known.expect("the sockets are not poisoned").clone();
            let state = self.parts.cluster.state();
            let mut asked = tokio::task::JoinSet::new();
            for (id, socket) in known {
                let here = self.is_here(&state, &id);
                if !here {
                    waiting::over(&id, waiting::Source::Unprotected);
                }
                let (shared, state) = (Arc::clone(&self), Arc::clone(&state));
                asked.spawn(async move {
                    // Before the rest: what is plugged in after its vmm said how
                    // it keeps the machine is not in that word.
                    let missing = match state.machines.get(&id) {
                        Some(wanted) => missing(wanted, &socket).await,
                        None => None,
                    };
                    let told = match here {
                        true => shared.show_protection_of(&id, &socket).await,
                        // The cluster has not heard yet that it runs, or gave it
                        // to another worker. The machine shows nothing of that,
                        // but whoever asks for this server has to know that it
                        // is held here.
                        false => Some(told(&id, &answered_for(&id, &socket).await)),
                    };
                    told.map(|told| (socket, unless(missing, told)))
                });
            }
            let round = async {
                let mut machines = Vec::new();
                while let Some(told) = asked.join_next().await {
                    machines.extend(told.ok().flatten());
                }
                if let Some(keeps) = &self.keeps {
                    *lock(&keeps.round) = Some(Round {
                        began,
                        as_of,
                        machines,
                    });
                }
                tokio::select! {
                    () = self.passed.notified() => {}
                    () = tokio::time::sleep(every) => {}
                }
            };
            // An answer still to come is not shown: the next worker asks anew.
            tokio::select! {
                () = round => {}
                () = stop.cancelled() => return,
            }
        }
    }

    /// Whether `id` runs or stands still on this worker, as `state` has it.
    fn is_here(&self, state: &State, id: &MachineId) -> bool {
        state.machines.get(id).is_some_and(|machine| {
            machine.on.as_ref() == Some(&self.node())
                && matches!(machine.phase, Phase::Running | Phase::Paused)
        })
    }

    /// Asks the vmm at `socket` how it keeps `id`, and shows its answer and
    /// gives it back unless the machine is no longer there.
    pub(super) async fn show_protection_of(
        &self,
        id: &MachineId,
        socket: &Path,
    ) -> Option<MachineProtection> {
        let keeps = self.keeps.as_ref()?;
        let host = keeps.host_lacks();
        let answer = answered_for(id, socket).await;
        let told = told(id, &answer);
        let why = match answer.map(|protection| protection.lacks) {
            Ok(lacks) if lacks.is_empty() && host.is_empty() => None,
            Ok(lacks) => Some(keeps.unprotected(&lacks, &host)),
            Err(why) if host.is_empty() => Some(format!("not protected as far as is known: {why}")),
            Err(why) => Some(keeps.unprotected(&[why], &host)),
        };
        let known = self.parts.sockets.read();
        let known = known.expect("the sockets are not poisoned");
        if known.get(id).map(PathBuf::as_path) != Some(socket) {
            return None;
        }
        let Some(why) = why else {
            waiting::over(id, waiting::Source::Unprotected);
            return Some(told);
        };
        if waiting::reason(id, waiting::Source::Unprotected).as_deref() != Some(why.as_str()) {
            tracing::warn!(%id, "{why}");
        }
        waiting::says(id, waiting::Source::Unprotected, why);
        Some(told)
    }
}

/// The error of a start refused by a vmm that cannot keep the machine; none
/// when it was refused for anything else. One that is not kept `strictly` is
/// refused only when another vmm that lives keeps it: it runs there.
pub(super) fn not_kept(status: &tonic::Status, strictly: bool) -> Option<anyhow::Error> {
    let why = virtax_program::failure_detail::<kept::NotKept>(status, NOT_KEPT)?.why;
    Some(match strictly {
        true => not_started(&why),
        false => {
            anyhow::anyhow!("it is not started a second time, since it may run already: {why}")
        }
    })
}

impl<C: Cluster, P: Processes> Worker<C, P> {
    /// Tells again what a running machine shows for as long as it runs: the
    /// cluster forgets what a machine waits for as its phase changes. Keeps
    /// why each machine is not protected, for when this host's Linux ends.
    pub(super) fn tell_again(&mut self, state: &State) {
        const STANDING: [waiting::Source; 2] =
            [waiting::Source::Again, waiting::Source::Unprotected];
        let mut unprotected = BTreeMap::new();
        let mut told = std::mem::take(&mut self.told);
        told.retain(|id, _| self.slots.contains_key(id));
        for (id, slot) in &self.slots {
            let stands = STANDING
                .iter()
                .any(|source| waiting::reason(id, *source).is_some());
            if slot.running.is_none() && slot.busy.is_none() || !stands {
                told.remove(id);
                continue;
            }
            if let Some(why) = waiting::reason(id, waiting::Source::Unprotected) {
                unprotected.insert(id.clone(), why);
            }
            if let Some(phase) = state.machines.get(id).map(|machine| machine.phase)
                && told.insert(id.clone(), phase) != Some(phase)
            {
                waiting::found(id);
            }
        }
        self.told = told;
        self.keep_unprotected(unprotected);
    }
}
