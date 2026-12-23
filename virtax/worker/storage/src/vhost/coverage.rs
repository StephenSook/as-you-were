use super::*;
use crate::vhost::Device;
use vhost::vhost_user::VhostUserBackendReqHandlerMut as _;

#[test]
fn an_enabled_queue_requires_its_own_row() {
    let root = tempfile::tempdir().unwrap();
    let mut device = Device::new(
        Arc::new(Recorded::default()),
        [0; 20],
        3,
        watcher().gate("round".into(), || 0),
        Arc::default(),
        "round".into(),
    )
    .unwrap();
    let dir = root.path().join("round");
    device.kept = Some(dir.clone());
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
}

/// A machine asks again after each reset of its disk; the open requests of a
/// crash are not thrown away for one that asks instead of giving them back.
#[test]
fn a_new_table_is_made_each_time_one_is_asked_for_but_not_over_a_crash_s() {
    let root = tempfile::tempdir().unwrap();
    let dir = root.path().join("round");
    let asked = vhost::vhost_user::message::VhostUserInflight::new(0, 0, 1, 16);
    let device = |owed| {
        let mut device = Device::new(
            Arc::new(Recorded::default()),
            [0; 20],
            1,
            watcher().gate("round".into(), || 0),
            Arc::default(),
            "round".into(),
        )
        .unwrap();
        device.kept = Some(dir.clone());
        device.owed = owed;
        device
    };
    let ring = |device: &Device<Recorded>| device.inflight.clone().unwrap().queue(0, 16).unwrap();
    let mut before = device(false);
    for _reset in 0..2 {
        let (given, table) = before.get_inflight_fd(&asked).unwrap();
        before.set_inflight_fd(&given, table).unwrap();
        assert!(ring(&before).recover(0).heads.is_empty());
        ring(&before).taken(5, 1);
    }
    drop(before);

    let mut after = device(true);
    assert!(after.get_inflight_fd(&asked).is_err());
    let kept = std::fs::File::options()
        .read(true)
        .write(true)
        .open(dir.join("inflight"))
        .unwrap();
    let given = crate::vhost::inflight::make(1, 16, 1).unwrap().0;
    after.set_inflight_fd(&given, kept).unwrap();
    assert_eq!(ring(&after).recover(0).heads, [5]);
    let (given, table) = after.get_inflight_fd(&asked).unwrap();
    after.set_inflight_fd(&given, table).unwrap();
    assert!(ring(&after).recover(0).heads.is_empty());
}
