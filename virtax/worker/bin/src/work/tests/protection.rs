//! What a worker shows and does when a machine could not go on should its
//! host's Linux end now: the vmms here are stand-ins that say so.

use super::raised::{BEFORE, Host, NOW, again, built_there, soon};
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
            host.wants(Phase::Stopped).await;
            want(&host.local, phase_of(&name, Phase::Stopped)).await;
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
/// whether it runs counts as that it ran.
#[tokio::test]
async fn a_strict_machine_that_ran_and_was_ended_is_not_tried_again_by_itself() {
    for silent in [false, true] {
        let name = format!("ran-and-ended-{silent}");
        let host = stopped(&name, true).await;
        host.keeping(|keeping| match silent {
            true => keeping.silent_resume = true,
            false => keeping.lacks_once_it_ran = vec!["disk root has no table".into()],
        });
        let working = host.work(BEFORE);
        host.wants(Phase::Running).await;
        let word = match silent {
            true => "does not say in time that it runs",
            false => "disk root has no table",
        };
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

        host.keeping(|keeping| {
            (keeping.silent_resume, keeping.lacks_once_it_ran) = Default::default();
        });
        let working = host.work(NOW);
        host.wants(Phase::Stopped).await;
        want(&host.local, phase_of(&name, Phase::Stopped)).await;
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

/// The time a start has ends the look at the running machine too, however
/// well it goes until then.
#[tokio::test]
async fn a_start_takes_no_longer_than_it_has() {
    let host = Host::new("no-longer").await;
    let (long, short) = (Duration::from_secs(3600), Duration::from_millis(300));
    let socket = host.socket();
    let looked = crate::work::protection::protected(&socket, long, Instant::now() + short);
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
    let working = host.work(BEFORE);
    soon("it says so still", || shows(&host) == says).await;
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
    let worker = host.worker(
        &host.local,
        &Sockets::default(),
        Some(host.records(BEFORE, false)),
    );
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
        host.wants(Phase::Stopped).await;
        want(&host.local, phase_of(&name, Phase::Stopped)).await;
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
