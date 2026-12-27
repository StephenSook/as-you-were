//! A storage server that starts with a store new to it, under a machine
//! running here: the machine's disk, open here and not in that store, is not
//! served, whatever the pool has of it; the worker stops the machine and holds the disk,
//! a start of it fails, its points still make machines, and removing it
//! frees the disk.

use super::super::two_workers::guest::{Guest, Session};
use super::*;

/// What the storage server's store keeps: whether it is new, and the live
/// layers it does not serve, with their volumes.
fn store_of(staged: &Staged) -> (bool, toml::Table) {
    let kept: toml::Table =
        std::fs::read_to_string(staged.directory.path().join("local").join("store"))
            .expect("the store has an identity")
            .parse()
            .expect("the identity reads");
    let behind = kept
        .get("behind")
        .and_then(|behind| behind.as_table())
        .cloned()
        .unwrap_or_default();
    (kept["fresh"].as_bool().expect("fresh or not"), behind)
}

/// Fails at once when the drive of the test's folders has less free room than
/// the pool that the test makes there. With less, the guest's requests were not
/// answered in the test's time, and the test only ran out of it.
#[allow(clippy::useless_conversion)]
fn room_for_the_pool() {
    let at = std::env::temp_dir();
    let path =
        std::ffi::CString::new(at.as_os_str().as_encoded_bytes()).expect("a path without NUL");
    // SAFETY: an all-zero statvfs is a valid value for the kernel to fill in.
    let mut seen: libc::statvfs = unsafe { std::mem::zeroed() };
    // SAFETY: path is a valid NUL-terminated string and seen outlives the call.
    let done = unsafe { libc::statvfs(path.as_ptr(), &raw mut seen) };
    assert_eq!(done, 0, "the free room of {} cannot be read", at.display());
    let free = u64::from(seen.f_bavail).saturating_mul(u64::from(seen.f_frsize));
    assert!(
        free >= POOL,
        "needs {} GiB free on {}, has {:.1}",
        POOL >> 30,
        at.display(),
        free as f64 / f64::from(1u32 << 30)
    );
}

async fn until(what: &str, done: impl Fn() -> bool) {
    until_within(PATIENCE, what, done).await;
}

async fn until_within(patience: Duration, what: &str, done: impl Fn() -> bool) {
    tokio::time::timeout(patience, async {
        while !done() {
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    })
    .await
    .unwrap_or_else(|_| panic!("{what}"));
}

#[tokio::test(flavor = "multi_thread")]
async fn a_machine_whose_store_is_emptied_under_it_is_stopped_and_its_disk_is_never_served_empty() {
    let mut staged = Staged::up(42).await;
    until("the store, new at the start, is known", || {
        !store_of(&staged).0
    })
    .await;
    assert!(
        store_of(&staged).1.is_empty(),
        "a new store on a worker where nothing is open refuses nothing"
    );
    staged.machine("mch-kept", SMALL).await;
    staged.capture("mch-kept", "pnt-kept").await;
    let saved = staged.states.last("mch-kept").expect("a state");

    staged.restart_storage(true).await;
    staged.until_phase("mch-kept", model::Phase::Stopped).await;
    assert!(
        crate::waiting::reason(&MachineId::from("mch-kept"), crate::waiting::Source::Lost)
            .is_some_and(|why| why.contains("it was stopped") && why.contains("dsk-mch-kept")),
        "why it stopped is said at the stop, without a start: {:?}",
        crate::waiting::reason(&MachineId::from("mch-kept"), crate::waiting::Source::Lost)
    );
    until("the emptied store is known", || !store_of(&staged).0).await;
    let behind = store_of(&staged).1;
    assert_eq!(
        behind
            .values()
            .filter_map(|volume| volume.as_str())
            .collect::<Vec<_>>(),
        ["dsk-mch-kept"],
        "the machine's disk is not served: {behind:?}"
    );
    assert!(
        !behind.keys().any(|live| staged
            .directory
            .path()
            .join("local")
            .join("layers")
            .join(live)
            .exists()),
        "its live layer is never opened in the new store"
    );
    let held = |staged: &Staged| {
        staged
            .control
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Volumes>()
            .get(&String::from("dsk-mch-kept"))
            .and_then(|found| found.held.clone())
    };
    assert_eq!(
        held(&staged).as_deref(),
        Some("worker-0"),
        "the stopped machine's disk stays held here"
    );

    staged
        .propose(cluster::change::Change::StartMachine(
            cluster::StartMachine {
                machine: "mch-kept".into(),
                on: String::new(),
            },
        ))
        .await;
    until("the start says why it fails", || {
        worker_says("mch-kept").is_some_and(|why| why.contains("not in the server's store"))
    })
    .await;
    assert_eq!(
        staged.placed("mch-kept").map(|placed| placed.phase()),
        Some(model::Phase::Stopped),
        "a start of the machine fails"
    );

    staged
        .start_from("mch-from-point", "pnt-kept", &saved)
        .await;

    staged.stop_and_remove("mch-kept").await;
    let freed = tokio::time::timeout(PATIENCE, async {
        while !(store_of(&staged).1.is_empty() && held(&staged).is_none()) {
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    })
    .await;
    assert!(
        freed.is_ok(),
        "the removal frees the disk: the store refuses {:?}, the disk is held by {:?}",
        store_of(&staged).1,
        held(&staged)
    );
    staged.down().await;
}

/// The worker started again, the storage server left up, after it stopped a
/// machine whose disk is not served: it knows nothing of that disk until the
/// new link says so, and lets nothing go before it has, so the disk stays
/// held here and refused.
#[tokio::test(flavor = "multi_thread")]
async fn a_worker_started_again_never_lets_a_disk_not_served_go() {
    let mut staged = Staged::up(43).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-again", SMALL).await;
    staged.restart_storage(true).await;
    staged.until_phase("mch-again", model::Phase::Stopped).await;
    until("the disk is refused", || !store_of(&staged).1.is_empty()).await;
    let held = |staged: &Staged| {
        staged
            .control
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Volumes>()
            .get(&String::from("dsk-mch-again"))
            .and_then(|found| found.held.clone())
    };
    for _ in 0..3 {
        staged.restart_worker().await;
        tokio::time::sleep(Duration::from_secs(2)).await;
        assert_eq!(
            store_of(&staged).1.len(),
            1,
            "the disk is still refused after the worker started again"
        );
        assert_eq!(
            held(&staged).as_deref(),
            Some("worker-0"),
            "the disk is still held here after the worker started again"
        );
    }
    staged.down().await;
}

/// A machine stopped while its storage server is down: the Drop of its disk
/// is cut, and given again as the link opens, before the worker names what
/// is open here, to a server started on an emptied store. The Drop is
/// refused, the disk stays held here and not served, and the machine is
/// stopped.
#[tokio::test(flavor = "multi_thread")]
async fn a_drop_cut_by_a_restart_on_an_emptied_store_leaves_the_disk_held() {
    let mut staged = Staged::up(44).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-cut-drop", SMALL).await;
    staged.stop_storage().await;
    staged
        .propose(cluster::change::Change::StopMachine(cluster::StopMachine {
            machine: "mch-cut-drop".into(),
            force: true,
            grace: 0,
        }))
        .await;
    tokio::time::sleep(Duration::from_secs(1)).await;
    staged.start_storage(true);
    staged
        .until_phase("mch-cut-drop", model::Phase::Stopped)
        .await;
    until("the disk is refused", || {
        store_of(&staged)
            .1
            .values()
            .any(|volume| volume.as_str() == Some("dsk-mch-cut-drop"))
    })
    .await;
    tokio::time::sleep(Duration::from_secs(2)).await;
    assert_eq!(
        staged
            .control
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Volumes>()
            .get(&String::from("dsk-mch-cut-drop"))
            .and_then(|found| found.held.clone())
            .as_deref(),
        Some("worker-0"),
        "the disk stays held here"
    );
    staged.down().await;
}

/// The store that comes back, under a worker that runs on: the real store
/// set aside (a disk that did not mount), the server started on an empty
/// one, which refuses the disk and stops the machine; then the real store
/// in its place again and the server started on it. What the server said
/// on the link before is not believed: nothing is refused, and the machine
/// starts again on its store. (Thanks to vf-s3a's read of #1447.)
#[tokio::test(flavor = "multi_thread")]
async fn the_store_that_comes_back_under_a_running_worker_starts_the_machine_again() {
    let mut staged = Staged::up(45).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-back", SMALL).await;
    let local = staged.directory.path().join("local");
    let aside = staged.directory.path().join("local-aside");

    staged.stop_storage().await;
    std::fs::rename(&local, &aside).unwrap();
    staged.start_storage(false);
    staged.until_phase("mch-back", model::Phase::Stopped).await;
    until("the disk is refused", || !store_of(&staged).1.is_empty()).await;

    staged.stop_storage().await;
    std::fs::remove_dir_all(&local).unwrap();
    std::fs::rename(&aside, &local).unwrap();
    staged.start_storage(false);
    staged
        .propose(cluster::change::Change::StartMachine(
            cluster::StartMachine {
                machine: "mch-back".into(),
                on: String::new(),
            },
        ))
        .await;
    staged.until_phase("mch-back", model::Phase::Running).await;
    let (fresh, behind) = store_of(&staged);
    assert!(!fresh, "the store that came back is the one the server had");
    assert!(
        behind.is_empty(),
        "nothing of the empty store's marks follows"
    );
    staged.down().await;
}

/// A disk plugged onto a running machine while its worker's store is new and
/// the worker's KnownStore is on its way: made before, never opened, nothing
/// of it written here. The machine's own disk, served before, is refused by
/// the new store as it must be; the plugged one is never named to it, and is
/// not refused.
#[tokio::test(flavor = "multi_thread")]
async fn a_disk_plugged_while_known_store_is_on_its_way_is_not_refused() {
    let mut staged = Staged::up(47).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-window", SMALL).await;
    staged.disk("dsk-plugged", SMALL).await;
    staged.stop_storage().await;
    staged.between.known_held.store(true, Ordering::SeqCst);
    staged.start_storage(true);
    let identity = staged.directory.path().join("local").join("store");
    until("the emptied store is new", || {
        identity.exists() && store_of(&staged).0
    })
    .await;
    staged
        .propose(cluster::change::Change::PlugDevice(cluster::PlugDevice {
            machine: "mch-window".into(),
            device: Some(cluster::NewDevice {
                kind: Some(cluster::new_device::Kind::Block(model::BlockDevice {
                    name: "data".into(),
                    disk: "dsk-plugged".into(),
                    mount_at: None,
                })),
            }),
        }))
        .await;
    tokio::time::sleep(Duration::from_secs(2)).await;
    assert!(store_of(&staged).0, "the KnownStore is still held");
    staged.between.known_held.store(false, Ordering::SeqCst);

    let refused = |staged: &Staged, disk: &str| {
        store_of(staged)
            .1
            .values()
            .any(|volume| volume.as_str() == Some(disk))
    };
    until("the machine's own disk is refused", || {
        refused(&staged, "dsk-mch-window")
    })
    .await;
    tokio::time::sleep(Duration::from_secs(2)).await;
    assert!(
        !refused(&staged, "dsk-plugged"),
        "the disk plugged in the window is not refused: {:?}",
        store_of(&staged).1
    );
    staged.down().await;
}

/// What a machine's storage server served is on this worker's disk before
/// the machine runs: so a worker gone at any moment after (a crash), started
/// again over an emptied store, names the disk to the new store, which
/// refuses it. A KnownStore never skips a disk that could have been written
/// here.
#[tokio::test(flavor = "multi_thread")]
async fn a_disk_served_is_kept_as_served_before_its_machine_runs() {
    let mut staged = Staged::up(48).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-served", SMALL).await;
    let held: serde_json::Value = serde_json::from_slice(
        &std::fs::read(staged.directory.path().join("held.json")).expect("the held file"),
    )
    .expect("it reads");
    assert_eq!(
        held["mch-served"]["served"],
        serde_json::json!(["dsk-mch-served"]),
        "the disk is kept as served once the machine runs: {held}"
    );

    staged.stop_worker().await;
    staged.restart_storage(true).await;
    staged.start_worker();
    let identity = staged.directory.path().join("local").join("store");
    until("the disk is refused by the new store", || {
        identity.exists()
            && store_of(&staged)
                .1
                .values()
                .any(|volume| volume.as_str() == Some("dsk-mch-served"))
    })
    .await;
    staged.down().await;
}

/// A second disk of a machine whose store is emptied under it: both disks
/// are refused and the machine stopped. The second is unplugged from the
/// stopped machine and removed alone, with the machine kept: it is let go
/// as removed, so the store refuses it no longer, and the machine's own disk
/// stays refused.
#[tokio::test(flavor = "multi_thread")]
async fn a_disk_not_served_removed_alone_is_let_go() {
    let mut staged = Staged::up(46).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-plugged", SMALL).await;
    staged.disk("dsk-data", SMALL).await;
    staged
        .propose(cluster::change::Change::PlugDevice(cluster::PlugDevice {
            machine: "mch-plugged".into(),
            device: Some(cluster::NewDevice {
                kind: Some(cluster::new_device::Kind::Block(model::BlockDevice {
                    name: "data".into(),
                    disk: "dsk-data".into(),
                    mount_at: None,
                })),
            }),
        }))
        .await;
    let open_here = |staged: &Staged| {
        staged
            .control
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Volumes>()
            .get(&String::from("dsk-data"))
            .is_some_and(|volume| volume.open.as_deref() == Some("worker-0"))
    };
    until("the plugged disk is open here", || open_here(&staged)).await;
    // Served on the old store, and so named to the new one: a disk never
    // served there had nothing written to it, and a new store refuses
    // only what was.
    let held = staged.directory.path().join("held.json");
    until("the plugged disk is served", || {
        std::fs::read(&held)
            .ok()
            .and_then(|bytes| serde_json::from_slice::<serde_json::Value>(&bytes).ok())
            .is_some_and(|held| {
                held["mch-plugged"]["served"]
                    .as_array()
                    .is_some_and(|served| served.iter().any(|disk| disk == "dsk-data"))
            })
    })
    .await;

    staged.restart_storage(true).await;
    staged
        .until_phase("mch-plugged", model::Phase::Stopped)
        .await;
    let refused = |staged: &Staged, disk: &str| {
        store_of(staged)
            .1
            .values()
            .any(|volume| volume.as_str() == Some(disk))
    };
    until("both disks are refused", || {
        refused(&staged, "dsk-mch-plugged") && refused(&staged, "dsk-data")
    })
    .await;

    staged
        .propose(cluster::change::Change::UnplugDevice(
            cluster::UnplugDevice {
                machine: "mch-plugged".into(),
                name: "data".into(),
            },
        ))
        .await;
    staged
        .propose(cluster::change::Change::RemoveDisk(cluster::RemoveDisk {
            disk: "dsk-data".into(),
        }))
        .await;
    until("the disk removed alone is refused no longer", || {
        !refused(&staged, "dsk-data")
    })
    .await;
    assert!(
        refused(&staged, "dsk-mch-plugged"),
        "the machine's own disk stays refused"
    );
    staged.down().await;
}

/// The storage server found that the log of a machine's disk lacks writes the
/// machine had been told of, as after a crash with a drive that lost them, and
/// wrote that down. The machine is stopped and says how many are missing, a
/// start says the same, a stop ends, and the disk stays held here. The next
/// start of the storage server does not have it served either.
#[tokio::test(flavor = "multi_thread")]
async fn a_machine_whose_disk_lacks_confirmed_writes_says_so_and_does_not_start_again() {
    let mut staged = Staged::up(50).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-lacks", SMALL).await;
    let recorded = |staged: &Staged| {
        staged
            .control
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Volumes>()
            .get(&String::from("dsk-mch-lacks"))
            .cloned()
            .expect("the disk")
    };
    let live = recorded(&staged).chain.into_iter().rev();
    let live = live.map(|layer| layer.layer).next().expect("a live layer");
    let local = staged.directory.path().join("local");
    let layer = local.join("layers").join(&live);
    assert!(layer.is_dir(), "{}", layer.display());

    staged.stop_storage().await;
    let (identity, _) = virtax_storage::identity::Identity::open(&local).expect("the store");
    identity
        .refuse_lacking(
            &"dsk-mch-lacks".into(),
            &live.as_str().into(),
            "its log ends after 6 batches, and 8 were answered: 2 are missing",
        )
        .expect("written down");
    drop(identity);
    staged.start_storage(false);
    staged.until_phase("mch-lacks", model::Phase::Stopped).await;
    let id = MachineId::from("mch-lacks");
    let why = crate::waiting::reason(&id, crate::waiting::Source::Lost);
    assert!(
        why.as_ref().is_some_and(|why| {
            why.contains("dsk-mch-lacks, as its log ends after 6 batches, and 8 were answered: 2 are missing")
                && why.contains("stays held here")
                && !why.contains("new to it")
        }),
        "{why:?}"
    );

    let start = || {
        cluster::change::Change::StartMachine(cluster::StartMachine {
            machine: "mch-lacks".into(),
            on: String::new(),
        })
    };
    staged.propose(start()).await;
    until("the start says why it fails", || {
        worker_says("mch-lacks").is_some_and(|why| {
            why.contains("is not served by this worker's storage server: its log ends after 6")
        })
    })
    .await;
    staged
        .propose(cluster::change::Change::StopMachine(cluster::StopMachine {
            machine: "mch-lacks".into(),
            force: true,
            grace: 0,
        }))
        .await;
    staged.until_phase("mch-lacks", model::Phase::Stopped).await;
    tokio::time::sleep(Duration::from_secs(2)).await;
    assert_eq!(
        recorded(&staged).held.as_deref(),
        Some("worker-0"),
        "no other worker opens it"
    );

    staged.restart_storage(false).await;
    staged.propose(start()).await;
    until("the start fails after a restart too", || {
        worker_says("mch-lacks").is_some_and(|why| why.contains("its log ends after 6"))
    })
    .await;
    let kept = std::fs::read_to_string(local.join("store")).expect("the store");
    assert!(kept.contains(&live), "{kept}");
    staged.down().await;
}

/// Of a machine's two disks the second lacks confirmed writes. The machine is
/// stopped and names that one alone, which stays held here, over a start that
/// is refused and a stop. The other is let go as at any stop. The machine is
/// removed: both are let go.
#[tokio::test(flavor = "multi_thread")]
async fn a_machine_with_one_of_two_disks_that_lacks_confirmed_writes_does_not_start_with_the_other()
{
    let mut staged = Staged::up(51).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-two", SMALL).await;
    staged.disk("dsk-more", SMALL).await;
    staged
        .propose(cluster::change::Change::PlugDevice(cluster::PlugDevice {
            machine: "mch-two".into(),
            device: Some(cluster::NewDevice {
                kind: Some(cluster::new_device::Kind::Block(model::BlockDevice {
                    name: "more".into(),
                    disk: "dsk-more".into(),
                    mount_at: None,
                })),
            }),
        }))
        .await;
    let both = ["dsk-mch-two", "dsk-more"];
    let recorded = |staged: &Staged, disk: &str| {
        staged
            .control
            .repository()
            .agreed()
            .1
            .table::<virtax_cluster::state::Volumes>()
            .get(&String::from(disk))
            .cloned()
            .expect("the disk")
    };
    let held = |staged: &Staged| both.map(|disk| recorded(staged, disk).held);
    let here = || Some(String::from("worker-0"));
    let worker_has = staged.directory.path().join("held.json");
    let serves_both = || {
        std::fs::read(&worker_has)
            .ok()
            .and_then(|bytes| serde_json::from_slice::<serde_json::Value>(&bytes).ok())
            .is_some_and(|kept| {
                let served = kept["mch-two"]["served"].as_array().cloned();
                served.is_some_and(|served| {
                    both.iter()
                        .all(|disk| served.iter().any(|one| one == *disk))
                })
            })
    };
    until("both disks are served", serves_both).await;

    let local = staged.directory.path().join("local");
    let short = "its log ends after 6 batches, and 8 were answered: 2 are missing";
    let lacks = |staged: &Staged| {
        let chain = recorded(staged, "dsk-more").chain;
        let live = chain.last().expect("a live layer").layer.clone();
        let (identity, _) = virtax_storage::identity::Identity::open(&local).expect("the store");
        identity
            .refuse_lacking(&"dsk-more".into(), &live.as_str().into(), short)
            .expect("written down");
    };
    let start = || {
        cluster::change::Change::StartMachine(cluster::StartMachine {
            machine: "mch-two".into(),
            on: String::new(),
        })
    };
    let names_the_one =
        |why: &str| why.contains("dsk-more") && why.contains(short) && !why.contains("dsk-mch-two");

    staged.stop_storage().await;
    lacks(&staged);
    staged.start_storage(false);
    staged.until_phase("mch-two", model::Phase::Stopped).await;
    let id = MachineId::from("mch-two");
    let why = crate::waiting::reason(&id, crate::waiting::Source::Lost);
    assert!(why.as_deref().is_some_and(names_the_one), "{why:?}");
    assert_eq!(recorded(&staged, "dsk-more").held, here(), "stopped");
    staged.propose(start()).await;
    until("the start says why it fails", || {
        worker_says("mch-two").is_some_and(|why| {
            why.contains("is not served by this worker's storage server") && names_the_one(&why)
        })
    })
    .await;
    staged
        .propose(cluster::change::Change::StopMachine(cluster::StopMachine {
            machine: "mch-two".into(),
            force: true,
            grace: 0,
        }))
        .await;
    staged.until_phase("mch-two", model::Phase::Stopped).await;
    until("the sound disk is let go", || held(&staged)[0].is_none()).await;
    tokio::time::sleep(Duration::from_secs(2)).await;
    assert_eq!(recorded(&staged, "dsk-more").held, here(), "after a stop");

    staged
        .propose(cluster::change::Change::RemoveMachine(
            cluster::RemoveMachine {
                machine: "mch-two".into(),
            },
        ))
        .await;
    until("both disks are let go", || held(&staged) == [None, None]).await;
    staged.down().await;
}

fn agreed(staged: &Staged) -> Arc<virtax_cluster::state::State> {
    staged.control.repository().agreed().1
}

fn disk_of(staged: &Staged, disk: &str) -> model::Disk {
    let agreed = agreed(staged);
    let disks = agreed.table::<virtax_cluster::state::Disks>();
    disks.get(&String::from(disk)).cloned().expect("the disk")
}

fn volume_of(staged: &Staged, disk: &str) -> cluster::Volume {
    let agreed = agreed(staged);
    let volumes = agreed.table::<virtax_cluster::state::Volumes>();
    volumes.get(&String::from(disk)).cloned().expect("the disk")
}

/// The layer that the writes to `disk` go to.
fn live_of(staged: &Staged, disk: &str) -> String {
    let chain = volume_of(staged, disk).chain;
    chain.last().expect("a live layer").layer.clone()
}

/// Whether the cluster knows `layer` whole, and whether the pool has some of
/// it.
fn known_of(staged: &Staged, layer: &str) -> (bool, bool) {
    let agreed = agreed(staged);
    let name = cluster::StoredLayerName {
        name: Some(cluster::stored_layer_name::Name::Disk(layer.into())),
    };
    let layers = agreed.table::<virtax_cluster::state::Layers>();
    let mut known = layers.in_order();
    let whole = known.any(|known| known.whole && known.layer.as_ref() == Some(&name));
    (whole, agreed.segments().has_layer(&name))
}

/// What the worker holds for `machine`, as its file says.
fn held_for(staged: &Staged, machine: &str) -> Option<serde_json::Value> {
    let bytes = std::fs::read(staged.directory.path().join("held.json")).ok()?;
    let held: serde_json::Value = serde_json::from_slice(&bytes).ok()?;
    held.get(machine).cloned()
}

/// Copies the disk of mch-source to dsk-copied.
fn a_copy() -> cluster::change::Change {
    cluster::change::Change::CopyDisk(cluster::CopyDisk {
        id: "dsk-copied".into(),
        made: None,
        disk: "dsk-mch-source".into(),
        described: None,
        live: "dsk-copied-live".into(),
        source_live: "dsk-copied-source-live".into(),
    })
}

fn removes(machine: &str) -> cluster::change::Change {
    cluster::change::Change::RemoveMachine(cluster::RemoveMachine {
        machine: machine.into(),
    })
}

fn removes_disk(disk: &str) -> cluster::change::Change {
    cluster::change::Change::RemoveDisk(cluster::RemoveDisk { disk: disk.into() })
}

/// A machine that boots from dsk-copied.
fn a_machine_on_the_copy() -> cluster::change::Change {
    cluster::change::Change::CreateMachine(cluster::CreateMachine {
        id: "mch-copied".into(),
        made: None,
        start: Some(model::Start {
            from: Some(model::start::From::Efi(model::FromEfi {
                architecture: None,
                disk: "dsk-copied".into(),
                size: Some(model::Size {
                    cpus: 1,
                    memory: SMALL,
                    most: None,
                }),
            })),
        }),
        described: None,
        devices: Vec::new(),
        on: String::new(),
    })
}

/// Gives mch-source the disk dsk-more besides its own.
async fn with_one_more(staged: &Staged) {
    staged.disk("dsk-more", SMALL).await;
    staged
        .propose(cluster::change::Change::PlugDevice(cluster::PlugDevice {
            machine: "mch-source".into(),
            device: Some(cluster::NewDevice {
                kind: Some(cluster::new_device::Kind::Block(model::BlockDevice {
                    name: "more".into(),
                    disk: "dsk-more".into(),
                    mount_at: None,
                })),
            }),
        }))
        .await;
    until("both disks are held here", || {
        held_for(staged, "mch-source").is_some_and(|held| {
            let volumes = held["volumes"].as_array().map(Vec::len);
            volumes == Some(2)
        })
    })
    .await;
}

/// Opens `disk` as a vmm does, lets `guest` use it with `uses`, and closes it.
async fn used<T>(
    staged: &Staged,
    disk: &str,
    guest: &mut Guest,
    uses: impl FnOnce(&mut Guest, &Session) -> T,
) -> T {
    let blocks = staged.directory.path().join("blocks.sock");
    let mut storage = virtax_storage::storage_client::StorageClient::new(
        virtax_program::unix_channel(blocks.clone()),
    );
    let attachment = storage
        .attach(virtax_storage::AttachRequest {
            volume: disk.to_owned(),
            r#as: "boot".to_owned(),
        })
        .await
        .expect("the disk is served")
        .into_inner()
        .attachment;
    let socket = virtax_storage::vhost_socket(&blocks, &disk.into());
    let done = tokio::task::block_in_place(|| {
        let session = guest.connect(&socket);
        let done = uses(guest, &session);
        guest.disconnect(session);
        done
    });
    let detached = virtax_storage::DetachRequest {
        volume: disk.to_owned(),
        attachment,
    };
    storage.detach(detached).await.expect("closed");
    done
}

/// A copy was made of a machine's disk just before the server crashed, so the
/// log beneath both was closed and nothing of it is in the pool yet. That log
/// lacks writes the machine had been told of. The machine is removed. Were
/// the disk let go then, the cluster would take that log for one that nothing
/// was written to: the copy would open without what was in it. The disk stays
/// here, the copy says why it does not become ready, and the removal ends:
/// another disk of the machine is let go. The disk can still be removed itself,
/// and then nothing of it stays.
#[tokio::test(flavor = "multi_thread")]
async fn a_copy_over_a_log_that_lacks_confirmed_writes_is_not_served_as_empty() {
    let mut staged = Staged::up(52).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-source", SMALL).await;
    with_one_more(&staged).await;
    let closed = live_of(&staged, "dsk-mch-source");

    staged.stop_storage().await;
    staged.propose(a_copy()).await;
    let local = staged.directory.path().join("local");
    let short = "its log ends after 6 batches, and 8 were answered: 2 are missing";
    let (identity, _) = virtax_storage::identity::Identity::open(&local).expect("the store");
    let live = live_of(&staged, "dsk-more");
    for (disk, layer) in [("dsk-mch-source", &closed), ("dsk-more", &live)] {
        identity
            .refuse_lacking(&disk.into(), &layer.as_str().into(), short)
            .expect("written down");
    }
    drop(identity);
    staged.start_storage(false);
    staged
        .until_phase("mch-source", model::Phase::Stopped)
        .await;
    let more = volume_of(&staged, "dsk-more");
    assert_eq!(more.held.as_deref(), Some("worker-0"), "stopped");

    staged.propose(removes("mch-source")).await;
    assert!(staged.placed("mch-source").is_none(), "removed");
    let asked = std::time::Instant::now();
    let only_the_disk = |held: &serde_json::Value| {
        held["volumes"] == serde_json::json!(["dsk-mch-source"])
            && held["regions"] == serde_json::json!([])
            && held["taps"] == serde_json::json!([])
    };
    until("the removal ends", || {
        held_for(&staged, "mch-source").is_none_or(|held| only_the_disk(&held))
    })
    .await;
    println!("the removal ended after {:?}", asked.elapsed());
    tokio::time::sleep(Duration::from_secs(1)).await;
    assert!(
        held_for(&staged, "mch-source").is_some_and(|held| only_the_disk(&held)),
        "the disk was let go. Its closed log is known as whole, and with places: {:?}. The copy: {:?}",
        known_of(&staged, &closed),
        disk_of(&staged, "dsk-copied")
    );
    until("the disk of an open log is let go as before", || {
        volume_of(&staged, "dsk-more").held.is_none()
    })
    .await;

    let copy_waits = |staged: &Staged, when: &str| {
        assert_eq!(known_of(staged, &closed), (false, false), "{when}");
        let copy = disk_of(staged, "dsk-copied");
        assert!(!copy.ready, "{when}: {copy:?}");
        let why = copy.waiting.expect("it says why");
        for part in ["dsk-mch-source", "worker-0", short] {
            assert!(why.contains(part), "{when}: {why}");
        }
        let source = volume_of(staged, "dsk-mch-source");
        assert_eq!(source.held.as_deref(), Some("worker-0"), "{when}");
        why
    };
    until("the copy says why it waits", || {
        disk_of(&staged, "dsk-copied").waiting.is_some()
    })
    .await;
    println!("the copy says: {}", copy_waits(&staged, "removed"));

    let passes = Arc::clone(&staged.passes.lock().unwrap());
    let before = (
        staged.between.drops.load(Ordering::SeqCst),
        passes.load(Ordering::SeqCst),
    );
    tokio::time::sleep(Duration::from_secs(30)).await;
    let drops = staged.between.drops.load(Ordering::SeqCst) - before.0;
    let made = passes.load(Ordering::SeqCst) - before.1;
    println!("in 30 s: {drops} drops asked, {made} passes of the worker");
    assert_eq!(drops, 0, "the disk is not asked for again and again");
    assert!(made <= 40, "the worker turns in a circle: {made} passes");
    copy_waits(&staged, "30 s later");

    let made = change(a_machine_on_the_copy());
    let (_, outcome) = staged
        .control
        .proposer()
        .propose(made)
        .await
        .expect("asked");
    match outcome {
        Some(virtax_cluster::apply::Outcome::Refused(refusal)) => {
            assert_eq!(
                refusal.detail_type, "virtax.machine.NotReady",
                "{refusal:?}"
            );
            println!("a machine on the copy: {}", refusal.reason);
        }
        other => panic!("a machine starts on the copy: {other:?}"),
    }
    staged.restart_worker().await;
    staged.restart_storage(false).await;
    tokio::time::sleep(Duration::from_secs(5)).await;
    copy_waits(&staged, "both programs started again");
    assert!(held_for(&staged, "mch-source").is_some_and(|held| only_the_disk(&held)));

    staged.propose(removes_disk("dsk-mch-source")).await;
    until("the worker has nothing of it", || {
        held_for(&staged, "mch-source").is_none()
    })
    .await;
    // The copy still stands on that log: it is not taken for empty now either.
    tokio::time::sleep(Duration::from_secs(5)).await;
    assert_eq!(known_of(&staged, &closed), (false, false));
    let copy = disk_of(&staged, "dsk-copied");
    assert!(!copy.ready && copy.waiting.is_some(), "{copy:?}");
    assert!(local.join("layers").join(&closed).exists());
    staged.propose(removes_disk("dsk-copied")).await;
    // The worker looks once a minute at what is kept here, and has a layer
    // forgotten that the cluster lacks at two looks, if it went on meanwhile.
    staged.restart_storage(false).await;
    tokio::time::sleep(Duration::from_secs(5)).await;
    staged.disk("dsk-later", SMALL).await;
    let minutes = Duration::from_secs(180);
    until_within(minutes, "its log is gone from the drive", || {
        !local.join("layers").join(&closed).exists()
    })
    .await;
    until("it is on no list", || {
        let kept = std::fs::read_to_string(local.join("store")).expect("the store's file");
        !kept.contains(&closed) && !kept.contains("dsk-mch-source")
    })
    .await;
    staged.down().await;
}

/// The disk stays here too when the pool has a part of its closed log. A place
/// the cluster has of it can be on its way back, and says nothing of what will
/// be there when the disk is let go.
#[tokio::test(flavor = "multi_thread")]
async fn a_disk_whose_closed_log_is_in_the_pool_in_part_stays_here_when_its_machine_is_removed() {
    room_for_the_pool();
    let mut staged = Staged::up(55).await;
    until("the new store is known", || !store_of(&staged).0).await;
    staged.machine("mch-source", SMALL).await;
    let closed = live_of(&staged, "dsk-mch-source");
    let mut guest = Guest::new();
    used(&staged, "dsk-mch-source", &mut guest, |guest, session| {
        guest.write_on(session, 16);
        guest.drain(session);
    })
    .await;
    until("the pool has some of it", || known_of(&staged, &closed).1).await;
    with_one_more(&staged).await;

    staged.stop_storage().await;
    staged.propose(a_copy()).await;
    let local = staged.directory.path().join("local");
    let short = "its log ends after 6 batches, and 8 were answered: 2 are missing";
    let (identity, _) = virtax_storage::identity::Identity::open(&local).expect("the store");
    let live = live_of(&staged, "dsk-more");
    for (disk, layer) in [("dsk-mch-source", &closed), ("dsk-more", &live)] {
        identity
            .refuse_lacking(&disk.into(), &layer.as_str().into(), short)
            .expect("written down");
    }
    drop(identity);
    staged.start_storage(false);
    staged
        .until_phase("mch-source", model::Phase::Stopped)
        .await;
    assert_eq!(known_of(&staged, &closed), (false, true), "in part");
    let held = |disk: &str| volume_of(&staged, disk).held;
    let here = || Some(String::from("worker-0"));
    assert_eq!([held("dsk-mch-source"), held("dsk-more")], [here(), here()]);
    staged.propose(removes("mch-source")).await;
    until("the other disk is let go", || held("dsk-more").is_none()).await;
    until("only this one is left of the removal", || {
        held_for(&staged, "mch-source")
            .is_none_or(|held| held["volumes"] == serde_json::json!(["dsk-mch-source"]))
    })
    .await;
    tokio::time::sleep(Duration::from_secs(5)).await;
    assert_eq!(held("dsk-mch-source"), here(), "it was let go");
    assert!(held_for(&staged, "mch-source").is_some());
    let copy = disk_of(&staged, "dsk-copied");
    let why = copy.waiting.expect("it says why");
    assert!(!copy.ready && why.contains(short), "{why}");
    staged.down().await;
}

/// The same steps with a disk whose log lacks nothing: `writes` are answered,
/// the server ends, and the log beneath the disk and its copy is closed here
/// alone. The machine is removed. Its disk is let go, and the copy has what
/// was written.
async fn a_copy_over_a_sound_log(place: u8, writes: u64) {
    let mut staged = Staged::up(place).await;
    until("the new store is known", || !store_of(&staged).0).await;
    // So that nothing of it is in the pool by the stop alone.
    let config = staged.directory.path().join("storage.toml");
    let says = std::fs::read_to_string(&config).expect("read");
    let pushes = "push_before_stop_seconds = 1";
    assert!(says.contains(pushes));
    std::fs::write(
        &config,
        says.replace(pushes, "push_before_stop_seconds = 0"),
    )
    .expect("written");
    staged.restart_storage(false).await;
    staged.machine("mch-source", SMALL).await;
    let closed = live_of(&staged, "dsk-mch-source");
    let mut guest = Guest::new();
    staged.between.no_places.store(true, Ordering::SeqCst);
    if writes > 0 {
        used(&staged, "dsk-mch-source", &mut guest, |guest, session| {
            guest.write_on(session, writes);
            guest.drain(session);
        })
        .await;
        assert_eq!((guest.answered, guest.failed.len()), (writes, 0));
    }

    staged.stop_storage().await;
    staged.propose(a_copy()).await;
    staged
        .propose(cluster::change::Change::StopMachine(cluster::StopMachine {
            machine: "mch-source".into(),
            force: true,
            grace: 0,
        }))
        .await;
    assert_eq!(known_of(&staged, &closed), (false, false), "only here");
    assert!(!disk_of(&staged, "dsk-copied").ready);
    staged.between.no_places.store(false, Ordering::SeqCst);
    let began = std::time::Instant::now();
    staged.start_storage(false);
    staged
        .until_phase("mch-source", model::Phase::Stopped)
        .await;
    staged.propose(removes("mch-source")).await;
    until("the copy is ready", || disk_of(&staged, "dsk-copied").ready).await;
    println!(
        "{writes} writes: the copy is ready after {:?}",
        began.elapsed()
    );
    until("the disk is let go", || {
        volume_of(&staged, "dsk-mch-source").held.is_none()
    })
    .await;
    println!(
        "{writes} writes: the disk is let go after {:?}",
        began.elapsed()
    );
    assert!(known_of(&staged, &closed).0, "whole");
    assert_eq!(disk_of(&staged, "dsk-copied").waiting, None);

    staged.propose(a_machine_on_the_copy()).await;
    staged
        .until_phase("mch-copied", model::Phase::Running)
        .await;
    let wrong = used(&staged, "dsk-copied", &mut guest, |guest, session| {
        guest.read_back(session)
    })
    .await;
    assert_eq!((wrong, guest.failed.len()), (Vec::new(), 0));
    staged.down().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_copy_over_a_sound_log_has_what_was_written_when_the_machine_is_removed() {
    room_for_the_pool();
    a_copy_over_a_sound_log(53, 16).await;
}

/// Of a closed log that no write was answered in nothing is missing: the disk
/// is let go, and the copy is ready.
#[tokio::test(flavor = "multi_thread")]
async fn a_copy_over_a_log_never_written_is_ready_when_the_machine_is_removed() {
    a_copy_over_a_sound_log(54, 0).await;
}
