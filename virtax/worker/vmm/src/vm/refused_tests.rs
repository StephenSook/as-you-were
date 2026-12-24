//! A disk that the storage server refuses for good ends a machine that came
//! back after a crash, and no other machine.

use std::sync::atomic::{AtomicBool, Ordering};

use super::*;
use tokio::sync::mpsc::{UnboundedReceiver, unbounded_channel};

/// A device that only says whether it was stopped, and why it is refused.
struct Fake {
    label: Label,
    refused: Option<String>,
    stopped: Arc<AtomicBool>,
}

impl pci::Function for Fake {
    fn label(&self) -> &Label {
        &self.label
    }
    fn config_read(&mut self, _offset: usize, _data: &mut [u8]) {}
    fn config_write(&mut self, _offset: usize, _data: &[u8]) {}
    fn bar(&self) -> Option<(u64, u64)> {
        None
    }
    fn bar_read(&mut self, _offset: u64, _data: &mut [u8]) {}
    fn bar_write(&mut self, _offset: u64, _data: &[u8]) {}
    fn quiesce(&mut self) -> anyhow::Result<()> {
        self.stopped.store(true, Ordering::SeqCst);
        Ok(())
    }
    fn thaw(&mut self) {}
    fn save(&mut self) -> anyhow::Result<saved::Device> {
        Ok(saved::Device::default())
    }
    fn restore(&mut self, _device: &saved::Device) -> anyhow::Result<()> {
        Ok(())
    }
    fn refused(&self) -> Option<String> {
        self.refused.clone()
    }
}

struct Rig {
    joins: Joins,
    root: pci::Root,
    gate: Arc<Gate>,
    ended: UnboundedReceiver<Ending>,
    net: Arc<AtomicBool>,
    disk: Arc<AtomicBool>,
}

/// A machine that runs, with a disk that is `refused` and a net.
fn rig(refused: Option<&str>) -> Rig {
    let mut root = pci::Root::new();
    let mut place = |slot, kind, name: &str, refused: Option<&str>| {
        let stopped = Arc::new(AtomicBool::new(false));
        let device = Fake {
            label: Label {
                kind,
                name: name.to_owned(),
            },
            refused: refused.map(str::to_owned),
            stopped: stopped.clone(),
        };
        assert!(root.place(slot, Box::new(device)));
        stopped
    };
    let disk = place(1, saved::Kind::Block, "root", refused);
    let net = place(2, saved::Kind::Net, "eth0", None);
    let gate = Arc::new(Gate::new(Wanted::Run, vec![true]));
    let (endings, ended) = unbounded_channel();
    let joins = Joins::default();
    let end = End {
        gate: gate.clone(),
        endings,
        keep: None,
    };
    assert!(joins.1.end.set(end).is_ok());
    Rig {
        joins,
        root,
        gate,
        ended,
        net,
        disk,
    }
}

#[test]
fn a_machine_that_came_back_ends_when_its_disk_is_refused_for_good() {
    let mut rig = rig(Some("server two has it open"));
    rig.joins.end_when_refused();
    assert!(rig.joins.ends(&mut rig.root));
    assert!(rig.net.load(Ordering::SeqCst), "its net still sends");
    assert!(!rig.disk.load(Ordering::SeqCst));
    assert_eq!(rig.gate.wanted(), Wanted::Pause);
    match rig.ended.try_recv() {
        Ok(Ending::NotServed(why)) => assert_eq!(why, "server two has it open"),
        _ => panic!("the machine is not ended"),
    }
}

#[test]
fn a_machine_runs_on_when_it_did_not_come_back_or_its_disk_is_only_away() {
    for (came_back, refused) in [(false, Some("server two has it open")), (true, None)] {
        let mut rig = rig(refused);
        if came_back {
            rig.joins.end_when_refused();
        }
        assert!(!rig.joins.ends(&mut rig.root));
        assert!(!rig.net.load(Ordering::SeqCst));
        assert_eq!(rig.gate.wanted(), Wanted::Run);
        assert!(rig.ended.try_recv().is_err());
    }
}
