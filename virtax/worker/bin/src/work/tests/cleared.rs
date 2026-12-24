//! What is kept of a machine goes once the machine is over, and stays for as
//! long as it may come back (`super::clearing`).

use virtax_vmm::keep::record::Record as Kept;
use virtax_vmm::proto::kept::Order;

use super::raised::{Host, NOW, soon};
use super::*;
use crate::work::raised::Record;

/// The folder in which `machine` is kept.
fn folder(host: &Host, machine: &str) -> PathBuf {
    host.directory.path().join("keep").join(machine)
}

/// Keeps something of `machine` in the folder `at`, as a vmm that was killed
/// leaves it.
fn keep_at(host: &Host, at: &str, machine: &str) -> PathBuf {
    let folder = folder(host, at);
    std::fs::create_dir_all(&folder).unwrap();
    let order = Order {
        prepare: Some(vmm::PrepareRequest {
            machine: Some(machine::Machine {
                id: machine.into(),
                ..Default::default()
            }),
            ..Default::default()
        }),
        ..Default::default()
    };
    let mut kept = Kept::create(&folder.join("order"), 64 << 10).unwrap();
    assert!(kept.put(&order.encode_to_vec()));
    std::fs::write(folder.join("memory"), "its memory").unwrap();
    folder
}

fn keep(host: &Host, machine: &str) -> PathBuf {
    keep_at(host, machine, machine)
}

/// The file of a machine that whoever brings it back has said nothing of yet.
fn comes(host: &Host, machine: &str) -> (PathBuf, Record) {
    let record = Record {
        machine: machine.into(),
        ..host.record()
    };
    let file = host.folder().join(format!("{machine}.json"));
    std::fs::write(&file, serde_json::to_vec(&record).unwrap()).unwrap();
    (file, record)
}

/// A machine that did not come back is told of, and what is kept of it stays,
/// until a person stops it or takes it out of the cluster. What the machines
/// share stays.
#[tokio::test]
async fn what_is_kept_of_a_machine_that_did_not_come_back_goes_with_it() {
    for removed in [false, true] {
        let host = Host::new(&format!("kept-and-over-{removed}")).await;
        let folder = keep(&host, &host.machine.0);
        let shared = host.directory.path().join("keep/.assets");
        std::fs::create_dir(&shared).unwrap();
        host.write(&host.refused("a page is missing"));
        host.lose_the_vmms();
        let working = host.work(NOW);
        host.is_told(&["a page is missing"]).await;
        working.passes(10, &host).await;
        assert!(folder.exists(), "{removed}: it is not over yet");
        match removed {
            true => host
                .local
                .change(|state| drop(state.machines.remove(&host.machine)))
                .unwrap(),
            false => host.stop().await,
        }
        soon("nothing is kept of it", || !folder.exists()).await;
        assert!(shared.exists());
        working.end().await;
        host.end();
    }
}

/// A vmm that has a machine takes away itself what is kept of it. The machine
/// that runs here stays, and one that the cluster does not have goes.
#[tokio::test]
async fn what_a_vmm_holds_stays_kept() {
    let host = Host::new("kept-and-held").await;
    let (own, held, free) = (
        keep(&host, &host.machine.0),
        keep(&host, "held"),
        keep(&host, "free"),
    );
    let vmm = std::fs::File::open(&held).unwrap();
    vmm.try_lock().unwrap();
    let working = host.work(NOW);
    soon("one without a vmm goes", || !free.exists()).await;
    working.passes(10, &host).await;
    assert!(held.join("order").exists() && held.join("memory").exists());
    drop(vmm);
    soon("it goes too", || !held.exists()).await;
    assert!(own.exists() && host.starts() == 1);
    working.end().await;
    host.end();
}

/// Nothing is taken away under a vmm that this worker ends just now, or gives
/// a machine to: its end takes that away, or it is to be kept there.
#[tokio::test]
async fn nothing_kept_goes_while_the_worker_is_at_work_on_the_machine() {
    let host = Host::new("kept-and-ended").await;
    let folder = keep(&host, &host.machine.0);
    let working = host.work(NOW);
    working.passes(3, &host).await;
    *host.processes.ends.lock().unwrap() = Ends::Waits;
    host.local
        .change(|state| drop(state.machines.remove(&host.machine)))
        .unwrap();
    working.passes(20, &host).await;
    assert_eq!(host.processes.count(), 1, "its vmm is there still");
    assert!(folder.exists());
    *host.processes.ends.lock().unwrap() = Ends::Well;
    soon("nothing is kept of it", || !folder.exists()).await;
    assert_eq!(host.processes.count(), 0);
    working.end().await;
    host.end();
}

/// Until the worker's view follows the cluster a machine that it lacks may be
/// this server's. Its folder is not even held: whoever starts a vmm for it
/// could not keep it there meanwhile.
#[tokio::test]
async fn nothing_kept_goes_by_an_older_view() {
    let host = Host::new("kept-in-an-older-view").await;
    let other = keep(&host, "not-in-the-view");
    host.local.behind(true);
    let working = host.work(NOW);
    working.passes(10, &host).await;
    assert!(other.exists());
    let left = |id: &str| working.shared.clearing.left(&id.into());
    assert!(!left("not-in-the-view"));
    host.local.behind(false);
    soon("it goes", || !other.exists()).await;
    working.end().await;
    host.end();
}

/// Who brings the machines back may need what is kept of any of them until it
/// said of each how that ended.
#[tokio::test]
async fn nothing_kept_goes_before_it_is_said_of_each_whether_it_came() {
    let host = Host::new("kept-and-not-each-is-said").await;
    let other = keep(&host, "without-a-file");
    let (file, record) = comes(&host, "to-come");
    let working = host.work(NOW);
    working.passes(10, &host).await;
    assert!(other.exists());
    let said = Record {
        why: Some("a page is missing".into()),
        ..record
    };
    std::fs::write(&file, serde_json::to_vec(&said).unwrap()).unwrap();
    soon("it goes", || !other.exists()).await;
    working.end().await;
    host.end();
}

/// Without the folder of the files it is not known which machines may come.
#[tokio::test]
async fn nothing_kept_goes_while_the_files_do_not_read() {
    let host = Host::new("kept-and-no-files").await;
    let other = keep(&host, "of-no-machine");
    std::fs::remove_dir(host.folder()).unwrap();
    let working = host.work(NOW);
    working.passes(10, &host).await;
    assert!(other.exists());
    std::fs::create_dir(host.folder()).unwrap();
    soon("it goes", || !other.exists()).await;
    working.end().await;
    host.end();
}

/// Of the machine whose file does not read it is not known whether it may come,
/// so what is kept of it stays. What is kept of the others goes.
#[tokio::test]
async fn a_file_that_does_not_read_holds_the_folder_of_its_own_machine() {
    let host = Host::new("kept-and-one-unread").await;
    let (own, other) = (keep(&host, "unread"), keep(&host, "over"));
    let file = host.folder().join("unread.json");
    std::fs::write(&file, "{").unwrap();
    let working = host.work(NOW);
    soon("the other one goes", || !other.exists()).await;
    working.passes(10, &host).await;
    assert!(own.join("order").exists() && own.join("memory").exists());
    std::fs::remove_file(&file).unwrap();
    soon("it goes too", || !own.exists()).await;
    working.end().await;
    host.end();
}

/// A folder is named after its machine. Where the order in it names another
/// one it is not known whose that is, and it stays.
#[tokio::test]
async fn a_folder_with_another_machine_in_it_stays() {
    let host = Host::new("kept-in-another-ones").await;
    let (wrong, free) = (
        keep_at(&host, "named-so", "another"),
        keep(&host, "right-one"),
    );
    // One whose vmm was killed before it wrote whose it is.
    let none = folder(&host, "without-an-order");
    std::fs::create_dir(&none).unwrap();
    std::fs::write(none.join("memory"), "of a machine not made").unwrap();
    let working = host.work(NOW);
    soon("the others go", || !free.exists() && !none.exists()).await;
    working.passes(10, &host).await;
    assert!(wrong.join("order").exists() && wrong.join("memory").exists());
    working.end().await;
    host.end();
}

/// The folders are taken away one after the other, off the passes. Each time
/// the cluster is asked again, and whether the machine has a file: it may be
/// wanted by then. The worker makes no pass here, so nothing else changes.
#[tokio::test]
async fn whether_a_machine_is_over_is_asked_as_its_folder_is_held() {
    let host = Host::new("kept-and-asked-again").await;
    let working = host.work(NOW);
    let shared = working.shared.clone();
    let is_over = || shared.may_be_cleared(&host.machine);
    let kept = keep(&host, &host.machine.0);
    let folders = [(host.machine.clone(), kept.clone())].into();
    shared.clear(&folders);
    assert!(kept.exists(), "it runs");
    host.stop().await;
    working.end().await;
    assert!(is_over(), "it was stopped");

    for name in ["json", "taking"] {
        let file = host.folder().join(format!("{}.{name}", host.machine));
        std::fs::write(&file, "").unwrap();
        assert!(!is_over(), "{name}: it has a file");
        std::fs::remove_file(&file).unwrap();
        assert!(is_over());
    }

    let is = |on: &str, phase, wanted, moving: Option<&str>| {
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                (machine.phase, machine.wanted) = (phase, wanted);
                machine.on = Some(on.into());
                machine.moving = moving.map(Into::into);
            })
            .unwrap();
        is_over()
    };
    use Phase::{Hibernated, Running, Stopped};
    assert!(!is("worker-0", Running, Running, None), "it runs here");
    assert!(!is("worker-0", Running, Stopped, None), "it still does");
    assert!(!is("worker-0", Stopped, Running, None), "it is started");
    assert!(is("worker-0", Hibernated, Hibernated, None), "it rests");
    assert!(is("worker-1", Running, Running, None), "it is elsewhere");
    let here = Some("worker-0");
    assert!(!is("worker-1", Running, Running, here), "and comes here");
    host.end();
}

/// A machine that is started while what was kept of it is taken away waits
/// for that: its vmm could not keep it there.
#[tokio::test]
async fn a_start_waits_until_what_was_kept_is_away() {
    let host = Host::new("cleared-and-started").await;
    let working = host.work(NOW);
    host.stop().await;
    let clearing = working.shared.clearing.clone();
    clearing.begins(&host.machine);
    host.wants(Phase::Running).await;
    working.passes(10, &host).await;
    assert_eq!(host.starts(), 1);
    clearing.ends(&host.machine);
    soon("it is started", || host.starts() == 2).await;
    working.end().await;
    host.end();
}
