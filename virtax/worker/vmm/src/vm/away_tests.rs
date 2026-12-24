//! A disk whose storage server is not there yet when its machine comes back
//! or starts again is joined once it is there, whether or not the machine's
//! driver had started it by then, and as soon as it is there.

use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use vm_memory::GuestAddress;

use super::*;
use virtio::{Activation, Ending, Positions, Unjoined};

const PATIENCE: Duration = Duration::from_secs(10);

#[derive(Default)]
struct Server {
    there: AtomicBool,
    asked: AtomicUsize,
}

struct Disk {
    server: Arc<Server>,
    joined: bool,
}

impl Server {
    fn join(&self) -> anyhow::Result<()> {
        self.asked.fetch_add(1, Ordering::SeqCst);
        anyhow::ensure!(self.there.load(Ordering::SeqCst), "it is not there yet");
        Ok(())
    }
}

impl Backend for Disk {
    fn id(&self) -> u16 {
        2
    }
    fn class(&self) -> u32 {
        0x01_8000
    }
    fn features(&self) -> u64 {
        1 << 32
    }
    fn queues(&self) -> u16 {
        1
    }
    fn queue_size(&self) -> u16 {
        256
    }
    fn read_config(&self, _offset: u64, data: &mut [u8]) {
        data.fill(0);
    }
    fn activate(&mut self, _activation: Activation) -> anyhow::Result<()> {
        Ok(())
    }
    fn quiesce(&mut self) -> anyhow::Result<Positions> {
        Ok(vec![None])
    }
    fn reset(&mut self) -> Ending {
        Ending::default()
    }
    fn away(&self) -> bool {
        !self.joined
    }
    fn join(&mut self) -> anyhow::Result<()> {
        self.server.join()?;
        self.joined = true;
        Ok(())
    }
    fn rejoiner(&self) -> Option<virtio::Rejoin> {
        let server = self.server.clone();
        Some(Arc::new(move |_| server.join().map_err(Unjoined::Failed)))
    }
}

/// A machine with one disk, whose storage server is not there.
fn away(server: &Arc<Server>) -> (Maker, usize) {
    let vm = crate::vm::arch::machine_for_tests();
    let maker = Maker {
        joins: Arc::default(),
        routes: Arc::new(Routes::new(Arc::new(vm), Default::default()).unwrap()),
        windows: Arc::new(Windows(Vec::new())),
        guest: vm_memory::GuestMemoryMmap::from_ranges(&[(GuestAddress(0), 1 << 20)]).unwrap(),
        root: Arc::new(Mutex::new(pci::Root::new())),
        cpus: 1,
        gate: None,
        keep: None,
    };
    let disk = Disk {
        server: server.clone(),
        joined: false,
    };
    let slot = lock(&maker.root).free().unwrap();
    maker.place(slot, label(), Box::new(disk)).unwrap();
    (maker, slot)
}

fn label() -> Label {
    Label {
        kind: saved::Kind::Block,
        name: "root".into(),
    }
}

/// What joins the disk when the machine comes back.
fn joining(maker: &Maker) -> std::thread::JoinHandle<()> {
    let (_, rejoin) = lock(&maker.root).away().pop().unwrap();
    let (root, joins) = (Arc::downgrade(&maker.root), maker.joins.clone());
    std::thread::spawn(move || mend(&root, &joins, &label(), rejoin.as_ref()))
}

#[test]
#[ignore = "needs /dev/kvm"]
fn a_disk_that_no_driver_started_is_joined_once_its_storage_server_is_there() {
    let server = Arc::new(Server::default());
    let (maker, slot) = away(&server);
    let mending = joining(&maker);
    let began = Instant::now();
    while server.asked.load(Ordering::SeqCst) < 3 {
        assert!(!mending.is_finished(), "it is not asked for again");
        assert!(began.elapsed() < PATIENCE);
        std::thread::sleep(Duration::from_millis(1));
    }
    server.there.store(true, Ordering::SeqCst);
    mending.join().unwrap();
    let root = lock(&maker.root);
    assert!(!root.away_at(slot) && !root.lost_at(slot));
}

/// A machine's requests wait meanwhile, and the storage server of a kept one is
/// mostly away for moments: it is asked for often at first, and one that stays
/// away less. For any other machine it is as it was before any was kept.
#[test]
#[ignore = "needs /dev/kvm"]
fn a_storage_server_that_is_away_is_asked_for_often_at_first() {
    for kept in [true, false] {
        let server = Arc::new(Server::default());
        let (maker, _) = away(&server);
        let directory = tempfile::tempdir().unwrap();
        if kept {
            let owned = crate::keep::own(directory.path()).unwrap();
            let keep = Keep::begin(directory.path(), owned, Default::default(), None).unwrap();
            let answers = keep.answers(Part::Devices).unwrap();
            lock(&maker.root).keep(answers, keep.word(Word::PciAddress), 0);
        }
        let mending = joining(&maker);
        let asked = || server.asked.load(Ordering::SeqCst);
        std::thread::sleep(Duration::from_millis(200));
        let first = asked();
        std::thread::sleep(Duration::from_millis(1000));
        let later = asked() - first;
        server.there.store(true, Ordering::SeqCst);
        mending.join().unwrap();
        assert_eq!(first >= 10, kept, "{first} times in 200 ms");
        assert!(later <= 20, "{later} times in the second after");
    }
}
