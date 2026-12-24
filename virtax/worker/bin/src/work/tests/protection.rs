//! What a worker shows and does when a machine could not go on should its
//! host's Linux end now: the vmms here are stand-ins that say so.

use super::raised::{BEFORE, Host, NOW, again, soon};
use super::*;
use crate::waiting::Source;

const FULL: &str = "/keep has no room";

fn shows(host: &Host) -> String {
    crate::waiting::reason(&host.machine, Source::Unprotected).unwrap_or_default()
}

fn refused(host: &Host) -> String {
    crate::waiting::reason(&host.machine, Source::Worker).unwrap_or_default()
}

/// How many guests ran, each once in its vmm.
fn ran(host: &Host) -> usize {
    host.processes.starts.keeping.lock().unwrap().ran
}

/// A machine that is stopped, on a host whose worker is stopped too.
async fn stopped(machine: &str, strict: bool) -> Host {
    let host = Host::new(machine).await;
    host.local.label_strict(&host.machine, strict);
    let working = host.work(BEFORE);
    host.wants(Phase::Stopped).await;
    want(&host.local, phase_of(machine, Phase::Stopped)).await;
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
    host.wants(Phase::Stopped).await;
    want(&host.local, phase_of("full-keep", Phase::Stopped)).await;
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
    host.wants(Phase::Stopped).await;
    want(&host.local, phase_of("full-keep-strict", Phase::Stopped)).await;
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("full-keep-strict", Phase::Running)).await;
    working.passes(5, &host).await;
    assert_eq!((ran(&host), shows(&host)), (2, String::new()));
    working.end().await;
    host.end();
}

/// Nor does a vmm whose gate is another owner's.
#[tokio::test]
async fn a_strict_machine_is_not_given_to_a_vmm_whose_gate_is_another_owners() {
    let host = stopped("gate-other", true).await;
    host.local.owns(&host.machine, 3);
    host.keeping(|keeping| keeping.gate_is = Some(4));
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    soon("it says why", || refused(&host).contains("owner 4's")).await;
    working.passes(20, &host).await;
    assert_eq!(ran(&host), 1, "only before this start");
    working.end().await;
    host.end();
}

/// The gate of the vmm is closed for a strict machine after it is told to
/// keep it and before it has it, under the number that the cluster gives.
/// Without a number, and for an ordinary machine, no gate is closed.
#[tokio::test]
async fn a_strict_machine_is_given_to_a_vmm_whose_gate_is_closed() {
    let cases = [
        (
            "gate-strict",
            true,
            Some(3),
            vec!["keep", "close 3", "take"],
        ),
        ("gate-no-number", true, None, vec!["keep", "take"]),
        ("gate-ordinary", false, Some(3), vec!["take"]),
    ];
    for (name, strict, number, wanted) in cases {
        let host = stopped(name, strict).await;
        if let Some(number) = number {
            host.local.owns(&host.machine, number);
        }
        host.keeping(|keeping| keeping.steps.clear());
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        want(&host.local, phase_of(name, Phase::Running)).await;
        host.keeping(|keeping| assert_eq!(keeping.steps, wanted, "{name}"));
        working.end().await;
        host.end();
    }
}

/// A vmm that does not close its gate gets no strict machine, and the machine
/// says why: what it sends could leave before it is saved.
#[tokio::test]
async fn a_strict_machine_is_not_given_to_a_vmm_that_does_not_close_its_gate() {
    let cases = [
        (
            "gate-old",
            Status::unimplemented("no such call"),
            "without a gate",
        ),
        (
            "gate-taken",
            Status::failed_precondition("it has a machine"),
            "it has a machine",
        ),
    ];
    for (name, refuses, says) in cases {
        let host = stopped(name, true).await;
        host.local.owns(&host.machine, 3);
        host.keeping(|keeping| {
            keeping.gate_refuses = Some(refuses);
            keeping.steps.clear();
        });
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        soon("it says why", || {
            let why = refused(&host);
            why.contains("recovery=strict") && why.contains(says)
        })
        .await;
        working.passes(20, &host).await;
        assert_eq!(ran(&host), 1, "{name}: only before this start");
        host.keeping(|keeping| assert!(!keeping.steps.contains(&"take".to_owned()), "{name}"));
        soon("no vmm is left of a try", || host.processes.count() == 0).await;
        working.end().await;
        host.end();
    }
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
            soon("it says why", || refused(&host).contains(word)).await;
            let more = if late { 1 } else { 0 };
            assert_eq!(ran(&host), 1 + more, "{name}");
            soon("its vmm is ended", || host.processes.count() == 0).await;
            assert_ne!(host.phase(), Phase::Running, "{name}");
            // What it lacked comes in time: it runs, after a stop.
            host.keeping(|keeping| *keeping = FakeKeeping::default());
            host.wants(Phase::Stopped).await;
            want(&host.local, phase_of(&name, Phase::Stopped)).await;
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
/// protection back.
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
    for phase in [Phase::Paused, Phase::Running] {
        let before = crate::waiting::told(&host.machine).len();
        host.wants(phase).await;
        want(&host.local, phase_of("lost-later", phase)).await;
        soon("it is told again", || {
            crate::waiting::told(&host.machine)[before..].contains(&Some(says.clone()))
        })
        .await;
    }
    working.end().await;
    crate::waiting::forget(&host.machine);
    let working = host.work(BEFORE);
    soon("it says so still", || shows(&host) == says).await;
    assert_eq!((host.starts(), host.processes.count()), (1, 1), "it runs");
    host.keeping(|keeping| keeping.lacks.clear());
    soon("it says nothing more", || {
        host.wake();
        shows(&host).is_empty()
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

/// The host's Linux ends under a machine that ran unprotected: started again
/// from its disks, it says what it had lacked.
#[tokio::test]
async fn a_machine_started_again_says_what_it_had_lacked() {
    let host = Host::new("lacked").await;
    host.keeping(|keeping| keeping.lacks = vec![FULL.into()]);
    let working = host.work(BEFORE);
    soon("it says so", || !shows(&host).is_empty()).await;
    working.passes(2, &host).await;
    working.end().await;
    host.lose_the_vmms();
    host.keeping(|keeping| keeping.lacks.clear());
    let working = host.work_with(Some(host.records(NOW, true)), &host.local);
    soon("it says why", || {
        again(&host).contains(&format!(
            "was not brought back; it was not protected: {FULL}, "
        ))
    })
    .await;
    working.end().await;
    host.end();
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
/// starts no strict machine.
#[tokio::test]
async fn a_host_that_keeps_no_machine_starts_no_strict_one() {
    let host = stopped("keeps-none", true).await;
    let worker = host
        .worker(&host.local, &Sockets::default())
        .with_raised(Some(host.records(BEFORE, false)));
    let mut hand = super::giving_up::hand(&worker.shared);
    let wanted = host.local.state().machines[&host.machine].clone();
    let socket = Path::new("/nothing-listens-here");
    let why = hand
        .keep_strictly(&host.machine, &wanted, socket)
        .await
        .unwrap_err();
    assert!(why.to_string().contains("this server keeps no machine"));
    host.local.label_strict(&host.machine, false);
    let kept = hand.keep_strictly(&host.machine, &wanted, socket).await;
    assert!(kept.unwrap().is_none());
    hand.running = None;
    host.end();
}
