use std::future::Future;
use std::os::fd::{AsFd, AsRawFd, OwnedFd};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::time::{Duration, Instant};

use std::collections::BTreeSet;
use std::sync::{Arc, Mutex};

use anyhow::{Context, bail};
use nix::errno::Errno;
use nix::poll::{PollFd, PollFlags, PollTimeout, poll};
use nix::sys::signal::Signal;
use nix::sys::socket::{self, AddressFamily, SockFlag, SockType, UnixAddr, sockopt};
use tonic::transport::Channel;
use virtax_program::telemetry::grpc::{GrpcClientService, measured_channel, orders_trace_mode};
use virtax_program::telemetry::{BatchKind, VmmBatch, VmmForwarder};
use virtax_vmm::vmm_client::VmmClient;

use crate::work::known::MayEnd;

const STARTING: Duration = Duration::from_secs(20);
/// How long a vmm is given to exit once it is told to, before it is killed.
pub const ENDING: Duration = Duration::from_secs(10);
const _: () = assert!(
    virtax_vmm::STOPS_WITHIN.as_secs() < ENDING.as_secs(),
    "a vmm must end by itself before the worker kills it"
);
/// How long a vmm that is killed has to be gone. The memory of a large machine
/// takes a while to be freed.
const KILLED: Duration = Duration::from_secs(10);
/// How long a vmm whose machine is stopped is given to exit: it has nothing
/// left to do, and exits at once.
pub const STOPPED: Duration = Duration::from_secs(1);
const DEVICE_NAME: usize = 15;

pub type Orders = VmmClient<GrpcClientService<Channel>>;

pub fn orders(socket: &Path) -> Orders {
    VmmClient::new(measured_channel(
        virtax_program::unix_channel(socket),
        virtax_vmm::proto::METHODS,
        orders_trace_mode,
    ))
}

pub fn spawn_telemetry_pump(
    mut orders: Orders,
    forwarder: VmmForwarder,
    socket: PathBuf,
    attached: Arc<Mutex<BTreeSet<PathBuf>>>,
) {
    {
        let mut guard = attached
            .lock()
            .expect("the attached vmm telemetry sockets are not poisoned");
        if !guard.insert(socket.clone()) {
            return;
        }
    }
    tokio::spawn(async move {
        let request = virtax_vmm::TelemetryRequest {
            traces: forwarder.traces(),
            logs: forwarder.logs(),
        };
        match orders.telemetry(request).await {
            Ok(response) => {
                let mut stream = response.into_inner();
                loop {
                    match stream.message().await {
                        Ok(Some(batch)) => {
                            let kind = match virtax_vmm::telemetry_batch::Kind::try_from(batch.kind)
                            {
                                Ok(virtax_vmm::telemetry_batch::Kind::Traces) => BatchKind::Traces,
                                Ok(virtax_vmm::telemetry_batch::Kind::Logs) => BatchKind::Logs,
                                Ok(virtax_vmm::telemetry_batch::Kind::Unspecified) | Err(_) => {
                                    continue;
                                }
                            };
                            forwarder.submit(VmmBatch {
                                kind,
                                bytes: batch.bytes,
                            });
                        }
                        Ok(None) => break,
                        Err(status) => {
                            tracing::debug!(
                                socket = %socket.display(),
                                %status,
                                "vmm telemetry stream ended"
                            );
                            break;
                        }
                    }
                }
            }
            Err(status) => {
                tracing::debug!(
                    socket = %socket.display(),
                    %status,
                    "vmm telemetry stream failed to open"
                );
            }
        }
        attached
            .lock()
            .expect("the attached vmm telemetry sockets are not poisoned")
            .remove(&socket);
    });
}

pub trait Processes: Send + Sync + 'static {
    fn spawn(&self, socket: &Path) -> anyhow::Result<()>;

    /// Ends `vmm`, which is killed when it has not exited `within` that time.
    /// An error leaves its socket as it is: it may be there still.
    fn end(
        &self,
        vmm: &MayEnd,
        within: Duration,
    ) -> impl Future<Output = anyhow::Result<()>> + Send;

    /// Whether the vmm at `socket` was started to keep its machine where a
    /// second Linux finds it: the worker before this one was set up for that.
    fn is_to_keep(&self, socket: &Path) -> bool {
        is_to_keep(socket)
    }

    fn make_tap(&self, tap: &str) -> anyhow::Result<()>;

    fn remove_tap(&self, tap: &str);

    /// Whether the tap `tap` is on this host: what tells a worker without
    /// packet programs of its own that a net is here.
    fn has_tap(&self, tap: &str) -> bool {
        Path::new("/sys/class/net").join(tap).exists()
    }

    /// Where the vmms keep the assets they made, gained or were given.
    fn assets(&self) -> PathBuf {
        PathBuf::from(virtax_vmm::assets::CACHE)
    }
}

pub struct Program {
    pub program: PathBuf,
    pub blocks: PathBuf,
    pub assets: Option<PathBuf>,
}

impl Processes for Program {
    fn assets(&self) -> PathBuf {
        self.assets
            .clone()
            .unwrap_or_else(|| PathBuf::from(virtax_vmm::assets::CACHE))
    }

    fn spawn(&self, socket: &Path) -> anyhow::Result<()> {
        let log = std::fs::File::create(socket.with_extension("log"))?;
        let mut command = tokio::process::Command::new(&self.program);
        command
            .arg("--orders")
            .arg(socket)
            .arg("--storage")
            .arg(&self.blocks)
            .args(
                self.assets
                    .iter()
                    .flat_map(|assets| [std::ffi::OsStr::new("--assets"), assets.as_os_str()]),
            )
            .env(
                "VIRTAX_LOG",
                std::env::var("VIRTAX_LOG").unwrap_or_else(|_| "info".into()),
            )
            .stdin(Stdio::null())
            .stdout(log.try_clone()?)
            .stderr(log);
        // SAFETY: setsid is async-signal-safe and touches nothing of the parent's memory.
        unsafe {
            command.as_std_mut().pre_exec(|| {
                nix::unistd::setsid()?;
                Ok(())
            });
        }
        let mut child = command
            .spawn()
            .with_context(|| format!("{} does not start", self.program.display()))?;
        tokio::spawn(async move {
            let ended = child.wait().await;
            tracing::info!(?ended, "a vmm ended");
        });
        Ok(())
    }

    async fn end(&self, vmm: &MayEnd, within: Duration) -> anyhow::Result<()> {
        end(vmm, within).await
    }

    fn make_tap(&self, tap: &str) -> anyhow::Result<()> {
        make_tap(tap)
    }

    fn remove_tap(&self, tap: &str) {
        remove_tap(tap);
    }
}

/// Whether something listens on a vmm's socket: false only when the socket is
/// not there or its connection is refused, as when the process it belonged
/// to is gone. A vmm that is slow, busy or answers with an error listens.
pub fn listened(socket: &Path) -> bool {
    !matches!(reach(socket), Err(Errno::ENOENT | Errno::ECONNREFUSED))
}

/// A connection to `socket`, never waited for: a program that takes none for
/// now, since enough wait for it already, answers EAGAIN.
fn reach(socket: &Path) -> nix::Result<OwnedFd> {
    let flags = SockFlag::SOCK_NONBLOCK | SockFlag::SOCK_CLOEXEC;
    let stream = socket::socket(AddressFamily::Unix, SockType::Stream, flags, None)?;
    socket::connect(stream.as_raw_fd(), &UnixAddr::new(socket)?)?;
    Ok(stream)
}

fn is_to_keep(socket: &Path) -> bool {
    let Ok(Some(process)) = Process::on(socket) else {
        return false;
    };
    let names_a_folder = |one: &[u8]| {
        let name = crate::work::protection::FOLDER.as_bytes();
        one.strip_prefix(name)
            .is_some_and(|rest| rest.starts_with(b"="))
    };
    let environment = std::fs::read(format!("/proc/{}/environ", process.number()));
    // The number is the process's for as long as it is there.
    environment.is_ok_and(|all| all.split(|byte| *byte == 0).any(names_a_folder))
        && !process.is_gone()
}

/// A process, by a descriptor and not by its number, which another one has
/// after it.
#[derive(Debug)]
pub struct Process {
    descriptor: OwnedFd,
    number: i32,
}

impl Process {
    /// The one that listens on `socket`; none when nothing does. An error does
    /// not say whether there is one.
    pub fn on(socket: &Path) -> anyhow::Result<Option<Self>> {
        let not_told = || format!("which process listens on {} is not known", socket.display());
        let stream = match reach(socket) {
            Err(Errno::ENOENT | Errno::ECONNREFUSED) => return Ok(None),
            reached => reached.with_context(not_told)?,
        };
        let descriptor = socket::getsockopt(&stream, sockopt::PeerPidfd).with_context(not_told)?;
        let number =
            socket::getsockopt(&stream, sockopt::PeerCredentials).with_context(not_told)?;
        Ok(Some(Self {
            descriptor,
            number: number.pid(),
        }))
    }

    /// The process with this number, for a test that knows it is there.
    #[cfg(test)]
    pub fn of_a_test(number: u32) -> Self {
        let number = i32::try_from(number).unwrap();
        // SAFETY: the call reads two numbers and answers with a descriptor.
        let descriptor = unsafe { libc::syscall(libc::SYS_pidfd_open, number, 0) };
        let descriptor = i32::try_from(descriptor).unwrap();
        assert!(descriptor >= 0, "{}", std::io::Error::last_os_error());
        // SAFETY: the descriptor is new, and this alone has it.
        let descriptor = unsafe { <OwnedFd as std::os::fd::FromRawFd>::from_raw_fd(descriptor) };
        Self { descriptor, number }
    }

    pub fn number(&self) -> i32 {
        self.number
    }

    pub fn is_gone(&self) -> bool {
        // The descriptor of a process reads as ready once it has ended.
        let mut look = [PollFd::new(self.descriptor.as_fd(), PollFlags::POLLIN)];
        poll(&mut look, PollTimeout::ZERO).is_ok_and(|ready| ready > 0)
    }

    async fn is_gone_within(&self, within: Duration) -> bool {
        let started = Instant::now();
        while !self.is_gone() {
            if started.elapsed() >= within {
                return false;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
        true
    }

    fn signal(&self, signal: Signal) -> anyhow::Result<()> {
        // SAFETY: the descriptor is open as long as `self`, and no more is told of the signal.
        let sent = unsafe {
            libc::syscall(
                libc::SYS_pidfd_send_signal,
                self.descriptor.as_raw_fd(),
                signal as libc::c_int,
                std::ptr::null::<libc::siginfo_t>(),
                0,
            )
        };
        match Errno::result(sent) {
            Ok(_) | Err(Errno::ESRCH) => Ok(()),
            Err(error) => {
                Err(error).with_context(|| format!("process {} is not sent {signal}", self.number))
            }
        }
    }
}

pub async fn connect(socket: &Path) -> anyhow::Result<Orders> {
    let started = Instant::now();
    while !socket.exists() {
        if started.elapsed() > STARTING {
            bail!("the vmm never listened on {}", socket.display());
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    Ok(orders(socket))
}

async fn end(vmm: &MayEnd, within: Duration) -> anyhow::Result<()> {
    let socket = vmm.socket();
    let process = match vmm.process() {
        Some(process) => Some(Arc::clone(process)),
        None => Process::on(socket)?.map(Arc::new),
    };
    match process {
        None => tracing::warn!("nothing listens on {}", socket.display()),
        Some(process) => {
            let pid = process.number();
            process.signal(Signal::SIGTERM)?;
            if !process.is_gone_within(within).await {
                process.signal(Signal::SIGKILL)?;
                if !process.is_gone_within(KILLED).await {
                    bail!("process {pid} was killed and has not ended yet");
                }
            }
            tracing::info!(%pid, socket = %socket.display(), "a vmm is ended");
        }
    }
    // Another one may listen there since.
    if !listened(socket) {
        let _ = std::fs::remove_file(socket);
    }
    Ok(())
}

fn ip(arguments: &[&str]) -> anyhow::Result<()> {
    let status = std::process::Command::new("ip")
        .args(arguments)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .context("ip does not run")?;
    match status.success() {
        true => Ok(()),
        false => bail!("ip {} failed: {status}", arguments.join(" ")),
    }
}

pub fn tap_name(prefix: &str, machine: &str, net: &str) -> String {
    let hash = format!("{machine}/{net}")
        .bytes()
        .fold(0x811c_9dc5_u32, |hash, byte| {
            (hash ^ u32::from(byte)).wrapping_mul(0x0100_0193)
        });
    let mut name = format!("{prefix}{hash:08x}");
    name.truncate(DEVICE_NAME);
    name
}

fn make_tap(name: &str) -> anyhow::Result<()> {
    let _ = ip(&["link", "del", name]);
    ip(&[
        "tuntap",
        "add",
        "dev",
        name,
        "mode",
        "tap",
        "multi_queue",
        "vnet_hdr",
    ])?;
    ip(&["link", "set", name, "up"])
}

fn remove_tap(name: &str) {
    if let Err(error) = ip(&["link", "del", name]) {
        tracing::debug!("{error:#}");
    }
}

#[cfg(test)]
mod tests {
    use std::os::unix::net::{UnixDatagram, UnixListener};

    use super::*;

    /// The socket this program listens on when a test starts it as a vmm.
    const LISTENS: &str = "VIRTAX_TEST_VMM_LISTENS";
    /// Set when that vmm does not end when it is asked to.
    const STUBBORN: &str = "VIRTAX_TEST_VMM_STUBBORN";

    /// What such a vmm runs. Nothing without [`LISTENS`].
    #[test]
    fn as_a_vmm() {
        let Some(socket) = std::env::var_os(LISTENS).map(PathBuf::from) else {
            return;
        };
        if std::env::var_os(STUBBORN).is_some() {
            // SAFETY: the signal is ignored, so no handler runs.
            unsafe {
                nix::sys::signal::signal(Signal::SIGTERM, nix::sys::signal::SigHandler::SigIgn)
            }
            .unwrap();
        }
        let _listener = UnixListener::bind(socket).unwrap();
        std::thread::sleep(Duration::from_secs(60));
    }

    struct Vmm(std::process::Child);

    impl Vmm {
        fn on(socket: &Path, stubborn: bool) -> Self {
            Self::with(socket, &[STUBBORN][..usize::from(stubborn)])
        }

        fn with(socket: &Path, set: &[&str]) -> Self {
            let mut program = std::process::Command::new(std::env::current_exe().unwrap());
            program
                .args(["--exact", "vmm::tests::as_a_vmm"])
                .env_remove(crate::work::protection::FOLDER)
                .env(LISTENS, socket)
                .envs(set.iter().map(|name| (name, "1")))
                .stdout(Stdio::null());
            let vmm = Self(program.spawn().unwrap());
            let started = Instant::now();
            while !listened(socket) {
                assert!(started.elapsed() < Duration::from_secs(20), "it listens");
                std::thread::sleep(Duration::from_millis(10));
            }
            vmm
        }

        fn runs(&mut self) -> bool {
            self.0.try_wait().unwrap().is_none()
        }
    }

    impl Drop for Vmm {
        fn drop(&mut self) {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }

    fn by_its_socket(socket: &Path) -> MayEnd {
        MayEnd::of_a_test(socket, None)
    }

    #[tokio::test]
    async fn a_vmm_is_gone_and_its_socket_with_it_once_it_is_ended() {
        let directory = tempfile::tempdir().unwrap();
        let socket = directory.path().join("a.sock");
        for stubborn in [false, true] {
            let mut vmm = Vmm::on(&socket, stubborn);
            let within = Duration::from_millis(300);
            end(&by_its_socket(&socket), within).await.unwrap();
            assert!(!vmm.runs(), "stubborn: {stubborn}");
            assert!(!socket.exists());
        }
    }

    /// Which process listens cannot always be told. Then none is ended, and
    /// the socket stays for the next look.
    #[tokio::test]
    async fn a_vmm_whose_process_is_not_known_is_not_said_to_be_ended() {
        let directory = tempfile::tempdir().unwrap();
        let socket = directory.path().join("a.sock");
        let _other_kind = UnixDatagram::bind(&socket).unwrap();
        let ended = end(&by_its_socket(&socket), Duration::ZERO).await;
        assert!(ended.is_err(), "nothing was seen to end");
        assert!(socket.exists(), "the socket is there to be looked at again");
    }

    /// A vmm is ended as the process it was known by, and what listens on the
    /// same socket after it is not.
    #[tokio::test]
    async fn what_took_a_vmms_place_is_not_ended_for_it() {
        let directory = tempfile::tempdir().unwrap();
        let socket = directory.path().join("a.sock");
        let first = Vmm::on(&socket, false);
        let process = Process::on(&socket).unwrap().unwrap();
        assert!(!process.is_gone());
        drop(first);
        assert!(process.is_gone());
        std::fs::remove_file(&socket).unwrap();
        let mut second = Vmm::on(&socket, false);
        let known = MayEnd::of_a_test(&socket, Some(process));
        end(&known, Duration::from_secs(5)).await.unwrap();
        assert!(second.runs(), "the other one runs on");
        assert!(listened(&socket), "and is reached");
    }

    /// A vmm that takes no connection for now has a queue of them, which may be
    /// full: whether it listens is told at once all the same.
    #[test]
    fn a_vmm_whose_queue_is_full_listens() {
        let directory = tempfile::tempdir().unwrap();
        let socket = directory.path().join("a.sock");
        let _listener = UnixListener::bind(&socket).unwrap();
        let mut queued = Vec::new();
        while let Ok(stream) = reach(&socket) {
            queued.push(stream);
        }
        let (said, says) = std::sync::mpsc::channel();
        std::thread::spawn(move || said.send(listened(&socket)));
        assert_eq!(says.recv_timeout(Duration::from_secs(5)), Ok(true));
        assert!(!queued.is_empty());
    }

    #[test]
    fn a_tap_is_named_the_same_for_the_same_net_of_the_same_machine() {
        let one = tap_name("vx", "m1", "eth0");
        assert_eq!(one, tap_name("vx", "m1", "eth0"));
        assert_ne!(one, tap_name("vx", "m2", "eth0"));
        assert_eq!(one.len(), 10);
        assert_eq!(tap_name("virtax-x", "m1", "eth0").len(), 15);
    }

    /// By what a vmm was started with, whoever asks.
    #[test]
    fn a_vmm_started_to_keep_its_machine_is_told_from_others() {
        let directory = tempfile::tempdir().unwrap();
        let folder = crate::work::protection::FOLDER;
        for (number, (set, keeps)) in [(vec![folder], true), (vec!["ANOTHER"], false)]
            .into_iter()
            .enumerate()
        {
            let socket = directory.path().join(format!("{number}.sock"));
            assert!(!is_to_keep(&socket), "nothing is there");
            let _vmm = Vmm::with(&socket, &set);
            assert_eq!(is_to_keep(&socket), keeps, "{set:?}");
        }
    }
}
