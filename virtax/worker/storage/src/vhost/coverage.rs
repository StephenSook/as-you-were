use super::*;
use crate::vhost::{Device, Owed};
use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;

fn kept_device(table: &crate::vhost::Table) -> Device<Recorded> {
    Device::new(
        Arc::new(Recorded::default()),
        [0; 20],
        3,
        watcher().gate("round".into(), || 0),
        Arc::default(),
        "round".into(),
        Some(table.clone()),
    )
    .unwrap()
}

#[test]
fn an_enabled_queue_requires_its_own_row() {
    let root = tempfile::tempdir().unwrap();
    let dir = root.path().join("round");
    let mut device = kept_device(&crate::vhost::Table {
        dir: dir.clone(),
        owed: Arc::new(Mutex::new(Owed::Nothing)),
    });
    for (index, size) in [(0, 256), (1, 128), (2, 128)] {
        device.set_vring_num(index, size).unwrap();
        assert!(device.set_vring_enable(index, true).is_err());
    }
    let (given, file) = crate::vhost::inflight::create(&dir, 2, 256, 3).unwrap();
    device.set_inflight_fd(&given, file).unwrap();
    device.set_vring_enable(0, true).unwrap();
    device.set_vring_enable(1, true).unwrap();
    assert!(device.set_vring_enable(2, true).is_err());
    assert!(!device.slots[2].enabled);
    // Once a new table was asked for, the one before is in no crash's reach.
    let asked = vhost::vhost_user::message::VhostUserInflight::new(0, 0, 2, 256);
    let (given, file) = device.get_inflight_fd(&asked).unwrap();
    assert!(device.set_vring_enable(0, true).is_err());
    device.set_inflight_fd(&given, file).unwrap();
    device.set_vring_enable(0, true).unwrap();
}

/// A machine asks again after each reset of its disk; the open requests of a
/// crash are not thrown away for one that asks before they are done again.
#[test]
fn a_new_table_is_made_each_time_one_is_asked_for_but_not_over_a_crash_s() {
    let root = tempfile::tempdir().unwrap();
    let table = |owed| crate::vhost::Table {
        dir: root.path().join("round"),
        owed: Arc::new(Mutex::new(owed)),
    };
    let asked = vhost::vhost_user::message::VhostUserInflight::new(0, 0, 1, 16);
    let ring = |device: &Device<Recorded>| device.inflight.clone().unwrap().queue(0, 16).unwrap();
    let mut before = kept_device(&table(Owed::Nothing));
    let (_, older) = before.get_inflight_fd(&asked).unwrap();
    for _reset in 0..2 {
        let (given, file) = before.get_inflight_fd(&asked).unwrap();
        before.set_inflight_fd(&given, file).unwrap();
        assert!(ring(&before).recover(0).heads.is_empty());
        ring(&before).taken(5, 1);
    }
    drop(before);

    let crashed = table(Owed::Open);
    let mut after = kept_device(&crashed);
    assert!(after.get_inflight_fd(&asked).is_err());
    let given = crate::vhost::inflight::make(1, 16, 1).unwrap().0;
    assert!(after.set_inflight_fd(&given, older).is_err());
    assert!(after.get_inflight_fd(&asked).is_err());
    let kept = File::options()
        .read(true)
        .write(true)
        .open(crashed.dir.join("inflight"))
        .unwrap();
    after
        .set_inflight_fd(&given, kept.try_clone().unwrap())
        .unwrap();
    assert_eq!(ring(&after).recover(0).heads, [5]);
    // Another crash now has to find it.
    assert!(after.get_inflight_fd(&asked).is_err());
    drop(after);
    let mut again = kept_device(&crashed);
    assert!(again.get_inflight_fd(&asked).is_err());
    let there = crate::vhost::inflight::identity(&kept).unwrap();
    let path = File::open(crashed.dir.join("inflight")).unwrap();
    assert_eq!(crate::vhost::inflight::identity(&path).unwrap(), there);
    again.set_inflight_fd(&given, kept).unwrap();
    ring(&again).answering(5);
    ring(&again).answered(5, 1);
    drop(again);
    // It was done, whichever connection asks then.
    let mut again = kept_device(&crashed);
    let (given, file) = again.get_inflight_fd(&asked).unwrap();
    again.set_inflight_fd(&given, file).unwrap();
    assert!(ring(&again).recover(0).heads.is_empty());
}

/// The vmm of a machine that started anew before its storage server was there
/// says so with the table it gives back: nothing is marked in it any more.
#[test]
fn a_table_given_back_with_nothing_open_makes_way_for_a_new_one_at_once() {
    let root = tempfile::tempdir().unwrap();
    let dir = root.path().join("round");
    for owed in [Owed::Open, Owed::Unsaid] {
        let (given, emptied) = crate::vhost::inflight::create(&dir, 1, 16, 3).unwrap();
        let mut device = kept_device(&crate::vhost::Table {
            dir: dir.clone(),
            owed: Arc::new(Mutex::new(owed)),
        });
        device.set_inflight_fd(&given, emptied).unwrap();
        let (given, new) = device.get_inflight_fd(&given).unwrap();
        device.set_inflight_fd(&given, new).unwrap();
        device.set_vring_num(0, 16).unwrap();
        device.set_vring_enable(0, true).unwrap();
    }
}

/// The protocol has no answer that refuses a table: a vmm that gets none waits
/// for it, and its machine with it. The end of the session is one.
#[test]
fn a_vmm_that_is_refused_a_table_is_not_left_to_wait() {
    use vhost::vhost_user::message::{VhostUserInflight, VhostUserProtocolFeatures};
    let root = tempfile::tempdir().unwrap();
    let table = crate::vhost::Table {
        dir: root.path().join("round"),
        owed: Arc::new(Mutex::new(Owed::Open)),
    };
    let (ours, theirs) = UnixStream::pair().unwrap();
    let serving = std::thread::spawn(move || {
        crate::vhost::serve_kept(
            theirs,
            Arc::new(Recorded::default()),
            id("round"),
            1,
            crate::vhost::Around {
                channel: &crate::vhost::Channel::default(),
                watcher: &watcher(),
                volume: "round",
                mapped: &Arc::default(),
            },
            Some(table),
        )
    });
    let (say, said) = channel();
    std::thread::spawn(move || {
        let mut frontend = Frontend::from_stream(ours, 1);
        frontend.set_owner().unwrap();
        frontend.get_features().unwrap();
        let protocol = vhost::vhost_user::VhostUserVirtioFeatures::PROTOCOL_FEATURES.bits();
        frontend.set_features(VERSION_1 | protocol).unwrap();
        frontend.get_protocol_features().unwrap();
        frontend
            .set_protocol_features(
                VhostUserProtocolFeatures::INFLIGHT_SHMFD | VhostUserProtocolFeatures::REPLY_ACK,
            )
            .unwrap();
        let asked = VhostUserInflight::new(0, 0, 1, 16);
        say.send(frontend.get_inflight_fd(&asked).is_err()).unwrap();
        // The link stays open until the test has seen the answer.
        std::thread::sleep(Duration::from_secs(4));
    });
    let limit = Duration::from_secs(3);
    assert_eq!(said.recv_timeout(limit), Ok(true), "the vmm waits");
    assert!(serving.join().unwrap().is_err());
}

/// Once a worker is back the vmm that takes the disk can be of either: of the
/// machine that went on, or of one started anew in place of one that did not.
#[test]
fn a_machine_started_anew_after_a_crash_gets_a_table_of_its_own() {
    let root = tempfile::tempdir().unwrap();
    let dir = root.path().join("round");
    let asked = vhost::vhost_user::message::VhostUserInflight::new(0, 0, 1, 16);
    let ring = |device: &Device<Recorded>| device.inflight.clone().unwrap().queue(0, 16).unwrap();
    for goes_on in [true, false] {
        let table = |owed| crate::vhost::Table {
            dir: dir.clone(),
            owed: Arc::new(Mutex::new(owed)),
        };
        let mut before = kept_device(&table(Owed::Nothing));
        let (given, kept) = before.get_inflight_fd(&asked).unwrap();
        before
            .set_inflight_fd(&given, kept.try_clone().unwrap())
            .unwrap();
        ring(&before).taken(5, 1);
        drop(before);

        let mut after = kept_device(&table(Owed::Unsaid));
        if goes_on {
            after.set_inflight_fd(&given, kept).unwrap();
            assert!(after.get_inflight_fd(&asked).is_err());
            assert_eq!(ring(&after).recover(0).heads, [5]);
        } else {
            let (given, file) = after.get_inflight_fd(&asked).unwrap();
            assert!(after.set_inflight_fd(&given, kept).is_err());
            after.set_inflight_fd(&given, file).unwrap();
            assert!(ring(&after).recover(0).heads.is_empty());
        }
    }
}
