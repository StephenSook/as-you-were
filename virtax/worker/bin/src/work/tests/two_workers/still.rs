//! A stand-in monitor gives no state of a machine whose disk is still open.

use super::*;

/// The storage server lets no disk go while its queue is open. A stand-in
/// that saves such a machine would let a move pass here that cannot pass there.
#[tokio::test(start_paused = true)]
async fn a_machine_whose_disk_is_still_open_is_not_saved() {
    let holding = machine::Machine {
        id: String::from("mch-r"),
        ..machine::Machine::default()
    };
    let monitor = FakeVmm(
        Arc::default(),
        Default::default(),
        Default::default(),
        Default::default(),
        Default::default(),
        Default::default(),
        Default::default(),
        Some(Arc::default()),
        Arc::default(),
        Arc::default(),
    );
    monitor.0.lock().unwrap().holding = Some((holding, machine::Phase::Paused as i32));
    let save = || Vmm::save(&monitor, Request::new(vmm::SaveRequest {}));
    monitor.6.rings.lock().unwrap().insert("mch-r".into());
    let saved = save().await.map(drop);
    assert!(saved.is_err(), "saved with its disk open: {saved:?}");
    monitor.6.rings.lock().unwrap().clear();
    let saved = save().await.map(drop);
    assert!(saved.is_ok(), "its disk is closed: {saved:?}");
}
