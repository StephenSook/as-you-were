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
