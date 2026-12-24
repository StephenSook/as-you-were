//! The host module names its memory regions one after another, and from the
//! beginning again once it began anew, as after a restart of the host. A name
//! in a machine's record can then be another machine's memory.

use super::raised::{Host, NOW, Working, soon};
use super::*;
use crate::work::raised::Record;

const LATER: &str = "44444444-4444-4444-8444-444444444444";

/// The host started again in the ordinary way: no vmm is left, the storage
/// server has no disk open, and the module began anew.
fn restart(host: &Host) {
    host.lose_the_vmms();
    host.here.lock().unwrap().warmed.clear();
    *host.memory.0.lock().unwrap() = Module::default();
}

/// The memory regions that the worker's record has for `id`.
fn recorded(working: &Working, id: &str) -> Vec<HeldRegion> {
    let held = lock(&working.shared.held);
    let machine = held.0.get(&MachineId::from(id));
    machine.map_or_else(Vec::new, |machine| machine.regions.clone())
}

/// Has the module let no region go from now on but the first `goes`, as it does
/// with memory that a machine runs on.
fn runs_on_the_rest(host: &Host, goes: usize) {
    let asked = std::sync::atomic::AtomicUsize::new(0);
    let next = move || asked.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
    host.memory.0.lock().unwrap().in_use = Some(Arc::new(move || next() >= goes));
}

/// Has the worker's record be as one written before names were looked after:
/// `id` has `regions`.
fn record(working: &Working, id: &str, regions: &[HeldRegion]) {
    let mut held = lock(&working.shared.held);
    held.0.get_mut(&MachineId::from(id)).unwrap().regions = regions.to_vec();
}

/// The regions the module has, each with its own layer.
fn listed(host: &Host) -> BTreeMap<RegionName, MemoryLayerName> {
    let module = host.memory.0.lock().unwrap();
    let regions = module.regions.iter();
    regions
        .map(|(name, (_, own))| (name.clone(), own.clone()))
        .collect()
}

fn vmm_of(working: &Working, id: &str) -> PathBuf {
    working.sockets.read().unwrap()[&MachineId::from(id)].clone()
}

/// One machine stands still after a restart of its host, another is made, and
/// the module gives it the region name that the record has for the one that
/// stands still. The host's Linux ends once more, and the second machine goes
/// on: it is taken back with its own memory, also by a worker that finds the
/// name in both records, and stays as it is when the first one is stopped. That
/// stop ends: it does not wait for the memory that the second one runs on.
#[tokio::test]
async fn a_region_that_got_the_name_of_another_machines_is_that_ones_alone() {
    for both in [false, true] {
        let (first, second) = (format!("name-1-{both}"), format!("name-2-{both}"));
        let host = Host::new(&first).await;
        let had = {
            let bytes = std::fs::read(host.directory.path().join("held.json")).unwrap();
            let held: crate::work::Held = serde_json::from_slice(&bytes).unwrap();
            held.0[&host.machine].regions.clone()
        };
        host.local.label_strict(&host.machine, true);
        restart(&host);
        let working = host.work(NOW);
        host.is_told(&["recovery=strict"]).await;
        host.create(&second, "10.64.0.4").await;
        let its = recorded(&working, &second);
        assert_eq!(its[0].name, had[0].name, "the module began anew");
        assert_eq!(recorded(&working, &first).len(), 0, "it is another's now");
        if both {
            record(&working, &first, &had);
            working.shared.keep_held(durable::Keeping::Synced);
        }
        let socket = vmm_of(&working, &second);
        working.end().await;

        let file = host.folder().join(format!("{second}.json"));
        let comes = Record {
            machine: second.clone(),
            from: NOW.into(),
            boot: LATER.into(),
            socket: Some(socket.clone()),
            ..host.record()
        };
        std::fs::write(&file, serde_json::to_vec(&comes).unwrap()).unwrap();
        let working = host.work(LATER);
        soon("the second one is this worker's again", || !file.exists()).await;
        working.passes(3, &host).await;
        assert_eq!((host.starts(), host.processes.count()), (2, 1));
        assert_eq!(vmm_of(&working, &second), socket);
        assert_eq!(recorded(&working, &second), its);
        assert_eq!(recorded(&working, &first).len(), 0);

        runs_on_the_rest(&host, 0);
        host.stop().await;
        working.passes(3, &host).await;
        host.memory.0.lock().unwrap().in_use = None;
        assert_eq!(listed(&host)[&its[0].name], its[0].own);
        assert_eq!((host.starts(), host.processes.count()), (2, 1));
        host.wants(Phase::Running).await;
        soon("the first one starts from its disks", || host.starts() == 3).await;
        working.passes(3, &host).await;
        assert_ne!(recorded(&working, &first)[0].name, its[0].name);
        assert_eq!(recorded(&working, &second), its);
        working.end().await;
        host.end();
    }
}

/// The same in a server without the files: its host started again, the machine
/// whose region had the name before starts second, and its record may have the
/// name still. A stop of it ends, and leaves the other's memory alone.
#[tokio::test]
async fn a_start_takes_no_region_for_its_own_that_is_another_machines() {
    let (first, second) = ("name-late-1", "name-late-2");
    let host = Host::new(first).await;
    let working = host.work_with(None, &host.local);
    host.create(second, "10.64.0.4").await;
    let had = recorded(&working, first);
    working.end().await;
    restart(&host);
    let root = format!("{first}.root");
    host.here
        .lock()
        .unwrap()
        .warming_slowly
        .insert(root.clone());
    let working = host.work_with(None, &host.local);
    soon("the second one runs", || host.processes.count() == 1).await;
    let its = recorded(&working, second);
    assert_eq!(its[0].name, had[0].name, "the module began anew");
    record(&working, first, &had);
    host.here.lock().unwrap().warming_slowly.remove(&root);
    working.passes(1, &host).await;
    soon("the first one runs", || host.processes.count() == 2).await;
    working.passes(3, &host).await;
    let mine = recorded(&working, first);
    assert_eq!(mine.len(), 1, "it has the region it was given alone");
    assert_ne!(mine[0].name, its[0].name);
    assert_eq!(recorded(&working, second), its);
    runs_on_the_rest(&host, 1);
    host.stop().await;
    assert_eq!(
        listed(&host),
        [(its[0].name.clone(), its[0].own.clone())].into()
    );
    working.end().await;
    host.end();
}

/// A stop gives up the regions of the machine that was stopped alone. One that
/// the module has for another machine by now stays, though the record has its
/// name, and the stop does not wait for it; and while the module does not say
/// whose its regions are, none goes.
#[tokio::test]
async fn a_stop_gives_up_no_region_of_another_machine() {
    let (first, second) = ("name-stop-1", "name-stop-2");
    let host = Host::new(first).await;
    host.write(&host.record());
    let working = host.work(NOW);
    soon("it is this worker's", || !host.file().exists()).await;
    host.create(second, "10.64.0.4").await;
    let (had, its) = (recorded(&working, first), recorded(&working, second));
    let as_the_others = HeldRegion {
        name: its[0].name.clone(),
        ..had[0].clone()
    };
    record(&working, first, &[had[0].clone(), as_the_others]);
    host.memory.0.lock().unwrap().listing = Listing::Fails;
    host.wants(Phase::Stopped).await;
    soon("its vmm is ended", || host.processes.count() == 1).await;
    working.passes(3, &host).await;
    let before: Vec<RegionName> = listed(&host).into_keys().collect();
    assert_eq!(before, [had[0].name.clone(), its[0].name.clone()]);
    runs_on_the_rest(&host, 1);
    host.memory.0.lock().unwrap().listing = Listing::Lists;
    host.stop().await;
    soon("its own region goes", || listed(&host).len() == 1).await;
    working.passes(3, &host).await;
    assert_eq!(listed(&host)[&its[0].name], its[0].own);
    assert_eq!((host.starts(), host.processes.count()), (2, 1));
    working.end().await;
    host.end();
}
