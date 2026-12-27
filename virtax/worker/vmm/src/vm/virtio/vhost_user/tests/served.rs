//! Whole machines whose disks a storage server serves that does what each
//! test needs of it.

use std::os::unix::net::UnixListener;
use std::sync::atomic::{AtomicBool, AtomicUsize};

use tokio::sync::mpsc::unbounded_channel;
use tokio_util::sync::CancellationToken;
use virtax_machine::{Block, BlockName, Blocks, Boot, By, Bytes as Size, Machine, MachineId, Most};
use virtax_storage::{AttachAnswer, AttachRequest, DetachAnswer, DetachRequest};

use super::*;
use crate::fitting::{self, Fittings};
use crate::keep::Keep;
use crate::vm::memory::Backing;
use crate::vm::vcpu::Wanted;
use crate::vm::virtio::{DRIVER_OK, NO_VECTOR};
use crate::vm::{Beginning, Built, How, NotRestored, Setup, Shape, Vm};

const MEMORY: u64 = 64 << 20;
const DISKS: [&str; 2] = ["first", "second"];
/// Where each disk's queue has its rings.
const RINGS: [Rings; 2] = [rings(0x10_0000), rings(0x11_0000)];

const fn rings(at: u64) -> Rings {
    Rings {
        descriptors: at,
        asked: at + 0x1000,
        answered: at + 0x2000,
    }
}

/// What the storage server has of one disk.
#[derive(Default)]
struct Disk {
    asked: Asked,
    refuses: AtomicBool,
    /// It takes a link up and says nothing, and so many it did so with.
    silent: AtomicBool,
    silenced: AtomicUsize,
    /// The link that it serves.
    link: Mutex<Option<UnixStream>>,
    /// It has no table for the one that asks next.
    withholds: AtomicBool,
    /// The sectors that it was told to write.
    written: Mutex<Vec<u64>>,
}

/// It answers each attach, and each detach but one of the first disk while it
/// `hangs`.
struct Attaches {
    hangs: Arc<AtomicBool>,
}

#[tonic::async_trait]
impl virtax_storage::storage_server::Storage for Attaches {
    async fn attach(
        &self,
        request: tonic::Request<AttachRequest>,
    ) -> Result<tonic::Response<AttachAnswer>, tonic::Status> {
        Ok(tonic::Response::new(AttachAnswer {
            attached: request.into_inner().volume,
            attachment: 1,
        }))
    }

    async fn detach(
        &self,
        request: tonic::Request<DetachRequest>,
    ) -> Result<tonic::Response<DetachAnswer>, tonic::Status> {
        let hangs = self.hangs.load(Ordering::SeqCst);
        if hangs && request.get_ref().volume == DISKS[0] {
            std::future::pending::<()>().await;
        }
        Ok(tonic::Response::new(DetachAnswer {
            detached: request.into_inner().volume,
            superseded: false,
        }))
    }
}

/// A machine with two disks, and its storage server.
struct Served {
    directory: tempfile::TempDir,
    runtime: tokio::runtime::Runtime,
    stop: CancellationToken,
    storage: crate::storage::Storage,
    /// A detach of the first disk is not answered.
    hangs: Arc<AtomicBool>,
    disks: [Arc<Disk>; 2],
    memory: Arc<std::fs::File>,
    machine: Machine,
    fittings: Fittings,
}

impl Drop for Served {
    fn drop(&mut self) {
        self.stop.cancel();
    }
}

impl Served {
    fn new() -> Self {
        let directory = tempfile::tempdir().unwrap();
        let runtime = tokio::runtime::Builder::new_multi_thread()
            .worker_threads(1)
            .enable_all()
            .build()
            .unwrap();
        let (blocks, stop) = (
            directory.path().join("blocks.sock"),
            CancellationToken::new(),
        );
        let hangs = Arc::<AtomicBool>::default();
        runtime.block_on(async {
            let attaches = Attaches {
                hangs: hangs.clone(),
            };
            let service = virtax_storage::storage_server::StorageServer::new(attaches);
            let router = tonic::transport::Server::builder().add_service(service);
            let (at, stopping) = (blocks.clone(), stop.clone());
            tokio::spawn(async move { virtax_program::serve_unix(router, &at, stopping).await });
            while !blocks.exists() {
                tokio::time::sleep(Duration::from_millis(1)).await;
            }
        });
        let memory = Arc::new(crate::vm::memory::plain(MEMORY).unwrap());
        let vhost = directory.path().join("vhost");
        std::fs::create_dir(&vhost).unwrap();
        let place = |at: usize| (DISKS[at], RINGS[at]);
        let disks = [place(0), place(1)].map(|(name, rings)| {
            let disk = Arc::new(Disk::default());
            let socket = crate::storage::socket(&vhost, &VolumeName::from(name));
            let sessions = UnixListener::bind(socket).unwrap();
            let table = directory.path().join(name);
            let (of, memory) = (disk.clone(), seen(&memory));
            std::thread::spawn(move || {
                for session in sessions.incoming().map_while(Result::ok) {
                    of.serve(session, &memory, &rings, &table);
                }
            });
            disk
        });
        let block = |name: &str| Block {
            name: BlockName::from(name),
            volume: VolumeName::from(name),
        };
        let machine = Machine {
            id: MachineId::from("served"),
            cpus: 1,
            memory: Size(MEMORY),
            most: Most {
                cpus: 1,
                memory: Size(MEMORY),
            },
            blocks: Blocks {
                first: block(DISKS[0]),
                rest: vec![block(DISKS[1])],
            },
            boot: Boot {
                by: By::Kernel,
                block: BlockName::from(DISKS[0]),
            },
            nets: Vec::new(),
        };
        let fittings = Fittings {
            boot: fitting::Boot::Kernel {
                kernel: std::path::PathBuf::from("/nowhere/kernel").into(),
                command_line: String::new(),
                initramfs: None,
            },
            taps: Default::default(),
            memory: None,
            files: Default::default(),
            state: None,
            seen: None,
            assets: None,
            interrupt_controller: fitting::InterruptController::GicV3,
        };
        Self {
            storage: crate::storage::Storage::new(&blocks, runtime.handle().clone()),
            directory,
            runtime,
            stop,
            hangs,
            disks,
            memory,
            machine,
            fittings,
        }
    }

    fn setup<T>(&self, with: impl FnOnce(Setup<'_>) -> T) -> T {
        let _entered = self.runtime.enter();
        with(Setup {
            machine: &self.machine,
            fittings: &self.fittings,
            memory: &Backing::File(self.memory.clone()),
            storage: &self.storage,
            assets: None,
            out: unbounded_channel().0,
            endings: unbounded_channel().0,
        })
    }

    /// The state of the machine with a driver at each disk, which has left one
    /// write in the queue of the first.
    fn state(&self) -> saved::State {
        let mut state = self.setup(|setup| {
            let shape = Shape::of_machine(setup.machine).unwrap();
            let built = Built::make(setup, shape, false, None, None).unwrap();
            let vm = built.finish(Wanted::Pause, How::Booted).unwrap();
            vm.save().unwrap()
        });
        // Its processor waits, and carries nothing out.
        state.processors[0].mp_state = kvm_bindings::KVM_MP_STATE_HALTED.to_le_bytes().into();
        for (name, rings) in DISKS.into_iter().zip(RINGS) {
            let device = state.devices.iter_mut().find(|device| device.name == name);
            let transport = device.unwrap().transport.as_mut().unwrap();
            transport.status = u32::from(1 | 2 | 8 | DRIVER_OK);
            transport.driver_features = VERSION_1;
            transport.queues[0] = saved::Queue {
                size: 16,
                vector: u32::from(NO_VECTOR),
                enabled: true,
                desc: rings.descriptors,
                avail: rings.asked,
                used: rings.answered,
                position: Some(saved::Position::default()),
            };
        }
        RINGS[0].write(&seen(&self.memory), &[7]);
        state
    }

    /// The machine goes on from `state` in a new vmm, held, and is kept there.
    fn go_on(&self, state: &saved::State, carried: bool) -> anyhow::Result<(Vm, Arc<Keep>)> {
        let kept = self.directory.path().join("kept");
        let owned = crate::keep::own(&kept).unwrap();
        let keep = Arc::new(Keep::begin(&kept, owned, Default::default(), None)?);
        let vm = self.setup(|setup| match carried {
            true => Vm::start_kept(setup, Beginning::Carry(state), true, keep.clone()),
            false => Vm::prepare_kept(setup, Shape::of_state(state)?, keep.clone())?
                .restore(state, true)
                .map_err(|not| match not {
                    NotRestored::NotAsBuilt(_) => anyhow::anyhow!("it is built otherwise"),
                    NotRestored::Failed(error) => error,
                }),
        })?;
        Ok((vm, keep))
    }
}

/// The machine's memory as its storage server has it.
fn seen(memory: &std::fs::File) -> GuestMemoryMmap {
    let file = vm_memory::FileOffset::new(memory.try_clone().unwrap(), 0);
    let all = (GuestAddress(0), MEMORY as usize, Some(file));
    GuestMemoryMmap::from_ranges_with_files([all]).unwrap()
}

impl Disk {
    fn serve(&self, session: UnixStream, memory: &GuestMemoryMmap, rings: &Rings, table: &Path) {
        if self.silent.load(Ordering::SeqCst) {
            self.silenced.fetch_add(1, Ordering::SeqCst);
            // Whoever waits for it all the same is seen to, and does not hang.
            session.set_read_timeout(Some(10 * IN_FLIGHT)).unwrap();
            let _ = (&session).read_to_end(&mut Vec::new());
            return;
        }
        *self.link.lock().unwrap() = Some(session.try_clone().unwrap());
        let watch = |request| {
            if request == SET_VRING_ENABLE {
                let written = rings.carry_out(memory, base(&self.asked));
                self.written.lock().unwrap().extend(written);
            }
            true
        };
        serve_offering(
            offered(),
            session,
            self.asked.clone(),
            self.refuses.load(Ordering::SeqCst),
            Duration::ZERO,
            (
                || (!self.withholds.swap(false, Ordering::SeqCst)).then(|| anew(table)),
                watch,
            ),
        );
    }
}

/// What a machine left in the queue of a disk is carried out as soon as that
/// queue runs, and a second try from the same state would do it again. So
/// none runs before each disk has the table it goes on with.
#[test]
#[ignore = "needs /dev/kvm"]
fn no_disk_of_a_state_runs_before_every_one_has_its_table() {
    for carried in [true, false] {
        let served = Served::new();
        let state = served.state();
        let [first, second] = &served.disks;
        second.refuses.store(true, Ordering::SeqCst);
        let refused = served.go_on(&state, carried).err().expect("it is refused");
        let why = format!("{refused:#}");
        assert!(why.contains("refuses the table"), "{why}");
        assert_eq!(*first.written.lock().unwrap(), [0u64; 0], "{why}");

        second.refuses.store(false, Ordering::SeqCst);
        let (vm, keep) = served.go_on(&state, carried).expect("it goes on");
        assert_eq!(*first.written.lock().unwrap(), [7]);
        assert_eq!(*second.written.lock().unwrap(), [0u64; 0]);
        for disk in keep.devices().unwrap().disks {
            assert!(disk.table.is_some() && disk.lack.is_empty(), "{disk:?}");
        }
        drop(vm);
    }
}

/// A storage server that had no table for a disk has said so: the machine goes
/// on and is not protected, also when a table could be had by now.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_disk_whose_table_comes_late_goes_on_without_it() {
    for carried in [true, false] {
        let served = Served::new();
        let state = served.state();
        let [first, second] = &served.disks;
        second.withholds.store(true, Ordering::SeqCst);
        let (vm, keep) = served.go_on(&state, carried).expect("it goes on");
        assert_eq!(*first.written.lock().unwrap(), [7]);
        let disks = keep.devices().unwrap().disks;
        let had: Vec<_> = disks.iter().map(|disk| disk.table.is_some()).collect();
        assert_eq!(had, [true, false], "{disks:?}");
        assert!(disks[1].lack.contains("keeps no table"), "{disks:?}");
        drop(vm);
    }
}

/// The start of a kept machine's disk waits as long for a storage server that
/// is stuck as it is joined again as for one that is stuck before.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_start_does_not_wait_for_a_storage_server_that_is_silent_as_it_is_joined_again() {
    let (served, machine) = (Served::new(), machine());
    let [name, _] = DISKS;
    let block = VhostUserBlock::pending(served.storage.clone(), name.into(), name.into(), 1, 1);
    let mut block = block.of_kept(true);
    let (_, serving) = joined(&mut block);
    block.keep(0);
    block.written();
    served.disks[0].silent.store(true, Ordering::SeqCst);
    let link = block.link.as_ref().unwrap();
    link.watched.shutdown(Shutdown::Both).unwrap();
    serving.join().unwrap();
    let began = Instant::now();
    let started = block.activate(activation(&machine, Activated::ByDriver, 1));
    let why = format!("{:#}", started.unwrap_err());
    assert!(why.contains(LATE), "{why}");
    assert!(began.elapsed() < IN_FLIGHT * 3 / 2, "{:?}", began.elapsed());
}

/// A disk that its driver has not started, or that needs a reset, has nothing
/// to go on with: its storage server is not asked for that.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_disk_that_does_not_run_does_not_hold_its_machine_back() {
    let ran = 1 | 2 | 8 | u32::from(DRIVER_OK);
    let needs_reset = u32::from(super::super::super::NEEDS_RESET);
    for (status, again) in [(0, false), (1 | 2 | 8, false), (ran | needs_reset, true)] {
        for carried in [true, false] {
            let served = Served::new();
            let mut state = served.state();
            let named = |device: &&mut saved::Device| device.name == DISKS[1];
            let device = state.devices.iter_mut().find(named).unwrap();
            let transport = device.transport.as_mut().unwrap();
            (transport.status, transport.started_again) = (status, again);
            let [first, second] = &served.disks;
            second.refuses.store(true, Ordering::SeqCst);
            let (vm, keep) = served.go_on(&state, carried).expect("it goes on");
            assert_eq!(*first.written.lock().unwrap(), [7]);
            assert_eq!(count(&second.asked, SET_VRING_ENABLE), 0);
            for disk in keep.devices().unwrap().disks {
                assert!(disk.table.is_some() && disk.lack.is_empty(), "{disk:?}");
            }
            drop(vm);
        }
    }
}

/// The first link of a disk is had in time or not at all, also when the
/// storage server does not answer that the disk is let go then.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_first_link_that_says_nothing_is_not_waited_for() {
    for carried in [true, false] {
        let served = Served::new();
        let state = served.state();
        served.disks[0].silent.store(true, Ordering::SeqCst);
        served.hangs.store(true, Ordering::SeqCst);
        let began = Instant::now();
        let refused = served.go_on(&state, carried).err().expect("it is refused");
        let took = began.elapsed();
        let why = format!("{refused:#}");
        assert!(why.contains(LATE), "{why}");
        assert!(took < 2 * IN_FLIGHT, "{took:?}, carried {carried}");
        served.hangs.store(false, Ordering::SeqCst);
    }
}

/// What opens a broken link again is made before the machine is kept. It does
/// not wait longer for a storage server for that.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_link_that_is_opened_again_and_says_nothing_is_given_up() {
    for carried in [true, false] {
        let served = Served::new();
        let state = served.state();
        let (vm, _keep) = served.go_on(&state, carried).expect("it goes on");
        vm.resume().expect("it runs");
        let [disk, _] = &served.disks;
        let runs = || count(&disk.asked, SET_VRING_ENABLE);
        let within = |most: Duration, is: &dyn Fn() -> bool| {
            let since = Instant::now();
            while !is() && since.elapsed() < most {
                std::thread::sleep(Duration::from_millis(1));
            }
            is()
        };
        let before = runs();
        disk.silent.store(true, Ordering::SeqCst);
        let link = disk.link.lock().unwrap().take().unwrap();
        link.shutdown(Shutdown::Both).unwrap();
        let silenced = || disk.silenced.load(Ordering::SeqCst) == 1;
        assert!(within(PATIENT, &silenced), "it is not opened again");
        disk.silent.store(false, Ordering::SeqCst);
        assert!(
            within(3 * IN_FLIGHT, &|| runs() > before),
            "it waits for the one that says nothing"
        );
        drop(vm);
    }
}

/// A listener that takes no connection up has room for a few that wait. The
/// disk of a kept machine does not wait there for ever.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_connection_that_is_not_taken_up_is_not_waited_for() {
    for carried in [true, false] {
        let served = Served::new();
        let state = served.state();
        let vhost = served.directory.path().join("vhost");
        let socket = crate::storage::socket(&vhost, &VolumeName::from(DISKS[0]));
        std::fs::remove_file(&socket).unwrap();
        let full = UnixListener::bind(&socket).unwrap();
        // SAFETY: the descriptor is the listener's own; only its room changes.
        assert_eq!(unsafe { libc::listen(full.as_raw_fd(), 0) }, 0);
        let _waits = UnixStream::connect(&socket).unwrap();
        let (done, refused) = mpsc::channel();
        let refused = std::thread::scope(|scope| {
            scope.spawn(|| {
                let refused = served.go_on(&state, carried).err();
                let _ = done.send(refused.map(|why| format!("{why:#}")));
            });
            let refused = refused.recv_timeout(3 * IN_FLIGHT);
            // Whoever waits there all the same is told to go.
            drop(full);
            refused
        });
        let why = refused.expect("it waits for ever").expect("it is refused");
        assert!(why.contains("cannot connect"), "{why}");
    }
}
