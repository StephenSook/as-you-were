//! The host module names its memory regions one after another, and from the
//! beginning again once it began anew, as after a restart of the host. A name
//! in a machine's record can then be another machine's memory.

use super::raised::{BEFORE, Host, NOW, Working, soon};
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

/// Three machines are started again at once after the module began anew, so
/// that each name is given anew while the others' records may still have it.
/// In every order in which the steps of the three starts can follow one
/// another, each has the region it was given alone in the end.
#[test]
fn starts_in_any_order_leave_each_machine_the_region_it_was_given() {
    #[derive(Clone, Default)]
    struct At {
        held: crate::work::Held,
        listed: Listed,
        steps: [usize; 3],
        asked: [Listed; 3],
        made: [Option<HeldRegion>; 3],
    }
    let ids = ["a", "b", "c"].map(MachineId::from);
    let region = |name: usize, id: &MachineId, since: usize| HeldRegion {
        name: RegionName::from(format!("region-{name}")),
        at: 0,
        size: MIB,
        under: Vec::new(),
        own: MemoryLayerName::from(format!("{id}.{since:x}")),
        unsure: false,
    };
    let mut first = At::default();
    for (at, id) in ids.iter().enumerate() {
        let machine = first.held.0.entry(id.clone()).or_default();
        machine.regions.push(region(at + 1, id, 1));
    }
    let (mut open, mut ends) = (vec![first], 0);
    while let Some(at) = open.pop() {
        let next = (0..3).filter(|who| at.steps[*who] < 4);
        for who in next {
            let (mut at, id) = (at.clone(), &ids[who]);
            match at.steps[who] {
                0 => at.asked[who] = at.listed.clone(),
                1 => at.held.drop_gone(id, &at.asked[who]),
                2 => {
                    let made = region(at.listed.len() + 1, id, 2);
                    at.listed.insert(made.name.clone(), made.own.clone());
                    at.made[who] = Some(made);
                }
                _ => {
                    let made = at.made[who].clone().unwrap();
                    at.held.named_anew(&made.name, id);
                    at.held.0.get_mut(id).unwrap().regions.push(made);
                }
            }
            at.steps[who] += 1;
            open.push(at);
        }
        if at.steps == [4; 3] {
            ends += 1;
            for (id, made) in ids.iter().zip(&at.made) {
                assert_eq!(at.held.0[id].regions, [made.clone().unwrap()]);
            }
        }
    }
    assert_eq!(ends, 34650, "every order was looked at");
}

/// What a record can say of a machine's memory from before the module began
/// anew, beside the region that the machine runs on.
#[derive(Debug, Clone, Copy)]
enum Stale {
    /// The region as it was then, whose name another machine has now.
    AsItWas,
    /// The same, taken up under that name with the other one's own layer.
    TakenUp,
    /// The region as it was then, whose name none has.
    Gone,
}

/// Three machines are started again in `order` after their host restarted, each
/// given the name that the module comes to next. Then the host's Linux ends,
/// and all three go on: each is taken back with the memory it runs on. So it
/// is too where the worker's record has what is `stale` as well, and where a
/// worker was started once more `between`, while the three ran.
async fn three_come_back(order: [usize; 3], stale: Option<Stale>, between: bool) {
    let case = format!("{order:?}-{stale:?}-{between}").replace([' ', ',', '[', ']'], "");
    let ids = [0, 1, 2].map(|at| format!("name-three-{case}-{at}"));
    let host = Host::new(&ids[0]).await;
    let working = host.work(BEFORE);
    host.create(&ids[1], "10.64.0.4").await;
    host.create(&ids[2], "10.64.0.5").await;
    let had = ids.each_ref().map(|id| recorded(&working, id));
    working.end().await;
    assert_eq!(host.starts(), 3);

    restart(&host);
    let root = |id: &String| format!("{id}.root");
    host.here.lock().unwrap().warming_slowly = ids.iter().map(root).collect();
    let working = host.work_with(Some(host.records(NOW, true)), &host.local);
    for (before, at) in order.into_iter().enumerate() {
        let root = root(&ids[at]);
        host.here.lock().unwrap().warming_slowly.remove(&root);
        soon("the next one is started", || host.starts() == 4 + before).await;
        let name = format!("region-{}", before + 1);
        soon("its region is the next", || {
            let regions = recorded(&working, &ids[at]);
            regions.len() == 1 && regions[0].name.0 == name
        })
        .await;
    }
    for id in &ids {
        want(&host.local, phase_of(id, Phase::Running)).await;
    }
    soon("the worker knows the vmm of each", || {
        let sockets = working.sockets.read().unwrap();
        let known = |id: &String| sockets.contains_key(&MachineId::from(id.as_str()));
        ids.iter().all(known)
    })
    .await;
    let its = ids.each_ref().map(|id| recorded(&working, id));
    let sockets = ids.each_ref().map(|id| vmm_of(&working, id));
    if let Some(stale) = stale {
        let listed = listed(&host);
        for (id, (had, its)) in ids.iter().zip(had.iter().zip(&its)) {
            let mut old = had[0].clone();
            match stale {
                Stale::AsItWas => {}
                Stale::TakenUp => {
                    let now = listed[&old.name].clone();
                    old.under.push(std::mem::replace(&mut old.own, now));
                }
                Stale::Gone => old.name = format!("{}-of-before", old.name).into(),
            }
            assert_ne!(old.name, its[0].name, "the order gives it another name");
            record(&working, id, &[old, its[0].clone()]);
        }
        working.shared.keep_held(durable::Keeping::Synced);
    }
    working.end().await;
    let are_as_they_run = |working: &Working| {
        assert_eq!((host.starts(), host.processes.count()), (6, 3));
        for ((id, its), socket) in ids.iter().zip(&its).zip(&sockets) {
            assert_eq!(recorded(working, id), *its);
            assert_eq!(vmm_of(working, id), *socket);
        }
    };
    if between {
        let working = host.work(NOW);
        working.passes(3, &host).await;
        are_as_they_run(&working);
        working.end().await;
    }

    let file = |id: &String| host.folder().join(format!("{id}.json"));
    for (id, socket) in ids.iter().zip(&sockets) {
        let comes = Record {
            machine: id.clone(),
            from: NOW.into(),
            boot: LATER.into(),
            socket: Some(socket.clone()),
            ..host.record()
        };
        std::fs::write(file(id), serde_json::to_vec(&comes).unwrap()).unwrap();
    }
    let working = host.work(LATER);
    soon("all three are this worker's again", || {
        ids.iter().all(|id| !file(id).exists())
    })
    .await;
    working.passes(3, &host).await;
    are_as_they_run(&working);
    working.end().await;
    host.end();
}

/// However the starts after a restart of the host follow one another.
#[tokio::test]
async fn machines_that_were_started_again_in_any_order_are_all_taken_back() {
    for order in [
        [0, 1, 2],
        [0, 2, 1],
        [1, 0, 2],
        [1, 2, 0],
        [2, 0, 1],
        [2, 1, 0],
    ] {
        three_come_back(order, None, false).await;
    }
}

/// Also by a record that was written before the names were looked after.
#[tokio::test]
async fn machines_whose_record_has_an_old_name_too_are_all_taken_back() {
    for stale in [Stale::AsItWas, Stale::TakenUp, Stale::Gone] {
        for between in [false, true] {
            three_come_back([1, 2, 0], Some(stale), between).await;
        }
    }
}

/// A point of a machine, and what is kept of one that hibernates, is of its own
/// memory alone, also where the worker's record has the name of a region that
/// is another machine's: that one stays as it was.
#[tokio::test]
async fn what_is_kept_of_a_machine_is_its_own_memory_alone() {
    for hibernates in [false, true] {
        let (first, second) = (
            format!("name-kept-1-{hibernates}"),
            format!("name-kept-2-{hibernates}"),
        );
        let host = Host::new(&first).await;
        host.write(&host.record());
        let working = host.work(NOW);
        soon("it is this worker's", || !host.file().exists()).await;
        host.create(&second, "10.64.0.4").await;
        let (had, its) = (recorded(&working, &first), recorded(&working, &second));
        let as_the_others = HeldRegion {
            name: its[0].name.clone(),
            ..had[0].clone()
        };
        record(&working, &first, &[as_the_others, had[0].clone()]);
        let point = if hibernates {
            host.wants(Phase::Hibernated).await;
            want(&host.local, phase_of(&first, Phase::Hibernated)).await;
            super::machines::hibernation_of(&host.local, &first)
        } else {
            let (machine, point) = (host.machine.clone(), PointId::from("of-its-own"));
            let of = point.clone();
            want(&host.local, Want::Capture { machine, point: of }).await;
            let of = point.clone();
            want(&host.local, until(Awaited::Ready { point: of })).await;
            point
        };
        let state = host.local.state();
        let kept: Vec<_> = state.points[&point].memory().cloned().collect();
        assert_eq!(kept, [had[0].own.clone()], "its own memory as it was");
        assert_eq!(listed(&host)[&its[0].name], its[0].own, "as it was");
        assert_eq!(recorded(&working, &second), its);
        working.end().await;
        host.end();
    }
}

/// Nothing is read of a machine whose record has the name of another machine's
/// region alone: it is said to have no memory here, and not to have an empty
/// one, which would be kept or sent as the whole of it.
#[tokio::test]
async fn a_machine_with_no_memory_of_its_own_is_not_read_as_an_empty_one() {
    let (first, second) = ("name-none-1", "name-none-2");
    let host = Host::new(first).await;
    host.write(&host.record());
    let working = host.work(NOW);
    soon("it is this worker's", || !host.file().exists()).await;
    host.create(second, "10.64.0.4").await;
    let its = recorded(&working, second);
    record(&working, first, &its);
    let read = working.shared.with_its_own(&host.machine).await;
    let why = read
        .map(|held| held.regions)
        .expect_err("nothing is its own");
    assert_eq!(why.to_string(), "it has no memory on this worker");
    assert_eq!(recorded(&working, first), []);
    assert_eq!(recorded(&working, second), its);
    working.end().await;
    host.end();
}
