//! What a worker shows and does when a machine could not go on should its
//! host's Linux end now: the vmms here are stand-ins that say so.

use super::raised::{BEFORE, Host, NOW, Working, again, built_there, soon};
use super::*;
use crate::proto::{MachineProtection, ProtectionSaid};
use crate::waiting::Source;
use crate::work::protection::{Keeps, protected};

const FULL: &str = "/keep has no room";
/// As a server's monitor said it after a real crash.
const NOT_READY: &str = "nothing writes its processors down as the host's kernel ends: it takes 0 of 2 processors, and not processor 0: the host module is not ready for it";

fn shows(host: &Host) -> String {
    crate::waiting::reason(&host.machine, Source::Unprotected).unwrap_or_default()
}

fn refused(host: &Host) -> String {
    crate::waiting::reason(&host.machine, Source::Worker).unwrap_or_default()
}

/// What the file of what a worker holds says of a machine at a strict start.
const AT_START: &str = "\"strict_start\": true";

/// How many guests ran, each once in its vmm.
fn ran(host: &Host) -> usize {
    host.processes.starts.keeping.lock().unwrap().ran
}

/// A machine that is stopped, on a host whose worker is stopped too.
async fn stopped(machine: &str, strict: bool) -> Host {
    let host = Host::new(machine).await;
    host.local.label_strict(&host.machine, strict);
    let working = host.work(BEFORE);
    host.stop().await;
    working.end().await;
    host
}

/// No room is left to keep a machine. An ordinary one runs all the same, and
/// says that it is not protected and why. Started again once there is room,
/// it says nothing.
#[tokio::test]
async fn an_ordinary_machine_starts_unprotected_and_says_so() {
    let host = stopped("full-keep", false).await;
    host.keeping(|keeping| keeping.full = Some(FULL.into()));
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("full-keep", Phase::Running)).await;
    soon("it says so", || {
        shows(&host) == format!("not protected: {FULL}")
    })
    .await;
    assert_eq!((ran(&host), refused(&host)), (2, String::new()));

    host.keeping(|keeping| keeping.full = None);
    working.passes(5, &host).await;
    assert!(!shows(&host).is_empty(), "it runs as it was started");
    host.stop().await;
    assert_eq!(shows(&host), "", "a stopped machine says nothing");
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("full-keep", Phase::Running)).await;
    working.passes(5, &host).await;
    assert_eq!((shows(&host), ran(&host)), (String::new(), 3));
    let asked = host.processes.starts.keeping.lock().unwrap().asked.len();
    assert_eq!(asked, 0, "a vmm keeps an ordinary machine by itself");
    working.end().await;
    host.end();
}

/// The same for a strict machine: it is not started, no guest runs, and it
/// says why. Once there is room a person's start is an ordinary one.
#[tokio::test]
async fn a_strict_machine_is_not_started_when_it_cannot_be_kept() {
    let host = stopped("full-keep-strict", true).await;
    host.keeping(|keeping| keeping.full = Some(FULL.into()));
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it says why", || {
        let why = refused(&host);
        why.contains("recovery=strict") && why.contains(FULL)
    })
    .await;
    working.passes(20, &host).await;
    assert_eq!(ran(&host), 1);
    assert!(host.processes.count() <= 1, "one try at a time");
    soon("no vmm is left of a try", || host.processes.count() == 0).await;
    assert_ne!(host.phase(), Phase::Running);
    let keep = host.directory.path().join("keep").join("full-keep-strict");
    {
        let keeping = host.processes.starts.keeping.lock().unwrap();
        let asked = keeping.asked.first().expect("it is to be kept");
        assert_eq!(asked.directory, keep.display().to_string());
        assert!(!asked.or_unprotected && asked.back.is_none());
    }

    host.keeping(|keeping| keeping.full = None);
    host.stop().await;
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("full-keep-strict", Phase::Running)).await;
    working.passes(5, &host).await;
    assert_eq!((ran(&host), shows(&host)), (2, String::new()));
    working.end().await;
    host.end();
}

/// A strict machine that is kept and lacks something else is not let run
/// either; what one of its disks lacks shows only once it runs, and it is
/// ended then. An ordinary one runs and says so.
#[tokio::test]
async fn a_strict_machine_that_lacks_something_is_ended_at_its_start() {
    const NO_MODULE: &str = "no host module writes its processors down";
    const NO_TABLE: &str = "disk root has no table";
    for (strict, late) in [(true, false), (true, true), (false, false), (false, true)] {
        let name = format!("lacks-{strict}-{late}");
        let host = stopped(&name, strict).await;
        host.keeping(|keeping| match late {
            true => keeping.lacks_once_it_ran = vec![NO_TABLE.into()],
            false => keeping.lacks = vec![NO_MODULE.into(), "another".into()],
        });
        let word = if late { NO_TABLE } else { NO_MODULE };
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        if strict {
            soon("it says why", || {
                refused(&host).contains(word) || host.told().contains(word)
            })
            .await;
            let more = if late { 1 } else { 0 };
            assert_eq!(ran(&host), 1 + more, "{name}");
            soon("its vmm is ended", || host.processes.count() == 0).await;
            assert_ne!(host.phase(), Phase::Running, "{name}");
            // What it lacked comes in time: it runs, after a stop.
            host.keeping(|keeping| *keeping = FakeKeeping::default());
            host.stop().await;
            soon("the stop is seen", || host.told().is_empty()).await;
            host.wants(Phase::Running).await;
            want(&host.local, phase_of(&name, Phase::Running)).await;
            soon("it says nothing more", || refused(&host).is_empty()).await;
        } else {
            want(&host.local, phase_of(&name, Phase::Running)).await;
            soon("it says so", || {
                shows(&host).starts_with(&format!("not protected: {word}"))
            })
            .await;
            assert_eq!(ran(&host), 2, "{name}");
        }
        working.end().await;
        host.end();
    }
}

/// A strict machine that is ended after it began to run is started once for
/// each start that a person asks for, also by the worker after this one: what
/// it did meanwhile would be done again. That its vmm does not say in time
/// whether it runs, or that its answer is lost, counts as that it ran.
#[tokio::test]
async fn a_strict_machine_that_ran_and_was_ended_is_not_tried_again_by_itself() {
    for (case, word) in [
        ("lacks", "disk root has no table"),
        ("silent", "does not say in time that it runs"),
        // The stand-in loses the answer of each machine of this name.
        ("resume-reply-lost", "the answer was lost on the way"),
    ] {
        let name = format!("ran-and-ended-{case}");
        let host = stopped(&name, true).await;
        host.keeping(|keeping| match case {
            "lacks" => keeping.lacks_once_it_ran = vec![word.into()],
            _ => keeping.silent_resume = case == "silent",
        });
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        host.is_told(&["recovery=strict", word, "had begun to run", "stop it"])
            .await;
        soon("its vmm is ended", || host.processes.count() == 0).await;
        // Longer than the wait after each failure before the next try.
        for _ in 0..4 {
            tokio::time::sleep(Duration::from_millis(250)).await;
            working.passes(3, &host).await;
        }
        assert_eq!((host.starts(), ran(&host)), (2, 2), "{name}");
        working.end().await;
        crate::waiting::forget(&host.machine);
        for boot in [BEFORE, NOW] {
            let working = host.work(boot);
            host.is_told(&[word, "stop it"]).await;
            working.passes(10, &host).await;
            assert_eq!((host.starts(), ran(&host)), (2, 2), "{name} in {boot}");
            working.end().await;
        }
        if case == "resume-reply-lost" {
            host.end();
            continue;
        }

        host.keeping(|keeping| {
            (keeping.silent_resume, keeping.lacks_once_it_ran) = Default::default();
        });
        let working = host.work(NOW);
        host.stop().await;
        soon("it is told nothing more", || {
            host.wake();
            host.told().is_empty()
        })
        .await;
        host.wants(Phase::Running).await;
        want(&host.local, phase_of(&name, Phase::Running)).await;
        assert_eq!((host.starts(), ran(&host)), (3, 3), "{name}");
        working.end().await;
        host.end();
    }
}

/// Whether a write is refused: asked with the name of the file and what is
/// written.
type Refuses = dyn FnMut(&str, &str) -> bool + Send;

/// A disk that refuses some writes.
struct Refusing(Mutex<Box<Refuses>>);

impl Refusing {
    fn when(refuses: impl FnMut(&str, &str) -> bool + Send + 'static) -> Arc<dyn durable::Steps> {
        Arc::new(Self(Mutex::new(Box::new(refuses))))
    }
}

impl durable::Steps for Refusing {
    fn write(&self, path: &Path, bytes: &[u8]) -> std::io::Result<()> {
        let name = path.file_name().unwrap().to_str().unwrap();
        let text = String::from_utf8_lossy(bytes);
        if (self.0.lock().unwrap())(name.trim_end_matches(".new"), &text) {
            return Err(std::io::Error::other("no room on the disk"));
        }
        durable::Disk.write(path, bytes)
    }

    fn sync(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.sync(path)
    }

    fn rename(&self, from: &Path, to: &Path) -> std::io::Result<()> {
        durable::Disk.rename(from, to)
    }

    fn remove(&self, path: &Path) -> std::io::Result<()> {
        durable::Disk.remove(path)
    }
}

/// A worker that is killed as it ends a strict machine that had begun to run,
/// before it wrote the record of the machines that ended again: the worker
/// after it does not start the machine by itself, not even with `full`, when
/// what the worker holds was not written either since the start stood in it.
#[tokio::test]
async fn a_worker_killed_as_it_ends_a_start_leaves_word_of_it() {
    for full in [false, true] {
        let name = format!("killed-at-the-end-{full}");
        let mut host = stopped(&name, true).await;
        host.keeping(|keeping| keeping.lacks_once_it_ran = vec!["root has no table".into()]);
        let (mut ended, mut begun) = (0, 0);
        host.steps = Some(Refusing::when(move |name, text| {
            ended += usize::from(name == "ended.json");
            begun += usize::from(begun > 0 || text.contains(AT_START));
            match name {
                "ended.json" => ended > 1,
                "held.json" => full && begun > 1,
                _ => false,
            }
        }));
        let held = host.directory.path().join("held.json");
        *host.processes.starts.looked_at.lock().unwrap() = Some(held);
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        host.is_told(&["had begun to run"]).await;
        soon("its vmm is ended", || host.processes.count() == 0).await;
        {
            // The worker may be killed at any moment after this one.
            let stood = host.processes.starts.stood_in_it.lock().unwrap();
            let first = stood.first().expect("its vmm was told to end");
            let word = if full { AT_START } else { "had begun to run" };
            assert!(first.contains(word), "{name}: {first}");
        }
        working.passes(5, &host).await;
        working.end().await;
        crate::waiting::forget(&host.machine);
        assert_eq!((host.starts(), ran(&host)), (2, 2), "{name}");

        host.steps = None;
        host.keeping(|keeping| keeping.lacks_once_it_ran.clear());
        for boot in [BEFORE, BEFORE, NOW] {
            let working = host.work(boot);
            host.is_told(&["had begun to run", "stop it"]).await;
            working.passes(10, &host).await;
            assert_eq!((host.starts(), ran(&host)), (2, 2), "{name} in {boot}");
            working.end().await;
            crate::waiting::forget(&host.machine);
        }
        // A person's stop frees it, for every worker after that too.
        let working = host.work(NOW);
        host.stop().await;
        working.end().await;
        let working = host.work(NOW);
        host.wants(Phase::Running).await;
        want(&host.local, phase_of(&name, Phase::Running)).await;
        working.passes(5, &host).await;
        assert_eq!((host.starts(), ran(&host)), (3, 3), "{name}");
        assert_eq!(host.told(), "", "{name}");
        working.end().await;
        host.end();
    }
}

/// That a strict start is over is not written at first: it is written once
/// there is room again, though nothing of the machine changes. The next worker
/// does not end the machine for what it lacks by then.
#[tokio::test]
async fn a_start_that_is_over_is_written_down_in_the_end() {
    let mut host = stopped("over-unsaid", true).await;
    let room = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let (has_room, mut begun) = (Arc::clone(&room), false);
    host.steps = Some(Refusing::when(move |name, text| {
        let had = begun;
        begun |= text.contains(AT_START);
        name == "held.json" && had && !has_room.load(std::sync::atomic::Ordering::SeqCst)
    }));
    let held = host.directory.path().join("held.json");
    let at_start = || std::fs::read_to_string(&held).unwrap().contains(AT_START);
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("over-unsaid", Phase::Running)).await;
    working.passes(5, &host).await;
    assert!(at_start(), "it is not written yet");
    room.store(true, std::sync::atomic::Ordering::SeqCst);
    soon("it is written", || {
        host.wake();
        !at_start()
    })
    .await;
    working.end().await;
    host.steps = None;
    host.keeping(|keeping| keeping.lacks = vec!["the module is gone".into()]);
    let working = host.work(BEFORE);
    soon("it says so", || shows(&host).contains("the module is gone")).await;
    working.passes(10, &host).await;
    assert_eq!((host.phase(), host.processes.count()), (Phase::Running, 1));
    assert_eq!((host.starts(), ran(&host)), (2, 2));
    working.end().await;
    host.end();
}

/// The vmms of the machines found at the start of a worker are asked all at
/// once whether these are protected: many slow ones take no longer than one.
#[tokio::test]
async fn a_worker_that_starts_waits_for_one_slow_vmm_at_most() {
    const SLOW: Duration = Duration::from_secs(1);
    let host = Host::new("slow-0").await;
    let working = host.work(BEFORE);
    for number in 1..6 {
        host.create(
            &format!("slow-{number}"),
            &format!("10.64.0.{}", 10 + number),
        )
        .await;
    }
    working.end().await;
    host.keeping(|keeping| keeping.answers_after = SLOW);
    let began = Instant::now();
    let working = host.work(BEFORE);
    soon("it knows them all", || {
        working.sockets.read().unwrap().len() == 6
    })
    .await;
    working.passes(1, &host).await;
    let took = began.elapsed();
    assert!(took >= SLOW, "it asked them: {took:?}");
    assert!(took < 4 * SLOW, "one after the other: {took:?}");
    host.keeping(|keeping| keeping.answers_after = Duration::ZERO);
    working.end().await;
    host.end();
}

/// A strict start that cannot be written down does not begin: a worker after
/// this one would not go on with it.
#[tokio::test]
async fn a_start_that_cannot_be_written_down_does_not_begin() {
    let mut host = stopped("start-unsaid", true).await;
    host.steps = Some(Refusing::when(|name, text| {
        name == "held.json" && text.contains(AT_START)
    }));
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it says why", || {
        let why = refused(&host);
        why.contains("recovery=strict") && why.contains("held.json does not say it")
    })
    .await;
    working.passes(10, &host).await;
    assert_eq!((host.starts(), ran(&host)), (1, 1));
    working.end().await;
    host.steps = None;
    let working = host.work(BEFORE);
    want(&host.local, phase_of("start-unsaid", Phase::Running)).await;
    assert_eq!((host.starts(), ran(&host)), (2, 2));
    working.end().await;
    host.end();
}

/// A strict machine that its vmm refuses to let run did not run, and says so
/// itself: its start is tried again as that of any other.
#[tokio::test]
async fn a_strict_machine_that_its_vmm_did_not_let_run_is_tried_again() {
    let host = stopped("not-let-run", true).await;
    let refusing = &host.processes.starts.refusing_resume;
    refusing.store(true, std::sync::atomic::Ordering::SeqCst);
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it is tried again", || host.starts() > 2).await;
    refusing.store(false, std::sync::atomic::Ordering::SeqCst);
    want(&host.local, phase_of("not-let-run", Phase::Running)).await;
    assert_eq!(ran(&host), 2);
    working.end().await;
    host.end();
}

/// The time a start has ends the look at the running machine too, however
/// well it goes until then.
#[tokio::test]
async fn a_start_takes_no_longer_than_it_has() {
    let host = Host::new("no-longer").await;
    let (long, short) = (Duration::from_secs(3600), Duration::from_millis(300));
    let socket = host.socket();
    let keeps = Keeps::new(PathBuf::new(), short, long, short);
    let looked = protected(&keeps, &socket, true, Instant::now() + short);
    let looked = tokio::time::timeout(Duration::from_secs(10), looked).await;
    assert!(
        looked
            .expect("it ends")
            .unwrap_err()
            .contains("its start has")
    );
    host.end();
}

/// What a strict machine lacks at first and not for long does not keep it
/// from its start.
#[tokio::test]
async fn a_strict_machine_waits_for_its_protection_at_its_start() {
    let host = stopped("lacks-at-first", true).await;
    host.keeping(|keeping| keeping.lacks = vec!["the module is not ready".into()]);
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it is started held", || host.starts() == 2).await;
    tokio::time::sleep(Duration::from_millis(200)).await;
    assert_eq!(ran(&host), 1, "it does not run yet");
    host.keeping(|keeping| keeping.lacks.clear());
    want(&host.local, phase_of("lacks-at-first", Phase::Running)).await;
    assert_eq!((host.starts(), ran(&host)), (2, 2), "in the same vmm");
    working.end().await;
    host.end();
}

/// A strict machine that loses its protection while it runs runs on and says
/// so: to end it would do the harm it is protected from. It says so also after
/// its worker started again and after its phase changed, until it has its
/// protection back. Only when a person paused it, it is not let run before.
#[tokio::test]
async fn a_strict_machine_that_loses_its_protection_later_runs_on_and_says_so() {
    let host = Host::new("lost-later").await;
    host.local.label_strict(&host.machine, true);
    let working = host.work(BEFORE);
    working.passes(3, &host).await;
    assert_eq!(shows(&host), "");
    host.keeping(|keeping| keeping.lacks = vec!["the module is gone".into()]);
    let says = String::from("not protected: the module is gone");
    soon("it says so", || {
        host.wake();
        shows(&host) == says
    })
    .await;
    let before = crate::waiting::told(&host.machine).len();
    host.wants(Phase::Paused).await;
    want(&host.local, phase_of("lost-later", Phase::Paused)).await;
    soon("it is told again", || {
        crate::waiting::told(&host.machine)[before..].contains(&Some(says.clone()))
    })
    .await;
    working.end().await;
    crate::waiting::forget(&host.machine);
    let before = crate::waiting::told(&host.machine).len();
    let working = host.work(BEFORE);
    soon("it says so still", || shows(&host) == says).await;
    let told = crate::waiting::told(&host.machine).swap_remove(before);
    assert_eq!(
        told,
        Some(says),
        "never as protected before its vmm was asked"
    );
    // To let it run again is a new decision, and one it is not made for.
    host.wants(Phase::Running).await;
    soon("it says why it stays paused", || {
        refused(&host).contains("the module is gone")
    })
    .await;
    assert_eq!(host.phase(), Phase::Paused);
    assert_eq!(
        (host.starts(), host.processes.count()),
        (1, 1),
        "it is there"
    );
    host.keeping(|keeping| keeping.lacks.clear());
    want(&host.local, phase_of("lost-later", Phase::Running)).await;
    soon("it says nothing more", || {
        host.wake();
        shows(&host).is_empty() && refused(&host).is_empty()
    })
    .await;
    working.end().await;
    host.end();
}

/// What is shown is what its vmm says now, not what it said before the
/// machine's own work began to last, or the worker lost the cluster.
#[tokio::test]
async fn lost_protection_shows_also_while_the_machines_work_does_not_go_on() {
    for (name, held_up) in [("lost-in-a-stop", false), ("lost-held-up", true)] {
        let host = Host::new(name).await;
        let working = host.work(BEFORE);
        working.passes(3, &host).await;
        assert_eq!(shows(&host), "", "{name}");
        if held_up {
            host.local.hold(Some("its log has a gap"));
            soon("it is held up", || {
                refused(&host).contains("its log has a gap")
            })
            .await;
        } else {
            let long = Duration::from_secs(4);
            *host.processes.stop_takes.lock().unwrap() = long;
            host.local
                .change(|state| {
                    if let Some(machine) = state.machines.get_mut(&host.machine) {
                        // Its init is asked to shut it down, and takes long.
                        machine.begin = Some(begin_of(name, &[]));
                        machine.gently = Some(long);
                    }
                })
                .unwrap();
            host.wants(Phase::Stopped).await;
            let stops = Arc::clone(&host.processes.stops);
            soon("its stop goes on", || !stops.lock().unwrap().is_empty()).await;
        }
        for lacks in ["the module is gone", ""] {
            host.keeping(|keeping| {
                keeping.lacks = match lacks {
                    "" => Vec::new(),
                    why => vec![why.into()],
                }
            });
            let shown = match lacks {
                "" => String::new(),
                why => format!("not protected: {why}"),
            };
            soon("it says so", || shows(&host) == shown).await;
            assert_eq!(host.phase(), Phase::Running, "{name}: {lacks}");
        }
        host.local.hold(None);
        working.end().await;
        host.end();
    }
}

/// After a crash nothing writes processors down until the host is restarted.
/// That is no fault of a machine that came back or was started since: it is
/// told what it waits for and what each way costs it. What it lacks beside
/// that, or on a host that did not crash, is told as ever.
#[tokio::test]
async fn a_machine_on_a_host_that_crashed_waits_for_the_restart_of_that_host() {
    for (after_a_crash, lacks, begins) in [
        (true, NOT_READY, "a planned restart of this server"),
        (true, FULL, "not protected: "),
        (false, NOT_READY, "not protected: "),
    ] {
        let name = format!("crashed-{after_a_crash}-{}", lacks.len());
        let mut host = Host::new(&name).await;
        host.after_a_crash = after_a_crash;
        host.keeping(|keeping| keeping.lacks = vec![lacks.into()]);
        let working = host.work(BEFORE);
        soon("it says so", || !shows(&host).is_empty()).await;
        let says = shows(&host);
        assert!(says.starts_with(begins), "{name}: {says}");
        let reason = format!("not protected: {lacks}");
        assert!(says.ends_with(&reason), "with the reason: {says}");
        assert!(!says.contains('\n'), "in one line: {says}");
        let costs = ["another crash would end it", "The restart ends it as well"];
        for cost in costs {
            assert_eq!(
                says.contains(cost),
                begins.starts_with("a planned"),
                "{says}"
            );
        }
        assert_eq!(host.phase(), Phase::Running);
        host.keeping(|keeping| keeping.lacks.clear());
        soon("it says no more", || shows(&host).is_empty()).await;
        working.end().await;
        host.end();
    }
}

/// What a host may lack, and what is told of it then.
const UNREADY: [(&[&str], bool, &str); 2] = [
    (
        &["a card is unknown", "no room"],
        true,
        "a card is unknown; no room",
    ),
    (
        &[],
        false,
        "this server has no second Linux loaded any more",
    ),
];

/// No machine is protected on a host that has no second Linux ready, though
/// its vmm lacks nothing. One that runs goes on and says so for as long as it
/// is so, a strict one too.
#[tokio::test]
async fn a_host_that_is_not_ready_protects_no_machine() {
    for strict in [false, true] {
        let mut host = Host::new(&format!("host-lacks-{strict}")).await;
        host.host_says = true;
        host.local.label_strict(&host.machine, strict);
        host.is_ready(&[], true);
        let working = host.work(BEFORE);
        working.passes(5, &host).await;
        assert_eq!(shows(&host), "");
        for (lacks, loaded, why) in UNREADY {
            host.is_ready(lacks, loaded);
            let told = format!("not protected: {why}");
            soon("it says so", || shows(&host) == told).await;
            assert_eq!((host.phase(), ran(&host)), (Phase::Running, 1));
            host.is_ready(&[], true);
            soon("it says no more", || shows(&host).is_empty()).await;
        }
        host.keeping(|keeping| keeping.lacks = vec![FULL.into()]);
        host.is_ready(UNREADY[0].0, true);
        let told = format!("not protected: {FULL}; {}", UNREADY[0].2);
        soon("it says both", || shows(&host) == told).await;
        working.end().await;
        // The Linux that a crash started makes itself ready for the next one.
        // Until it is, the machine is told no more than what is lacking.
        host.keeping(|keeping| keeping.lacks.clear());
        host.after_a_crash = true;
        let working = host.work(BEFORE);
        let told = format!("not protected: {}", UNREADY[0].2);
        soon("it says what is lacking", || shows(&host) == told).await;
        host.is_ready(&[], true);
        soon("it says no more", || shows(&host).is_empty()).await;
        // Only one that cannot waits for a restart, and says so.
        host.needs_a_restart(UNREADY[0].0);
        soon("it waits for the restart", || {
            shows(&host).starts_with("a planned restart of this server")
        })
        .await;
        assert!(shows(&host).ends_with(&told), "{}", shows(&host));
        working.end().await;
        host.end();
    }
}

/// A strict machine does not run before its host is ready too, which after a
/// restart of the host takes a while: it runs then without a person's help.
/// Once it runs it is not ended for what the host lacks.
#[tokio::test]
async fn a_strict_machine_waits_until_its_host_is_ready() {
    for (case, (lacks, loaded, why)) in UNREADY.into_iter().enumerate() {
        let mut host = stopped(&format!("host-lacks-strict-{case}"), true).await;
        host.host_says = true;
        host.is_ready(lacks, loaded);
        let working = host.work(BEFORE);
        let tries = || {
            host.processes
                .starts
                .spawned
                .load(std::sync::atomic::Ordering::Relaxed)
        };
        let before = tries();
        host.wants(Phase::Running).await;
        // One that fails by itself is left as it is after four.
        soon("it is tried again and again", || tries() >= before + 6).await;
        let says = refused(&host);
        assert!(
            says.contains("recovery=strict")
                && says.ends_with(&format!("{why}. It is started once this server is ready")),
            "{says}"
        );
        assert_eq!(ran(&host), 1, "{case}: it did not run");
        host.is_ready(&[], true);
        soon("it runs", || ran(&host) == 2).await;
        // While its start still looks at the machine.
        host.is_ready(lacks, loaded);
        want(&host.local, phase_of(&host.machine.0, Phase::Running)).await;
        soon("it says so", || shows(&host).contains(why)).await;
        working.passes(5, &host).await;
        assert_eq!((host.phase(), ran(&host)), (Phase::Running, 2), "{case}");
        working.end().await;
        host.end();
    }
}

/// A worker that ended shows nothing any more, also when a vmm still answers
/// it: the worker after it asks anew, and may know the host otherwise.
#[tokio::test]
async fn an_answer_that_comes_after_the_worker_ended_is_not_shown() {
    const LATE: Duration = Duration::from_millis(300);
    let host = Host::new("late-answer").await;
    let asked = || host.processes.starts.keeping.lock().unwrap().questions;
    let working = host.work(BEFORE);
    soon("its vmm is asked", || asked() > 1).await;
    host.keeping(|keeping| {
        keeping.lacks = vec![FULL.into()];
        keeping.answers_after = LATE;
    });
    let before = asked();
    soon("its vmm is asked again", || asked() > before).await;
    working.end().await;
    assert_eq!(shows(&host), "", "its vmm has not answered yet");
    tokio::time::sleep(LATE * 2).await;
    assert_eq!(shows(&host), "");

    let working = host.work(BEFORE);
    soon("the next worker says so", || {
        shows(&host) == format!("not protected: {FULL}")
    })
    .await;
    working.end().await;
    host.end();
}

/// A vmm of an earlier build, which runs on through an update, cannot say
/// whether its machine is protected: that is what is shown.
#[tokio::test]
async fn a_vmm_that_does_not_say_is_not_shown_as_protected() {
    let host = Host::new("old-vmm").await;
    host.keeping(|keeping| keeping.old = true);
    let working = host.work(BEFORE);
    soon("it says so", || {
        shows(&host).starts_with("not protected as far as is known: its vmm does not say")
    })
    .await;
    working.end().await;
    host.end();
}

/// What the worker of `working` tells the cluster with its next report.
fn tells(working: &Working) -> ProtectionSaid {
    let keeps = working.shared.keeps.as_ref();
    keeps.expect("it keeps its machines").said()
}

/// The cluster is told what each vmm lacks or does not say, and never that a
/// machine lacks nothing which was not asked or did not say so.
#[tokio::test]
async fn the_cluster_is_told_no_more_of_a_machine_than_its_vmm_said() {
    let mut host = Host::new("told").await;
    host.host_says = true;
    host.is_ready(&[], true);
    let none_was_asked = ProtectionSaid {
        server_ready: true,
        ..Default::default()
    };
    assert_eq!(host.keeps().said(), none_was_asked);
    let working = host.work(BEFORE);
    let is_told = async |lacks: &[&str], unknown: Option<&str>| {
        soon("it is told", || {
            let said = tells(&working);
            let [machine] = &said.machines[..] else {
                return false;
            };
            let why = machine.unknown.as_deref();
            machine.machine == host.machine.0
                && machine.lacks == lacks
                && machine.ready == (lacks.is_empty() && unknown.is_none())
                && why.is_some() == unknown.is_some()
                && why
                    .unwrap_or_default()
                    .contains(unknown.unwrap_or_default())
                && said.asked_ms_ago.is_some_and(|ago| ago < 5_000)
        })
        .await;
    };
    is_told(&[], None).await;
    host.keeping(|keeping| keeping.lacks = vec![FULL.into(), NOT_READY.into()]);
    is_told(&[FULL, NOT_READY], None).await;
    host.keeping(|keeping| keeping.old = true);
    is_told(&[], Some("its vmm does not say: ")).await;
    host.keeping(|keeping| {
        *keeping = FakeKeeping {
            wordless: true,
            ..Default::default()
        }
    });
    keeping_says_nothing(&host).await;
    is_told(&[], Some("does not say in so many words")).await;
    host.keeping(|keeping| *keeping = FakeKeeping::default());
    is_told(&[], None).await;
    host.stop().await;
    soon("a stopped machine is told nothing of", || {
        tells(&working).machines.is_empty()
    })
    .await;
    working.end().await;
    host.end();
}

/// A vmm that names nothing which is lacking and says nothing else either: the
/// machine shows that it is not known, as one does whose vmm is not reached.
async fn keeping_says_nothing(host: &Host) {
    soon("it says so", || {
        shows(host)
            == "not protected as far as is known: its vmm does not say in so many words that it is protected"
    })
    .await;
}

/// The cluster hears that a machine runs once its init has answered, and until
/// then has it as stopped; and one that was given to another worker is held here
/// for a while. Its vmm is asked all the same, and nothing of it is shown.
#[tokio::test]
async fn a_machine_held_here_is_told_of_also_when_the_cluster_does_not_have_it_running_here() {
    let host = Host::new("held-here").await;
    let working = host.work(BEFORE);
    soon("it is told", || !tells(&working).machines.is_empty()).await;
    let id = host.machine.clone();
    host.local.says_itself(move |state| {
        let machine = state.machines.get_mut(&id).expect("it is there");
        machine.phase = Phase::Stopped;
    });
    host.keeping(|keeping| keeping.lacks = vec![FULL.into()]);
    soon("it is told what it lacks", || {
        matches!(&tells(&working).machines[..], [told]
            if told.machine == host.machine.0 && told.lacks == [FULL] && !told.ready)
    })
    .await;
    assert_eq!(shows(&host), "");
    working.end().await;
    host.end();
}

/// A disk or a network is agreed first and plugged in later. Until then its vmm
/// knows nothing of it, and says that the machine lacks nothing.
#[tokio::test]
async fn a_disk_that_is_not_plugged_in_yet_is_told_and_no_yes_goes_without_it() {
    let host = Host::new("plugs").await;
    let working = host.work(BEFORE);
    let is_told = async |lacks: &[&str], unknown: Option<&str>| {
        soon("it is told", || {
            matches!(&tells(&working).machines[..], [told]
                if told.ready == (lacks.is_empty() && unknown.is_none())
                    && told.lacks == lacks
                    && told.unknown.as_deref() == unknown)
        })
        .await;
    };
    let refuses_plugs = |refuses| {
        for (_, vmm) in host.processes.running.lock().unwrap().values() {
            vmm.0.lock().unwrap().refuses_plugs = refuses;
        }
    };
    is_told(&[], None).await;
    want(
        &host.local,
        Want::Volume {
            volume: "plugs.data".into(),
            size: 64 * MIB,
            over: Vec::new(),
        },
    )
    .await;
    refuses_plugs(true);
    let gets_a_disk = |state: &mut State| {
        let machine = state.machines.get_mut(&host.machine).expect("it is there");
        machine.disks.push(Disk {
            name: "data".into(),
            volume: "plugs.data".into(),
        });
        machine.shape.nets.push(Net {
            name: "eth9".into(),
            address: "10.64.9.9".into(),
            scope: None,
            routes: Vec::new(),
        });
    };
    host.local.change(gets_a_disk).unwrap();
    is_told(&[], Some("its vmm does not have data, eth9 yet")).await;
    assert_eq!(shows(&host), "");
    host.keeping(|keeping| keeping.lacks = vec![FULL.into()]);
    is_told(&[FULL], None).await;
    host.keeping(|keeping| keeping.lacks.clear());
    is_told(&[], Some("its vmm does not have data, eth9 yet")).await;
    refuses_plugs(false);
    is_told(&[], None).await;
    working.end().await;
    host.end();
}

/// What a vmm has is asked for before how it keeps its machine. When only the
/// first of the two gets no answer, the second is no yes by itself.
#[tokio::test]
async fn a_vmm_that_does_not_say_what_it_has_does_not_have_it_all() {
    use crate::work::protection::{missing, unless};
    let host = Host::new("says-nothing").await;
    let wanted = host.local.state().machines[&host.machine].clone();
    let silent = missing(&wanted, Path::new("/nowhere/vmm.sock")).await;
    let keeps_it = MachineProtection {
        ready: true,
        ..Default::default()
    };
    let told = unless(silent, keeps_it);
    let why = "its vmm does not say what it has";
    assert_eq!((told.ready, told.unknown.as_deref()), (false, Some(why)));
    host.end();
}

/// The vmm at a machine's socket answers for the machine it holds. What it
/// says is of no other one, neither that it would go on nor why it would not.
#[tokio::test]
async fn a_vmm_that_holds_another_machine_says_nothing_of_this_one() {
    use crate::work::protection::{answered_for, told};
    let host = Host::new("holds-another").await;
    let working = host.work(BEFORE);
    soon("it is told", || !tells(&working).machines.is_empty()).await;
    let socket = working.sockets.read().unwrap()[&host.machine].clone();
    let other = MachineId("other".into());
    for lacks in [vec![], vec![FULL.to_owned()]] {
        host.keeping(|keeping| keeping.lacks.clone_from(&lacks));
        let its_own = told(&host.machine, &answered_for(&host.machine, &socket).await);
        assert_eq!((its_own.ready, &its_own.lacks), (lacks.is_empty(), &lacks));
        let of_the_other = told(&other, &answered_for(&other, &socket).await);
        assert!(!of_the_other.ready && of_the_other.lacks.is_empty());
        let why = of_the_other.unknown.unwrap_or_default();
        let holds = format!("the vmm of the machine {} answers", host.machine);
        assert!(why.contains(&holds), "{why}");
    }
    working.end().await;
    host.end();
}

/// Each part of the word has to be there: since when the machine is protected,
/// and that the host writes down all its processors.
#[test]
fn a_word_that_leaves_something_out_is_no_yes() {
    let says = kept::Protection {
        processors: 2,
        written: 2,
        started: 1,
        since: 1,
        ..Default::default()
    };
    let told = |says: kept::Protection| crate::work::protection::told(&"m".into(), &Ok(says));
    assert!(told(says.clone()).ready);
    let changes: [fn(&mut kept::Protection); 6] = [
        |says| says.since = 0,
        |says| says.written = 1,
        |says| says.processors = 0,
        |says| says.lacks = vec![FULL.into()],
        |says| says.ended = "volume root is not here".into(),
        |says| *says = kept::Protection::default(),
    ];
    for change in changes {
        let mut less = says.clone();
        change(&mut less);
        assert!(!told(less.clone()).ready, "{less:?}");
    }
}

/// Another vmm runs the machine since it was asked: what the one before said
/// is not told any more, and the round of the asking stays what it was.
#[tokio::test]
async fn what_the_vmm_before_said_is_not_told_of_the_one_that_runs_now() {
    let host = Host::new("another-run").await;
    let sockets = Sockets::default();
    let at = |socket: &str| {
        let mut sockets = sockets.write().unwrap();
        sockets.insert(host.machine.clone(), PathBuf::from(socket));
    };
    let said = MachineProtection {
        machine: host.machine.0.clone(),
        ready: true,
        ..Default::default()
    };
    at("/run/first");
    let keeps = host
        .keeps()
        .with_sockets(Arc::clone(&sockets))
        .after_a_round(41, vec![("/run/first".into(), said.clone())]);
    let tells = keeps.said();
    assert_eq!((tells.machines, tells.as_of), (vec![said], Some(41)));
    at("/run/second");
    let tells = keeps.said();
    assert_eq!((tells.machines, tells.as_of), (vec![], Some(41)));
    sockets.write().unwrap().clear();
    assert!(keeps.said().machines.is_empty());
    host.end();
}

/// A round is of the cluster as this worker had it when it began to ask, not
/// as it had it when the last vmm answered.
#[tokio::test]
async fn a_round_says_how_far_its_worker_followed_the_cluster_as_it_began() {
    const LATE: Duration = Duration::from_millis(400);
    let host = Host::new("told-as-of").await;
    host.keeping(|keeping| keeping.answers_after = LATE);
    let working = host.work(BEFORE);
    soon("it is told", || tells(&working).as_of.is_some()).await;
    let asked = || host.processes.starts.keeping.lock().unwrap().questions;
    let before = asked();
    soon("its vmm is asked", || asked() > before).await;
    // The round that is under way began a good while before the change, and
    // ends after it. The next one begins at once.
    tokio::time::sleep(LATE / 4).await;
    let had = host.local.position();
    let changes = |state: &mut State| {
        let machine = state.machines.get_mut(&host.machine).expect("it is there");
        machine.gently = Some(Duration::from_secs(7));
    };
    host.local.change(changes).unwrap();
    let (changed, now) = (Instant::now(), host.local.position());
    assert!(now > had, "{now} and {had}");
    soon("a round knows it", || {
        tells(&working).as_of.is_some_and(|as_of| as_of >= now)
    })
    .await;
    let ago = tells(&working).asked_ms_ago.expect("all were asked");
    let since = changed.elapsed().as_millis();
    assert!(
        u128::from(ago) <= since,
        "it began {ago} ms ago and knows of a change made {since} ms ago"
    );
    working.end().await;
    host.end();
}

/// A machine that its vmm ended for good lacks nothing any more, and would go
/// on nowhere all the same.
#[test]
fn a_machine_that_its_vmm_ended_is_not_told_as_one_that_lacks_nothing() {
    let answer = |ended: &str| {
        Ok(kept::Protection {
            ended: ended.into(),
            ..Default::default()
        })
    };
    let told = |ended| crate::work::protection::told(&"ended".into(), &answer(ended)).lacks;
    assert_eq!(told(""), [""; 0]);
    let lacks = told("volume root is not here");
    assert!(
        lacks.len() == 1 && lacks[0].ends_with("run here: volume root is not here"),
        "{lacks:?}"
    );
}

/// A vmm that takes long says how it was as it was asked: that is how old its
/// answer is, and until all have answered the round before counts.
#[tokio::test]
async fn what_the_cluster_is_told_is_as_old_as_the_question() {
    const LATE: Duration = Duration::from_millis(400);
    let host = Host::new("told-late").await;
    host.keeping(|keeping| keeping.answers_after = LATE);
    let working = host.work(BEFORE);
    soon("it is told", || !tells(&working).machines.is_empty()).await;
    for _ in 0..40 {
        let ago = tells(&working).asked_ms_ago.expect("all were asked");
        assert!(u128::from(ago) >= LATE.as_millis(), "{ago} ms");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    working.end().await;
    host.end();
}

/// The host is looked at anew for each report. What it does not say is told
/// as not known, not as ready, and a worker that no host tells says so.
#[tokio::test]
async fn the_cluster_is_told_whether_the_host_is_ready_as_it_is_now() {
    let mut host = Host::new("told-host").await;
    let of_the_host = |keeps: &Keeps| {
        let said = keeps.said();
        let nothing = said.server_lacks.is_empty() && said.server_unknown.is_none();
        assert_eq!(said.server_ready, nothing, "{said:?}");
        (said.server_lacks, said.server_unknown.unwrap_or_default())
    };
    let not_told = "the worker was not told whether this server is ready";
    assert_eq!(of_the_host(&host.keeps()), (vec![], not_told.into()));
    host.host_says = true;
    let keeps = host.keeps();
    let (lacks, why) = of_the_host(&keeps);
    assert!(
        lacks.is_empty() && why.starts_with("nothing has looked at that"),
        "{lacks:?} {why}"
    );
    host.is_ready(&[], true);
    assert_eq!(of_the_host(&keeps), (vec![], String::new()));
    for (lacks, loaded, why) in UNREADY {
        host.is_ready(lacks, loaded);
        let (lacks, unknown) = of_the_host(&keeps);
        assert_eq!((lacks.join("; ").as_str(), unknown.as_str()), (why, ""));
    }
    host.end();
}

/// A host whose Linux crashed is told as one that would not take another
/// crash, though its machine lacks nothing, until it says itself that it is
/// ready again. That is how it is told from then on, and no longer than it
/// says so.
#[tokio::test]
async fn a_host_that_gets_ready_again_after_a_crash_is_told_so_once_it_is() {
    let mut host = Host::new("ready-again").await;
    host.host_says = true;
    host.after_a_crash = true;
    host.is_ready(UNREADY[0].0, false);
    let working = host.work(BEFORE);
    let is_told = async |lacks: &[&str]| {
        soon("the machine is told", || {
            let said = tells(&working);
            matches!(&said.machines[..], [machine] if machine.ready)
        })
        .await;
        for _ in 0..50 {
            let said = tells(&working);
            assert_eq!(said.server_lacks, lacks);
            assert_eq!(said.server_ready, lacks.is_empty());
            assert_eq!(said.server_unknown, None);
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    };
    is_told(UNREADY[0].0).await;
    host.is_ready(&[], true);
    is_told(&[]).await;
    host.is_ready(&[], false);
    is_told(&[UNREADY[1].2]).await;
    working.end().await;
    host.end();
}

/// The host's Linux ends under a machine that ran unprotected: started again
/// from its disks, it says what it had lacked, and no more of what it was told
/// while that Linux ran.
#[tokio::test]
async fn a_machine_started_again_says_what_it_had_lacked() {
    for (name, after_a_crash, lacks) in
        [("lacked", false, FULL), ("lacked-crashed", true, NOT_READY)]
    {
        let mut host = Host::new(name).await;
        host.after_a_crash = after_a_crash;
        host.keeping(|keeping| keeping.lacks = vec![lacks.into()]);
        let working = host.work(BEFORE);
        soon("it says so", || !shows(&host).is_empty()).await;
        working.passes(2, &host).await;
        working.end().await;
        host.lose_the_vmms();
        host.keeping(|keeping| keeping.lacks.clear());
        host.after_a_crash = false;
        let working = host.work_with(Some(host.records(NOW, true)), &host.local);
        soon("it says why", || {
            again(&host).contains(&format!(
                "was not brought back; it was not protected: {lacks}, "
            ))
        })
        .await;
        working.end().await;
        host.end();
    }
}

/// A host without a folder for either: its worker asks no vmm anything of
/// this, the label changes nothing, and nothing is shown.
#[tokio::test]
async fn a_worker_without_the_folders_asks_and_shows_nothing() {
    let host = stopped("no-keep", true).await;
    host.keeping(|keeping| {
        *keeping = FakeKeeping {
            full: Some(FULL.into()),
            ..FakeKeeping::default()
        }
    });
    let working = host.work_with(None, &host.local);
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("no-keep", Phase::Running)).await;
    working.passes(5, &host).await;
    assert_eq!((shows(&host), refused(&host)), Default::default());
    {
        let keeping = host.processes.starts.keeping.lock().unwrap();
        assert_eq!((keeping.asked.len(), keeping.questions), (0, 0));
    }
    working.end().await;
    host.end();
}

/// A worker told where refused machines are and not where machines are kept
/// starts no strict machine, nor does one told only the other of the two: it
/// would not know after a crash that such a machine is not to be started.
#[tokio::test]
async fn a_host_that_keeps_no_machine_starts_no_strict_one() {
    for (records, word) in [
        (true, "this server keeps no machine"),
        (false, "VIRTAX_RAISED_MACHINES"),
    ] {
        let host = stopped(&format!("keeps-none-{records}"), true).await;
        let worker = host
            .worker(
                &host.local,
                &Sockets::default(),
                records.then(|| host.records(BEFORE, false)),
            )
            .with_keeps((!records).then(|| host.keeps()));
        let mut hand = super::giving_up::hand(&worker.shared);
        let wanted = host.local.state().machines[&host.machine].clone();
        let socket = Path::new("/nothing-listens-here");
        let kept = hand.keep_strictly(&host.machine, &wanted, socket).await;
        let why = kept.err().map(|why| why.to_string()).unwrap_or_default();
        assert!(why.contains(word), "{word}: {why}");
        host.local.label_strict(&host.machine, false);
        let kept = hand.keep_strictly(&host.machine, &wanted, socket).await;
        assert!(kept.unwrap().is_none());
        hand.running = None;
        host.end();
    }
}

/// Another vmm lives and keeps the machine: whatever its label, the machine is
/// not started a second time, and says why. Once that vmm has ended, a
/// person's start is an ordinary one.
#[tokio::test]
async fn a_machine_that_a_living_vmm_keeps_is_not_started() {
    const LIVES: &str = "another vmm that lives keeps its machine there";
    for strict in [false, true] {
        let name = format!("kept-by-another-{strict}");
        let host = stopped(&name, strict).await;
        host.keeping(|keeping| keeping.lives = Some(LIVES.into()));
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        soon("it says why", || refused(&host).contains(LIVES)).await;
        assert_eq!(
            refused(&host).contains("recovery=strict"),
            strict,
            "{}",
            refused(&host)
        );
        working.passes(20, &host).await;
        assert_eq!(ran(&host), 1, "{name}: no second one runs");
        assert_ne!(host.phase(), Phase::Running, "{name}");
        soon("no vmm is left of a try", || host.processes.count() == 0).await;
        host.keeping(|keeping| keeping.lives = None);
        host.stop().await;
        host.wants(Phase::Running).await;
        want(&host.local, phase_of(&name, Phase::Running)).await;
        assert_eq!(ran(&host), 2, "{name}");
        working.end().await;
        host.end();
    }
}

/// A machine that came back is this worker's again and has no file any more.
/// Then the socket of its vmm is taken away and the worker starts again: it
/// does not find the vmm, which lives on, and starts no second machine.
#[tokio::test]
async fn a_machine_that_came_back_and_cannot_be_found_is_not_started_beside_itself() {
    const LIVES: &str = "another vmm that lives keeps its machine there";
    let host = Host::new("came-back-lost").await;
    host.write(&host.record());
    let working = host.work(NOW);
    soon("the file is gone", || !host.file().exists()).await;
    working.end().await;
    std::fs::remove_file(host.socket()).unwrap();
    host.keeping(|keeping| keeping.lives = Some(LIVES.into()));
    let working = host.work(NOW);
    soon("it says why", || refused(&host).contains(LIVES)).await;
    working.passes(10, &host).await;
    assert_eq!(ran(&host), 1, "no second one runs");
    working.end().await;
    host.end();
}

/// A worker that ended while a strict machine was held at its start leaves a
/// vmm whose machine never ran. The worker after it lets the machine run only
/// once it is protected too, and neither ends it nor starts it again. An
/// ordinary one runs at once.
#[tokio::test]
async fn a_strict_machine_found_held_runs_only_once_it_is_protected() {
    const GONE: &str = "the module is gone";
    for strict in [true, false] {
        let host = Host::new(&format!("found-held-{strict}")).await;
        host.local.label_strict(&host.machine, strict);
        let machine = built_there(&host);
        host.lose_the_vmms();
        let socket = host.directory.path().join("vmm").join("held.sock");
        host.processes.spawn(&socket).unwrap();
        soon("the vmm listens", || crate::vmm::listened(&socket)).await;
        let mut orders = crate::vmm::orders(&socket);
        orders
            .take(vmm::TakeRequest {
                machine: Some(machine),
                ..vmm::TakeRequest::default()
            })
            .await
            .unwrap();
        orders
            .start(vmm::StartRequest { paused: Some(true) })
            .await
            .unwrap();
        host.keeping(|keeping| keeping.lacks = vec![GONE.into()]);
        let working = host.work(BEFORE);
        if strict {
            soon("it says why", || {
                let why = refused(&host);
                why.contains("recovery=strict") && why.contains(GONE)
            })
            .await;
            working.passes(5, &host).await;
            assert_eq!(ran(&host), 1, "it does not run");
            assert_eq!(host.processes.count(), 1, "it is not ended");
            host.keeping(|keeping| keeping.lacks.clear());
        }
        soon("it runs", || ran(&host) == 2).await;
        want(
            &host.local,
            phase_of(&format!("found-held-{strict}"), Phase::Running),
        )
        .await;
        soon("it says nothing more", || refused(&host).is_empty()).await;
        assert_eq!((host.starts(), host.processes.count()), (2, 1));
        working.end().await;
        host.end();
    }
}

/// A worker ends in the middle of the start of a strict machine, held still or
/// running already. The next one goes on with that start: a machine that
/// lacks something once it runs is ended and not tried again, as its first
/// worker would have done it. One that lacks nothing runs, and is not ended
/// later for what it lacks then.
#[tokio::test]
async fn the_next_worker_goes_on_with_a_strict_start() {
    const NO_TABLE: &str = "disk root has no table";
    for (held, lacking) in [(true, true), (false, true), (true, false), (false, false)] {
        let name = format!("start-goes-on-{held}-{lacking}");
        let mut host = stopped(&name, true).await;
        host.within = Duration::from_secs(60);
        host.keeping(|keeping| match held {
            true => keeping.lacks = vec!["the module is not ready".into()],
            false => keeping.lacks_once_it_ran = vec![NO_TABLE.into()],
        });
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        let begun = if held { 1 } else { 2 };
        soon("it is started", || {
            (host.starts(), ran(&host)) == (2, begun)
        })
        .await;
        working.end().await;
        assert_eq!((host.processes.count(), refused(&host)), (1, String::new()));

        host.within = Duration::from_millis(600);
        let lacks = |some: bool| {
            if some {
                vec![NO_TABLE.into()]
            } else {
                Vec::new()
            }
        };
        host.keeping(|keeping| {
            keeping.lacks.clear();
            keeping.lacks_once_it_ran = lacks(lacking);
        });
        let working = host.work(BEFORE);
        if lacking {
            host.is_told(&["recovery=strict", NO_TABLE, "had begun to run", "stop it"])
                .await;
            soon("its vmm is ended", || host.processes.count() == 0).await;
            working.passes(10, &host).await;
            assert_ne!(host.phase(), Phase::Running, "{name}");
        } else {
            want(&host.local, phase_of(&name, Phase::Running)).await;
            working.end().await;
            host.keeping(|keeping| keeping.lacks_once_it_ran = lacks(true));
            let working = host.work(BEFORE);
            soon("it says so", || shows(&host).contains(NO_TABLE)).await;
            working.passes(10, &host).await;
            assert_eq!(host.processes.count(), 1, "{name}: it runs on");
            working.end().await;
            assert_eq!((host.starts(), ran(&host)), (2, 2), "{name}");
            host.end();
            continue;
        }
        assert_eq!((host.starts(), ran(&host)), (2, 2), "{name}");
        working.end().await;
        host.end();
    }
}

/// A strict machine that was seen protected at its start is over that start:
/// what it lacks from the next look on ends it no more.
#[tokio::test]
async fn a_strict_machine_seen_protected_once_runs_on() {
    let mut host = stopped("seen-protected", true).await;
    host.within = Duration::from_secs(1);
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it runs", || host.phase() == Phase::Running).await;
    host.keeping(|keeping| keeping.lacks = vec!["the module is gone".into()]);
    soon("it says so", || {
        host.wake();
        shows(&host).contains("the module is gone")
    })
    .await;
    tokio::time::sleep(host.within * 2).await;
    working.passes(5, &host).await;
    assert_eq!((host.processes.count(), refused(&host)), (1, String::new()));
    assert_eq!((host.phase(), host.starts()), (Phase::Running, 2));
    working.end().await;
    host.end();
}

/// The next worker lets a strict machine run that it found held at its start,
/// and the vmm never answers that. The start has its time and no more, and a
/// person's stop does not wait for that time.
#[tokio::test]
async fn a_start_gone_on_with_ends_in_its_time_or_with_a_stop() {
    for by_a_person in [false, true] {
        let name = format!("never-answers-{by_a_person}");
        let mut host = stopped(&name, true).await;
        host.within = Duration::from_secs(60);
        host.keeping(|keeping| keeping.lacks = vec!["the module is not ready".into()]);
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        soon("it is started held", || host.starts() == 2).await;
        working.end().await;
        assert_eq!((host.processes.count(), ran(&host)), (1, 1));

        host.within = match by_a_person {
            true => Duration::from_secs(3600),
            false => Duration::from_millis(600),
        };
        host.keeping(|keeping| {
            keeping.lacks.clear();
            keeping.silent_resume = true;
        });
        let working = host.work(BEFORE);
        soon("its vmm lets it run", || ran(&host) == 2).await;
        if by_a_person {
            host.stop().await;
        } else {
            host.is_told(&["does not say in time", "had begun to run", "stop it"])
                .await;
        }
        soon("its vmm is ended", || host.processes.count() == 0).await;
        working.passes(5, &host).await;
        assert_eq!((host.starts(), ran(&host)), (2, 2), "{name}");
        working.end().await;
        host.end();
    }
}

/// The disk of the server is full for longer than a start is tried otherwise:
/// the start is tried on, runs once there is room, and leaves no log behind of
/// the vmms that it did not run in.
#[tokio::test]
async fn a_start_that_cannot_be_written_down_is_tried_until_it_can() {
    let mut host = stopped("start-unwritten", true).await;
    let room = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let has_room = Arc::clone(&room);
    host.steps = Some(Refusing::when(move |name, text| {
        let has_room = has_room.load(std::sync::atomic::Ordering::SeqCst);
        !has_room && name == "held.json" && text.contains(AT_START)
    }));
    let tries = || {
        let spawned = &host.processes.starts.spawned;
        spawned.load(std::sync::atomic::Ordering::SeqCst)
    };
    let before = tries();
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it is tried on", || {
        host.wake();
        tries() > before + TRIES as usize + 1
    })
    .await;
    assert_eq!(ran(&host), 1);
    let logs = std::fs::read_dir(host.directory.path().join("vmm")).unwrap();
    let logs = logs.filter(|entry| {
        let path = entry.as_ref().unwrap().path();
        path.extension().is_some_and(|extension| extension == "log")
    });
    // The one the machine ran in first, and the present try.
    let logs = logs.count();
    assert!(logs <= 2, "{logs} logs");
    room.store(true, std::sync::atomic::Ordering::SeqCst);
    soon("it runs", || {
        host.wake();
        host.phase() == Phase::Running
    })
    .await;
    assert_eq!((host.starts(), ran(&host)), (2, 2));
    working.end().await;
    host.end();
}

/// The time is one for both halves of such a start: what the answer to the
/// resume took is not given again to the look at the running machine.
#[tokio::test]
async fn a_start_gone_on_with_has_its_time_once() {
    const HAS: Duration = Duration::from_secs(4);
    let mut host = stopped("one-time-for-both", true).await;
    host.within = Duration::from_secs(60);
    host.keeping(|keeping| keeping.lacks = vec!["the module is not ready".into()]);
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it is started held", || host.starts() == 2).await;
    working.end().await;

    host.within = HAS;
    host.keeping(|keeping| {
        keeping.lacks.clear();
        keeping.lacks_once_it_ran = vec!["root has no table".into()];
        keeping.resume_takes = HAS * 3 / 4;
    });
    let working = host.work(BEFORE);
    soon("its vmm lets it run", || ran(&host) == 2).await;
    let began = Instant::now();
    soon("its vmm is ended", || host.processes.count() == 0).await;
    let took = began.elapsed();
    assert!(took >= HAS * 3 / 4, "the resume was answered: {took:?}");
    assert!(took < HAS * 3 / 2, "the time began again: {took:?}");
    host.is_told(&["root has no table", "had begun to run"])
        .await;
    working.end().await;
    host.end();
}

/// The files that tell the worker after the end of this Linux that a machine
/// had memory here cannot be written: a strict machine is not started, since
/// that worker would start it from its disks. An ordinary one is.
#[tokio::test]
async fn a_strict_machine_is_not_started_when_its_end_would_not_be_known() {
    for (strict, file) in [(true, "held"), (true, "ended"), (false, "held")] {
        let name = format!("not-known-{strict}-{file}");
        let host = stopped(&name, strict).await;
        let working = host.work(BEFORE);
        working.passes(3, &host).await;
        let file = host.directory.path().join(format!("{file}.json"));
        std::fs::remove_file(&file).unwrap();
        std::fs::create_dir_all(file.join("in-the-way")).unwrap();
        host.wants(Phase::Running).await;
        if strict {
            soon("it says why", || {
                let why = refused(&host);
                why.contains("recovery=strict") && why.contains("would not be known")
            })
            .await;
            working.passes(5, &host).await;
            assert_eq!(ran(&host), 1, "{name}");
            soon("its vmm is ended", || host.processes.count() == 0).await;
        } else {
            want(&host.local, phase_of(&name, Phase::Running)).await;
        }
        std::fs::remove_dir_all(&file).unwrap();
        working.end().await;
        host.end();
    }
}
