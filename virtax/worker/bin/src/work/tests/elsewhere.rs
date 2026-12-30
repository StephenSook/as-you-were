//! The disk of a machine that came back, when another worker has it by now:
//! what this server has of it is old. To drop it would write that to the pool,
//! over what the other one wrote.

use super::raised::{Host, NOW, soon};
use super::*;
use crate::link;

const OTHER: &str = "worker-1";

impl Host {
    fn its_volume(&self) -> VolumeName {
        VolumeName::from(self.volume())
    }

    /// What the cluster has of the machine's disk from now on: whose storage
    /// server has it, and whether a machine has it open there. A disk that is
    /// let go stays with its storage server until that one has said so.
    fn disk_is(&self, holder: Option<&str>, open: bool) {
        self.local
            .change(|state| {
                let found = state.volumes.get_mut(&self.its_volume()).unwrap();
                found.held = holder.map(NodeName::from);
                found.open = found.held.clone().filter(|_| open);
            })
            .unwrap();
    }

    /// The cluster gave the machine to another worker, which has it still or
    /// has stopped it since.
    fn given_away(&self, stopped: bool) {
        self.disk_is(Some(OTHER), !stopped);
        self.local
            .change(|state| {
                let machine = state.machines.get_mut(&self.machine).unwrap();
                machine.on = (!stopped).then(|| OTHER.into());
                if stopped {
                    (machine.wanted, machine.phase) = (Phase::Stopped, Phase::Stopped);
                }
            })
            .unwrap();
    }

    /// The disks dropped, which writes them to the pool, and those given up as
    /// another worker's, of which nothing is written.
    pub(super) fn pushed_and_not(&self) -> (Vec<String>, Vec<String>) {
        let here = self.here.lock().unwrap();
        (here.dropped.clone(), here.elsewhere.clone())
    }

    fn has_it_said(&self) {
        self.write(&crate::work::raised::Record {
            socket: Some(self.socket()),
            ..self.record()
        });
    }
}

/// The machine is ended, by its own word or by its file when its vmm says
/// nothing, and of its disk nothing is written to the pool. None of it happens
/// in a view that may be from before.
#[tokio::test]
async fn nothing_is_written_of_a_disk_that_another_worker_has_since() {
    for (stopped, silent) in [(false, false), (true, false), (false, true), (true, true)] {
        let host = Host::new(&format!("given-away-{stopped}-{silent}")).await;
        host.has_it_said();
        if silent {
            let failing = &host.processes.starts.holding_fails;
            failing.store(usize::MAX, std::sync::atomic::Ordering::SeqCst);
        }
        host.local.behind(true);
        host.given_away(stopped);
        let working = host.work(NOW);
        working.passes(10, &host).await;
        assert_eq!(host.pushed_and_not(), (Vec::new(), Vec::new()));
        host.local.behind(false);
        soon("its vmm is ended", || host.processes.count() == 0).await;
        soon("its record goes", || !host.has(&working)).await;
        assert_eq!(
            host.pushed_and_not(),
            (Vec::new(), vec![host.volume()]),
            "stopped there: {stopped}, silent: {silent}"
        );
        working.end().await;
        host.end();
    }
}

/// A storage server of a build before does not give up what takes writes. It
/// is not told to drop it for that: the disk stays, and so does its record,
/// until the storage server says anew what it has.
#[tokio::test]
async fn a_storage_server_that_refuses_is_not_told_to_drop_the_disk() {
    let host = Host::new("refuses-elsewhere").await;
    host.has_it_said();
    host.here.lock().unwrap().knows_no_elsewhere = true;
    host.given_away(false);
    let working = host.work(NOW);
    let asked = || {
        let here = host.here.lock().unwrap();
        here.disks
            .iter()
            .filter(|(what, _)| *what == "give up")
            .count()
    };
    soon("it is asked to give the disk up", || asked() == 1).await;
    working.passes(20, &host).await;
    assert_eq!(asked(), 1, "it is not asked again and again");
    assert_eq!(host.pushed_and_not(), (Vec::new(), Vec::new()));
    assert!(host.has(&working), "it is known that the disk is here");
    let next = working.shared.letting_go(&host.its_volume(), false);
    assert!(matches!(next, LettingGo::NotNow(_)), "{next:?}");
    let root = Disk {
        name: "root".into(),
        volume: host.its_volume(),
    };
    let warmed = working
        .shared
        .warm(&host.machine, &[root])
        .await
        .unwrap_err();
    assert!(
        format!("{warmed:#}").contains("as it was before"),
        "{warmed:#}"
    );
    host.here.lock().unwrap().knows_no_elsewhere = false;
    host.here.lock().unwrap().restart.notify_waiters();
    soon("its record goes", || !host.has(&working)).await;
    assert_eq!(host.pushed_and_not(), (Vec::new(), vec![host.volume()]));
    working.end().await;
    host.end();
}

/// Whose a disk is, by all that the cluster's record can say of it. It names a
/// worker only once that one's word that the machine runs is agreed: before
/// that the only good bytes may be here, and they are written to the pool. So
/// may they be when the record has another live layer than this server: the
/// cluster freezes a disk in its record before the disk's server does.
#[tokio::test]
async fn a_disk_is_dropped_only_where_it_is_this_workers() {
    let host = Host::new("whose-disk").await;
    let (volume, node) = (host.its_volume(), host.local.node().0.clone());
    let us = Some(node.as_str());
    for keeps in [true, false] {
        let records = keeps.then(|| host.records(NOW, false));
        let working = host.work_with(records, &host.local);
        let knows = || {
            let heard = &working.shared.parts.link.heard;
            heard.read(|heard| heard.server_holds.is_some() && heard.lives.contains_key(&volume))
        };
        soon("the storage server says what it has", knows).await;
        let as_it_was = host.local.state().volumes[&volume].clone();
        let machine = host.local.state().machines[&host.machine].clone();
        for (on, holder, open, frozen, is_ours) in [
            (us, us, true, false, true),
            (us, us, false, false, true),
            (us, None, false, false, true),
            (us, None, false, true, true),
            (None, None, false, false, true),
            (None, None, false, true, true),
            (Some(OTHER), None, false, false, false),
            (Some(OTHER), Some(OTHER), true, false, false),
            (None, Some(OTHER), false, false, false),
        ] {
            host.disk_is(holder, open);
            if frozen {
                let its = volume.clone();
                host.local
                    .change(move |state| {
                        state.volumes.get_mut(&its).unwrap().live = Some("frozen-since".into())
                    })
                    .unwrap();
            }
            let mut placed = machine.clone();
            placed.on = on.map(NodeName::from);
            let of = host.machine.clone();
            host.local
                .change(|state| state.machines.insert(of, placed))
                .unwrap();
            let given = working.shared.letting_go(&volume, false);
            let dropped = Order::Drop {
                volume: volume.clone(),
                removed: false,
            };
            let given_up = Order::GiveUp {
                volume: volume.clone(),
                elsewhere: true,
            };
            let order = if is_ours || !keeps { dropped } else { given_up };
            assert_eq!(
                given,
                LettingGo::By(order),
                "on {on:?}, held by {holder:?}, open: {open}, frozen: {frozen}, keeps machines: {keeps}"
            );
            let (of, was) = (host.machine.clone(), machine.clone());
            host.local
                .change(|state| {
                    state.volumes.insert(volume.clone(), as_it_was.clone());
                    state.machines.insert(of, was)
                })
                .unwrap();
        }
        working.end().await;
    }
    host.end();
}

/// The storage server asks whose a disk is that it kept through the crash, and
/// writes it to the pool when it is this worker's. What this worker said
/// itself, and the cluster has not taken, is no answer to that.
#[tokio::test]
async fn a_storage_server_is_told_whose_a_disk_is_by_what_is_agreed() {
    let host = Host::new("whose-by-agreed").await;
    let (volume, node) = (host.its_volume(), host.local.node().clone());
    for (keeps, agreed, answer) in [
        (true, Some(OTHER), OTHER),
        (true, None, node.0.as_str()),
        (false, Some(OTHER), node.0.as_str()),
    ] {
        host.disk_is(agreed, true);
        let records = keeps.then(|| host.records(NOW, false));
        let working = host.work_with(records, &host.local);
        let (its, by) = (volume.clone(), node.clone());
        host.local.says_itself(move |state| {
            let found = state.volumes.get_mut(&its).unwrap();
            (found.open, found.held) = (Some(by.clone()), Some(by.clone()));
        });
        let ask = wire::asked::Ask::Volume(wire::AskVolume {
            volume: volume.0.clone(),
        });
        let heard = &working.shared.parts.link.heard;
        let answered = link::answered_for_test(&*host.local, heard, ask).await;
        let Some(wire::answered::To::Volume(answered)) = answered else {
            panic!("it knows the volume");
        };
        assert_eq!(
            answered.volume.unwrap().open.as_deref(),
            Some(answer),
            "agreed: {agreed:?}, keeps machines: {keeps}"
        );
        host.local.refuses_what_it_said();
        working.end().await;
    }
    host.end();
}
