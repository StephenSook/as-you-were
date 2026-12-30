/// A disk is frozen, a write after that is flushed, and the storage server is
/// started again. With `heard` false the cluster never got the word of the
/// freeze. The pool works all the time.
fn a_write_after_a_freeze_is_there_after_a_restart(heard: bool) {
    let place = Place::small();
    let volume = VolumeName::from("v");
    place
        .record
        .put("v", 32 * MIB, &[], Some("v-0"), Some("worker-0"));
    let armed = Arc::new(AtomicBool::new(false));
    let crashed = Arc::new(AtomicBool::new(false));
    let storage_server = || {
        Engine::new(EngineConfig {
            node: NodeName::from("worker-0"),
            local: place.dir.path().join("worker-0"),
            pools: HashMap::from([(PoolName::from("pool-a"), place.base() as Arc<dyn PoolIo>)]),
            chunk: place.chunk,
            segment: place.segment,
            // Once armed, it lets the cluster hear nothing from the next
            // Frozen on.
            cluster: Arc::new(CrashingAtFrozen {
                inner: place.record.view("worker-0"),
                armed: Arc::clone(&armed),
                crashed: Arc::clone(&crashed),
                record: place.record.clone(),
                node: NodeName::from("worker-0"),
            }),
            pieces: virtax_storage::engine::PIECES,
        })
        .expect("an engine")
    };

    let first = storage_server();
    let disk = first.warm(&volume).expect("the disk is served");
    disk.write(0, &pattern(1, 4096)).expect("a write");
    disk.flush().expect("a flush");
    armed.store(!heard, Ordering::Release);
    first
        .freeze(&volume, LayerName::from("v-1"))
        .expect("a freeze");
    disk.write(8192, &pattern(2, 4096)).expect("a write");
    disk.flush().expect("a flush: the write is confirmed");
    drop(disk);
    let _ = first.stop();
    drop(first);

    crashed.store(false, Ordering::Release);
    let again = storage_server();
    let disk = again.warm(&volume).expect("the disk is served again");
    let mut read = vec![0; 4096];
    disk.read(0, &mut read).expect("a read");
    assert!(read == pattern(1, 4096), "the write before the freeze");
    disk.read(8192, &mut read).expect("a read");
    assert!(
        read == pattern(2, 4096),
        "the confirmed write after the freeze is gone; its place is all zeros: {}",
        read.iter().all(|byte| *byte == 0)
    );
}

#[test]
fn a_write_after_a_freeze_the_cluster_heard_of_is_there_after_a_restart() {
    a_write_after_a_freeze_is_there_after_a_restart(true);
}

#[test]
fn a_write_after_a_freeze_the_cluster_did_not_hear_of_is_there_after_a_restart() {
    a_write_after_a_freeze_is_there_after_a_restart(false);
}
