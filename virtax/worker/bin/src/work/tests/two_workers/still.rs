//! A stand-in monitor gives no state of a machine whose disk is still open,
//! and does not wait for answers of a storage server that is gone.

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

/// The storage server ends under a machine that writes. A pause then waits
/// for nothing, as in virtax's vmm, where a link that breaks ends the wait for
/// what is in flight. Served again, the disk has all that was written, also
/// where the server's own copy of the layer is gone: it had stopped as told,
/// so the pool has every write that was answered.
#[tokio::test(flavor = "multi_thread")]
async fn a_machine_whose_storage_server_ended_lets_go_of_its_disk_at_once() {
    for copy_gone in [false, true] {
        lets_go_of_its_disk_at_once(copy_gone).await;
    }
}

async fn lets_go_of_its_disk_at_once(copy_gone: bool) {
    let mut bench = Bench::up(22, None).await;
    let (machine, disk) = ("mch-unserved", "dsk-mch-unserved");
    bench.machine(machine, "worker-0").await;
    let writing = Writing::start(machine, disk, &bench.serves());
    bench.ok("the first writes", writing.until_written(LEG / 4).await);
    let monitor = {
        let vmms = bench.sides[0].processes.running.lock().unwrap();
        let has_it = |vmm: &FakeVmm| {
            let held = vmm.0.lock().unwrap();
            held.holding
                .as_ref()
                .is_some_and(|(it, _)| it.id == machine)
        };
        vmms.values()
            .find(|(_, vmm)| has_it(vmm))
            .unwrap()
            .1
            .clone()
    };
    bench.stop_storage(0).await;
    let since = std::time::Instant::now();
    let paused = Vmm::pause(&monitor, Request::new(vmm::PauseRequest {})).await;
    let took = since.elapsed();
    assert!(paused.is_ok(), "{paused:?}");
    assert!(took < Duration::from_secs(5), "the pause took {took:?}");
    if copy_gone {
        bench.lose_copy(0, &format!("{disk}-live"));
    }
    bench.start_storage(0);
    let _ = Vmm::resume(&monitor, Request::new(vmm::ResumeRequest {})).await;
    bench.ok("the writes after", writing.until_written(LEG / 4).await);
    bench.ok("the read back", writing.read_back().await);
    let said = writing.end_after_links_ended();
    assert_eq!(said.links_ended, ["worker-0"]);
    bench.down().await;
}
