//! A worker started again while the vmm of a machine needs longer to say which
//! machine it has than the worker waits for that, as on a host that is busy
//! after a crash. The machine runs, and writes its disk all along.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::Instant;

use super::*;

const MACHINE: &str = "vm-late";
const DISK_OF_IT: &str = "dsk-vm-late";
/// How long the vmm needs for each answer, and for how long that goes on.
const TAKES: Duration = Duration::from_secs(3);
const LATE_FOR: Duration = Duration::from_secs(15);

/// What the guest saw of its disk, and what the cluster has of it.
#[derive(Debug)]
struct Saw {
    /// How often the storage server ended the link. The guest's vmm joins the
    /// disk to it again each time, as virtax's does.
    links_ended: usize,
    /// The longest that it went without an answer, all its requests handed
    /// over.
    longest: Duration,
    answered: u64,
    failed: Vec<(Option<u64>, u8)>,
    /// The blocks that do not hold what was written last.
    wrong: Vec<(u64, u64, u64)>,
    /// The worker that the cluster says holds the disk, once the vmm answers.
    held_by: Option<String>,
}

/// Writes `volume` until `end`, reads it back, and says what it saw.
fn write_on(serves: &Serves, volume: &str, end: &AtomicBool, answered: &AtomicU64) -> Saw {
    let runtime = tokio::runtime::Handle::current();
    let socket = virtax_storage::vhost_socket(&serves.blocks, &volume.into());
    let mut guest = Guest::new();
    let mut number = attach(&runtime, serves, volume);
    let mut session = guest.connect(&socket);
    let (began, mut at) = (Instant::now(), Instant::now());
    let (mut links_ended, mut longest) = (0, Duration::ZERO);
    while !end.load(Ordering::SeqCst) {
        let allowed = u64::try_from(began.elapsed().as_millis()).unwrap() * WRITES_PER_SECOND;
        guest.write_on(&session, allowed / 1000);
        if guest.answered != answered.swap(guest.answered, Ordering::SeqCst) {
            longest = longest.max(at.elapsed());
            at = Instant::now();
        } else if at.elapsed() > Duration::from_millis(100) && session.is_down() {
            links_ended += 1;
            number = attach(&runtime, serves, volume);
            session = guest.connect_again(&socket);
        }
        std::thread::sleep(Duration::from_micros(200));
    }
    longest = longest.max(at.elapsed());
    let wrong = guest.read_back(&session);
    assert!(guest.disconnect(session), "the link is up at the end");
    detach(&runtime, serves, volume, number);
    Saw {
        links_ended,
        longest,
        answered: guest.answered,
        failed: guest.failed,
        wrong,
        held_by: None,
    }
}

/// Starts the worker of a machine again while its vmm answers late, and has the
/// machine write before, meanwhile and after.
async fn beside_a_late_vmm(bench: &mut Bench) -> Saw {
    let (end, answered) = (
        Arc::new(AtomicBool::new(false)),
        Arc::<AtomicU64>::default(),
    );
    let writing = tokio::task::spawn_blocking({
        let (end, answered) = (Arc::clone(&end), Arc::clone(&answered));
        let serves = bench.serves().remove(0);
        move || write_on(&serves, DISK_OF_IT, &end, &answered)
    });
    let written = async |more: u64, when: &str| {
        let from = answered.load(Ordering::SeqCst);
        let begun = Instant::now();
        while answered.load(Ordering::SeqCst) < from + more {
            assert!(begun.elapsed() < PATIENCE, "{when}: the machine writes");
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    };
    written(2000, "before").await;
    let starts = &bench.sides[0].processes.starts;
    *starts.holding_takes.lock().unwrap() = Some((Instant::now() + LATE_FOR, TAKES));
    let before = answered.load(Ordering::SeqCst);
    bench.restart_worker(0).await;
    tokio::time::sleep(LATE_FOR).await;
    let meanwhile = answered.load(Ordering::SeqCst) - before;
    // The worker looks again every five seconds.
    tokio::time::sleep(Duration::from_secs(8)).await;
    written(2000, "after").await;
    let volume = String::from(DISK_OF_IT);
    let volumes = bench.agreed();
    let volumes = volumes.table::<virtax_cluster::state::Volumes>();
    let held_by = volumes.get(&volume).and_then(|volume| volume.held.clone());
    end.store(true, Ordering::SeqCst);
    let mut saw = writing.await.unwrap();
    saw.held_by = held_by;
    eprintln!(
        "SEEN {meanwhile} of {} blocks written while the vmm was late, the longest wait {:?}: {saw:?}",
        saw.answered, saw.longest
    );
    let starts = &bench.sides[0].processes.starts;
    assert_eq!(starts.asked.load(Ordering::SeqCst), 1, "one start");
    saw
}

/// Until every vmm here has said which machine it has, none of the disks that
/// the storage server serves is let go as one that no machine here uses: the
/// machine that runs in the late one goes on writing, and nothing of it is
/// missing. `back`: whoever brought it back after a crash has just left its
/// file; without one the worker is started again some time later. The module
/// for memory of this bench cannot list its regions, so the worker leaves such
/// a machine as it is, with its disk, also once the vmm answers.
async fn goes_on_beside_a_late_vmm(place: u8, back: bool) {
    let mut bench = Bench::up(place, None).await;
    bench.machine(MACHINE, "worker-0").await;
    let folder = bench.sides[0].directory.join("raised");
    std::fs::create_dir(&folder).unwrap();
    if back {
        let file = folder.join(format!("{MACHINE}.json"));
        let vmms = bench.sides[0].processes.running.lock().unwrap();
        let socket = vmms.keys().next().cloned();
        drop(vmms);
        assert!(socket.is_some(), "the file names the machine's vmm");
        let record = crate::work::raised::Record {
            machine: MACHINE.into(),
            mode: "keep".into(),
            from: "the-boot-before".into(),
            boot: "this-boot".into(),
            owner: None,
            until: crate::work::raised::Until::Stop,
            why: None,
            socket,
        };
        std::fs::write(&file, serde_json::to_vec(&record).unwrap()).unwrap();
    }
    let records = crate::work::raised::Records::new(folder, "this-boot".into(), false);
    bench.sides[0].raised = Some(records);
    let saw = beside_a_late_vmm(&mut bench).await;
    assert_eq!(saw.links_ended, 0, "{saw:?}");
    assert_eq!((saw.failed.len(), saw.wrong.len()), (0, 0), "{saw:?}");
    assert_eq!(saw.held_by.as_deref(), Some("worker-0"), "{saw:?}");
    bench.down().await;
}

#[tokio::test(flavor = "multi_thread")]
async fn no_disk_is_let_go_while_a_vmm_does_not_say_which_machine_it_has() {
    goes_on_beside_a_late_vmm(19, false).await;
}

#[tokio::test(flavor = "multi_thread")]
async fn a_machine_that_just_came_back_keeps_its_disk_while_its_vmm_is_late() {
    goes_on_beside_a_late_vmm(20, true).await;
}
