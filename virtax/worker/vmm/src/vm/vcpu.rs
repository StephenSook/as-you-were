use std::cell::Cell;
use std::fs::File;
use std::os::fd::RawFd;
use std::os::unix::thread::JoinHandleExt;
use std::path::Path;
use std::ptr::null_mut;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, Condvar, Mutex, Once};
use std::thread::JoinHandle;
use std::time::Duration;

use anyhow::Context;
use kvm_bindings::kvm_run;
use kvm_ioctls::{VcpuExit, VcpuFd};
use tokio::sync::mpsc::UnboundedSender;

use super::Ending;
use super::bus::{Bus, lock};
use crate::keep::Keep;
use crate::keep::access::{self, Again};
use crate::keep::crash::{self, Not};
use crate::proto::kept::{self, Exit};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Wanted {
    Run,
    Pause,
    Stop,
}

struct GateState {
    wanted: Wanted,
    parked: usize,
    present: Vec<bool>,
    /// Whether the processors are held back for a while by a throttle, as a
    /// pause holds them, without the machine being wanted paused.
    throttled: bool,
    /// The processor that is held back for a moment by itself.
    aside: Option<usize>,
}

impl GateState {
    /// Whether processor `id` stays out of a machine that is wanted to run.
    fn out(&self, id: usize) -> bool {
        self.throttled || self.aside == Some(id) || !self.present.get(id).copied().unwrap_or(false)
    }
}

pub struct Gate {
    state: Mutex<GateState>,
    changed: Condvar,
}

impl Gate {
    pub fn new(wanted: Wanted, present: Vec<bool>) -> Self {
        Self {
            state: Mutex::new(GateState {
                wanted,
                parked: 0,
                present,
                throttled: false,
                aside: None,
            }),
            changed: Condvar::new(),
        }
    }

    pub fn set_present(&self, id: usize, present: bool) {
        if let Some(slot) = lock(&self.state).present.get_mut(id) {
            *slot = present;
        }
        self.changed.notify_all();
    }

    pub fn present(&self) -> Vec<bool> {
        lock(&self.state).present.clone()
    }

    pub fn set(&self, wanted: Wanted) {
        lock(&self.state).wanted = wanted;
        self.changed.notify_all();
    }

    fn set_throttled(&self, throttled: bool) {
        lock(&self.state).throttled = throttled;
        self.changed.notify_all();
    }

    fn set_aside(&self, id: Option<usize>) {
        lock(&self.state).aside = id;
        self.changed.notify_all();
    }

    pub(super) fn wanted(&self) -> Wanted {
        lock(&self.state).wanted
    }

    fn wanted_by(&self, id: usize) -> Wanted {
        let state = lock(&self.state);
        match state.wanted {
            Wanted::Run if state.out(id) => Wanted::Pause,
            wanted => wanted,
        }
    }

    fn park(&self, id: usize) -> Wanted {
        let mut state = lock(&self.state);
        state.parked += 1;
        self.changed.notify_all();
        while state.wanted == Wanted::Pause || (state.wanted == Wanted::Run && state.out(id)) {
            state = self
                .changed
                .wait(state)
                .unwrap_or_else(std::sync::PoisonError::into_inner);
        }
        state.parked -= 1;
        self.changed.notify_all();
        state.wanted
    }

    fn all_parked(&self, count: usize, patience: Duration) -> bool {
        let state = lock(&self.state);
        let (state, _) = self
            .changed
            .wait_timeout_while(state, patience, |state| {
                state.wanted == Wanted::Pause && state.parked < count
            })
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        state.parked >= count
    }
}

thread_local! {
    static RUN: Cell<*mut kvm_run> = const { Cell::new(null_mut()) };
}

extern "C" fn kicked(_: libc::c_int) {
    RUN.with(|run| {
        let run = run.get();
        if !run.is_null() {
            // SAFETY: the pointer is this thread's own mapping of its vcpu's kvm_run, set while the vcpu runs on it.
            unsafe { (*run).immediate_exit = 1 };
        }
    });
}

fn kick_signal() -> libc::c_int {
    libc::SIGRTMIN() + 4
}

fn install() {
    static ONCE: Once = Once::new();
    ONCE.call_once(|| {
        // SAFETY: a zeroed sigaction is valid, and the handler only writes through a thread-local pointer.
        unsafe {
            let mut action: libc::sigaction = std::mem::zeroed();
            action.sa_sigaction = kicked as *const () as usize;
            libc::sigemptyset(&raw mut action.sa_mask);
            libc::sigaction(kick_signal(), &raw const action, null_mut());
        }
    });
}

pub struct Buses {
    pub ports: Bus,
    pub memory: Bus,
    pub psci: super::arch::Psci,
    /// What the machine is shown read-only (its assets), by guest address:
    /// cache maintenance there is stepped over on arm64 (arch's abort.rs).
    pub readonly: Vec<std::ops::Range<u64>>,
    /// Where the machine is kept, if it is.
    pub keep: Option<Arc<Keep>>,
}

/// Where an access of a processor goes.
#[derive(Clone, Copy)]
struct Way {
    port: bool,
    write: bool,
    place: u64,
}

impl Way {
    fn new(port: bool, write: bool, place: u64) -> Self {
        Self { port, write, place }
    }
}

impl Buses {
    fn carry(&self, way: Way, data: &mut [u8]) {
        let bus = if way.port { &self.ports } else { &self.memory };
        if way.write {
            bus.write(way.place, data);
        } else {
            bus.read(way.place, data);
        }
    }

    /// Carries out the read processor `id` left KVM with.
    fn read(&self, id: usize, way: Way, data: &mut [u8]) {
        match &self.keep {
            Some(keep) => self.numbered(keep, id, way, data),
            None => self.carry(way, data),
        }
    }

    /// Carries out the write processor `id` left KVM with. The bytes are
    /// KVM's own, and are handed on as they are when nothing is kept.
    fn write(&self, id: usize, way: Way, data: &[u8]) {
        match &self.keep {
            Some(keep) => self.numbered(keep, id, way, &mut data.to_vec()),
            None if way.port => self.ports.write(way.place, data),
            None => self.memory.write(way.place, data),
        }
    }

    /// Carries out an access of a machine that is kept: it has a number, and
    /// a string of ports is carried out one after the other.
    fn numbered(&self, keep: &Keep, id: usize, way: Way, data: &mut [u8]) {
        let run = RUN.with(Cell::get);
        // SAFETY: `run` is this thread's own mapping of its vcpu's kvm_run, set while the vcpu runs on it. KVM filled `io` for a port, and the registers since they were asked for (`watched`).
        let (size, count, instruction) = unsafe {
            let instruction = super::arch::instruction(&*run);
            match way.port {
                true => {
                    let io = (*run).__bindgen_anon_1.io;
                    (u32::from(io.size), io.count, instruction)
                }
                false => (data.len() as u32, 1, instruction),
            }
        };
        if way.port
            && way.write
            && let Some(ending) = super::arch::asks_to_end(way.place, data)
        {
            keep.ending(&ending);
        }
        let access = kept::Access {
            processor: id as u32,
            number: 0,
            instruction,
            port: way.port,
            write: way.write,
            place: way.place,
            size,
            count,
            value: Vec::new(),
        };
        let mark = || {
            // SAFETY: as above; KVM writes the exit reason only while the vcpu runs.
            let reason = unsafe { AtomicU32::from_ptr(&raw mut (*run).exit_reason) };
            reason.fetch_or(access::BEGUN, Ordering::Release);
        };
        access::numbered(keep.numbers(), access, mark, data, |part| {
            self.carry(way, part);
        });
    }
}

/// Carries out what the processors of a machine that comes back were in when
/// its vmm ended, each access once, before any of them runs.
pub fn come_back(vcpus: &mut [VcpuFd], buses: &Buses, keep: &Keep) -> anyhow::Result<()> {
    install();
    let all = keep.again()?;
    // Refused before anything is touched.
    for (exit, again) in &all {
        if let Again::Refuse(why) = again {
            anyhow::bail!("processor {} cannot go on: {why}", exit.processor);
        }
    }
    for (exit, again) in all {
        let way = Way {
            port: exit.port,
            write: exit.write,
            place: exit.place,
        };
        match again {
            Again::Done | Again::Ask | Again::Refuse(_) => continue,
            Again::Make(had) => {
                let mut data = exit.data.clone();
                access::numbered_again(keep.numbers(), &exit, true, &mut data, had, |part| {
                    buses.carry(way, part);
                });
            }
            Again::Recorded(value) => {
                let vcpu = vcpus
                    .get_mut(exit.processor as usize)
                    .with_context(|| format!("no processor {}", exit.processor))?;
                RUN.with(|run| run.set(vcpu.get_kvm_run()));
                let given = give(vcpu, buses, keep, &exit, way, &value);
                RUN.with(|run| run.set(null_mut()));
                given.with_context(|| {
                    format!(
                        "processor {} cannot be given the answer it is owed",
                        exit.processor
                    )
                })?;
            }
        }
        access::finish_again(keep.numbers(), exit.processor);
        tracing::info!(
            processor = exit.processor,
            place = format!("{:#x}", exit.place),
            write = exit.write,
            "an access its vmm left half done is carried out"
        );
    }
    Ok(())
}

/// Lets the processor make its access again, no more than its one
/// instruction and with no interrupt before it, and answers it with `value`.
fn give(
    vcpu: &mut VcpuFd,
    buses: &Buses,
    keep: &Keep,
    exit: &Exit,
    way: Way,
    value: &[u8],
) -> anyhow::Result<()> {
    super::arch::watched(vcpu);
    super::arch::step(vcpu, true)?;
    let length = (exit.size * exit.count) as usize;
    let had = value.len() / exit.size.max(1) as usize;
    let given = Cell::new(false);
    let answer = |port: bool, place: u64, data: &mut [u8]| {
        anyhow::ensure!(
            !given.replace(true) && port == way.port && place == way.place && data.len() == length,
            "it makes another access than the one it was in"
        );
        data[..value.len()].copy_from_slice(value);
        access::numbered_again(keep.numbers(), exit, false, data, had, |part| {
            buses.carry(way, part);
        });
        Ok(())
    };
    let stepped = loop {
        match vcpu.run() {
            Ok(VcpuExit::IoIn(port, data)) if !way.write => {
                answer(true, u64::from(port), data)?;
            }
            Ok(VcpuExit::MmioRead(address, data)) if !way.write => answer(false, address, data)?,
            Ok(VcpuExit::IoOut(port, data)) if way.write => {
                answer(true, u64::from(port), &mut data.to_vec())?;
            }
            // What the same instruction does with the answer it was given.
            Ok(VcpuExit::MmioWrite(address, data)) if given.get() => {
                let way = Way::new(false, true, address);
                buses.write(exit.processor as usize, way, data);
            }
            Ok(VcpuExit::Debug(_)) => break Ok(()),
            Ok(other) => break Err(anyhow::anyhow!("it left with {other:?}")),
            Err(error) if matches!(error.errno(), libc::EINTR | libc::EAGAIN) => {}
            Err(error) => break Err(error.into()),
        }
    };
    super::arch::step(vcpu, false)?;
    stepped?;
    anyhow::ensure!(given.get(), "it did not make the access it was in");
    Ok(())
}

/// Interrupts processor thread `thread` out of KVM_RUN.
pub fn kick_thread(thread: libc::pthread_t) {
    // SAFETY: the caller names a processor's thread, which lives as long as
    // the machine's processors; the signal's handler is installed.
    unsafe { libc::pthread_kill(thread, kick_signal()) };
}

pub struct Processor {
    thread: JoinHandle<()>,
}

pub type Vcpu = Arc<Mutex<VcpuFd>>;

pub struct Processors {
    gate: Arc<Gate>,
    running: Vec<Processor>,
    vcpus: Vec<Vcpu>,
    share: Arc<std::sync::atomic::AtomicU64>,
    throttler: Mutex<Option<JoinHandle<()>>>,
    asker: Mutex<Option<JoinHandle<()>>>,
}

/// How long one turn of a throttle is: the processors run its share of it
/// and are held back the rest.
const TURN: Duration = Duration::from_millis(10);

/// How long after a refusal the host module is asked again.
const ASK_AGAIN: Duration = Duration::from_secs(2);

impl Processors {
    pub fn start(
        gate: Arc<Gate>,
        vcpus: Vec<VcpuFd>,
        buses: Arc<Buses>,
        endings: UnboundedSender<Ending>,
    ) -> std::io::Result<Self> {
        install();
        buses.psci.seed(&vcpus);
        let vcpus: Vec<Vcpu> = vcpus
            .into_iter()
            .map(|vcpu| Arc::new(Mutex::new(vcpu)))
            .collect();
        let mut running = Vec::with_capacity(vcpus.len());
        for (id, vcpu) in vcpus.iter().cloned().enumerate() {
            let gate = gate.clone();
            let buses = buses.clone();
            let endings = endings.clone();
            let thread = std::thread::Builder::new()
                .name(format!("virtax-cpu-{id}"))
                .spawn(move || run(id, vcpu, &gate, &buses, &endings))?;
            running.push(Processor { thread });
        }
        Ok(Self {
            gate,
            running,
            vcpus,
            share: Arc::new(std::sync::atomic::AtomicU64::new(1.0f64.to_bits())),
            throttler: Mutex::new(None),
            asker: Mutex::new(None),
        })
    }

    /// Asks the host module again and again, while the machine runs, to
    /// write its processors down in a crash (`Keep::write_down`), until it
    /// takes them all: it can come, or be made ready, after the machine.
    /// `files` are KVM's of the processors.
    pub fn ask_to_write_down(&self, keep: Arc<Keep>, files: Vec<RawFd>) -> std::io::Result<()> {
        let (gate, vcpus) = (self.gate.clone(), self.vcpus.clone());
        let threads: Vec<libc::pthread_t> = self
            .running
            .iter()
            .map(|processor| processor.thread.as_pthread_t())
            .collect();
        let one = move |device: &File, name: u64, id: usize| {
            let mut given = crash::keep(device, name, files[id]);
            if given == Err(Not::Runs) {
                // It is held back alone, and only for the one call.
                gate.set_aside(Some(id));
                kick_thread(threads[id]);
                let vcpu = lock(&vcpus[id]);
                given = crash::keep(device, name, files[id]);
                drop(vcpu);
                gate.set_aside(None);
            }
            given.map_err(|not| not.to_string())
        };
        let (gate, count) = (self.gate.clone(), self.vcpus.len());
        let asker = std::thread::Builder::new()
            .name("virtax-crash".into())
            .spawn(move || {
                while gate.wanted() != Wanted::Stop {
                    std::thread::park_timeout(ASK_AGAIN);
                    if gate.wanted() == Wanted::Stop
                        || keep.write_down(Path::new(crash::CRASH), count, &one)
                    {
                        return;
                    }
                }
            })?;
        *lock(&self.asker) = Some(asker);
        Ok(())
    }

    /// Lets the processors run only `share` of the time, from just above 0
    /// to 1; 1 lets them run freely again. A paused machine stays paused.
    pub fn throttle(&self, share: f64) {
        let share = share.clamp(0.01, 1.0);
        self.share
            .store(share.to_bits(), std::sync::atomic::Ordering::Relaxed);
        let mut throttler = lock(&self.throttler);
        if share >= 1.0 {
            if let Some(running) = throttler.take() {
                let _ = running.join();
            }
            self.gate.set_throttled(false);
            return;
        }
        if throttler
            .as_ref()
            .is_some_and(|running| !running.is_finished())
        {
            return;
        }
        let (gate, shared) = (self.gate.clone(), self.share.clone());
        let threads: Vec<libc::pthread_t> = self
            .running
            .iter()
            .map(|processor| processor.thread.as_pthread_t())
            .collect();
        let spawned = std::thread::Builder::new()
            .name("virtax-throttle".into())
            .spawn(move || {
                loop {
                    let share = f64::from_bits(shared.load(std::sync::atomic::Ordering::Relaxed));
                    if share >= 1.0 || gate.wanted() == Wanted::Stop {
                        gate.set_throttled(false);
                        return;
                    }
                    gate.set_throttled(false);
                    std::thread::sleep(TURN.mul_f64(share));
                    gate.set_throttled(true);
                    for thread in &threads {
                        // SAFETY: the processors' threads are joined only after this thread is stopped and joined (Processors::drop), so each pthread_t is valid; the signal's handler is installed.
                        unsafe { libc::pthread_kill(*thread, kick_signal()) };
                    }
                    std::thread::sleep(TURN.mul_f64(1.0 - share));
                }
            });
        match spawned {
            Ok(running) => *throttler = Some(running),
            Err(error) => tracing::warn!(%error, "cannot throttle the machine's processors"),
        }
    }

    pub fn vcpus(&self) -> &[Vcpu] {
        &self.vcpus
    }

    pub fn present(&self) -> Vec<bool> {
        self.gate.present()
    }

    pub fn kick(&self) {
        for processor in &self.running {
            // SAFETY: the thread has not been joined, so its pthread_t is valid; the signal's handler is installed.
            unsafe { libc::pthread_kill(processor.thread.as_pthread_t(), kick_signal()) };
        }
    }

    pub fn pause(&self) {
        self.gate.set(Wanted::Pause);
        self.kick();
        while !self
            .gate
            .all_parked(self.running.len(), Duration::from_millis(20))
        {
            if self.gate.wanted() != Wanted::Pause {
                return;
            }
            self.kick();
        }
    }

    pub fn resume(&self) {
        self.gate.set(Wanted::Run);
    }
}

impl Drop for Processors {
    fn drop(&mut self) {
        self.throttle(1.0);
        self.gate.set(Wanted::Stop);
        let asker = lock(&self.asker).take();
        if let Some(asker) = asker {
            asker.thread().unpark();
            let _ = asker.join();
        }
        for processor in std::mem::take(&mut self.running) {
            while !processor.thread.is_finished() {
                // SAFETY: the thread has not been joined, so its pthread_t is valid; the signal's handler is installed.
                unsafe { libc::pthread_kill(processor.thread.as_pthread_t(), kick_signal()) };
                std::thread::sleep(Duration::from_millis(5));
            }
            let _ = processor.thread.join();
        }
    }
}

fn settle(vcpu: &mut VcpuFd) {
    vcpu.set_kvm_immediate_exit(1);
    match vcpu.run() {
        Err(error) if error.errno() == libc::EINTR => {}
        Ok(exit) => tracing::debug!(?exit, "a processor left while settling"),
        Err(error) => tracing::warn!(%error, "a processor cannot settle"),
    }
    vcpu.set_kvm_immediate_exit(0);
}

fn run(id: usize, cell: Vcpu, gate: &Gate, buses: &Buses, endings: &UnboundedSender<Ending>) {
    {
        let mut vcpu = lock(&cell);
        RUN.with(|run| run.set(vcpu.get_kvm_run()));
        if buses.keep.is_some() {
            super::arch::watched(&mut vcpu);
        }
    }
    // SAFETY: pthread_self has no preconditions.
    buses.psci.here(id, unsafe { libc::pthread_self() });
    let ending = loop {
        match gate.wanted_by(id) {
            Wanted::Run => {}
            Wanted::Pause => {
                let mut vcpu = lock(&cell);
                // A start the machine was answered SUCCESS for is applied
                // before the pause, so that a state taken now has it.
                buses.psci.before_run(id, &vcpu);
                settle(&mut vcpu);
                drop(vcpu);
                match gate.park(id) {
                    Wanted::Stop => break None,
                    _ => continue,
                }
            }
            Wanted::Stop => break None,
        }
        let mut vcpu = lock(&cell);
        buses.psci.before_run(id, &vcpu);
        match vcpu.run() {
            Ok(VcpuExit::IoIn(port, data)) => {
                buses.read(id, Way::new(true, false, port.into()), data);
            }
            Ok(VcpuExit::IoOut(port, data)) => {
                buses.write(id, Way::new(true, true, port.into()), data);
            }
            Ok(VcpuExit::MmioRead(address, data)) => {
                buses.read(id, Way::new(false, false, address), data);
            }
            Ok(VcpuExit::MmioWrite(address, data)) => {
                buses.write(id, Way::new(false, true, address), data);
            }
            Ok(VcpuExit::Shutdown) => break Some(Ending::Reset),
            Ok(VcpuExit::SystemEvent(kind, _)) => match kind {
                kvm_bindings::KVM_SYSTEM_EVENT_SHUTDOWN => break Some(Ending::PowerOff),
                kvm_bindings::KVM_SYSTEM_EVENT_RESET => break Some(Ending::Reset),
                other => break Some(Ending::Crash(format!("system event {other}"))),
            },
            Ok(VcpuExit::Hlt) => std::thread::yield_now(),
            Ok(VcpuExit::FailEntry(reason, cpu)) => {
                break Some(Ending::Crash(format!(
                    "entry failed on cpu {cpu}: {reason:#x}"
                )));
            }
            Ok(VcpuExit::InternalError) => break Some(Ending::Crash("KVM internal error".into())),
            Ok(VcpuExit::Hypercall(call)) => {
                let function = call.nr;
                buses.psci.call(id, &vcpu, function, kick_thread);
            }
            #[cfg(target_arch = "aarch64")]
            Ok(VcpuExit::Unsupported(kvm_bindings::KVM_EXIT_ARM_NISV)) => {
                if let Err(words) = super::arch::without_syndrome(&mut vcpu, &buses.readonly) {
                    break Some(Ending::Crash(words));
                }
            }
            Ok(other) => tracing::debug!(exit = ?other, "unhandled exit"),
            Err(error) if matches!(error.errno(), libc::EINTR | libc::EAGAIN) => {
                vcpu.set_kvm_immediate_exit(0);
            }
            Err(error) => break Some(Ending::Crash(format!("cannot run a processor: {error}"))),
        }
    };
    RUN.with(|run| run.set(null_mut()));
    tracing::debug!(?ending, "a processor stops");
    if let Some(ending) = ending {
        if let Some(keep) = &buses.keep {
            keep.ending(&ending);
        }
        let _ = endings.send(ending);
    }
}

#[cfg(all(test, target_arch = "x86_64"))]
mod tests {
    use super::*;

    /// Says where the bytes it was given are.
    struct Given(std::sync::mpsc::Sender<(*const u8, u64)>);

    // SAFETY: the pointer is compared, and never followed.
    unsafe impl Send for Given {}

    impl crate::vm::bus::Device for Given {
        fn read(&mut self, _: u64, _: &mut [u8]) {}
        fn write(&mut self, offset: u64, data: &[u8]) {
            let _ = self.0.send((data.as_ptr(), offset));
        }
    }

    /// What a processor writes is handed to the device where KVM has it, as
    /// if nothing could be kept.
    #[test]
    fn a_write_of_a_machine_that_is_not_kept_is_not_copied() {
        let (saying, said) = std::sync::mpsc::channel();
        let device = crate::vm::bus::shared(Given(saying));
        let (mut ports, mut memory) = (Bus::default(), Bus::default());
        ports.insert(0x3f8, 8, device.clone());
        memory.insert(0xe000_0000, 8, device);
        let buses = Buses {
            ports,
            memory,
            psci: crate::vm::arch::Psci,
            readonly: Vec::new(),
            keep: None,
        };
        let data = [7; 4];
        for (port, place) in [(true, 0x3fa), (false, 0xe000_0003)] {
            buses.write(0, Way::new(port, true, place), &data);
            let offset = if port { 2 } else { 3 };
            assert_eq!(said.try_recv(), Ok((data.as_ptr(), offset)));
        }
    }
}
