//! What a worker started again does not do before it knows enough: before its
//! view of the cluster follows, and before the vmm of the machine has said what
//! it holds or is seen to be gone. Each kind of step that cannot be undone is
//! here once with a view that does not follow, and once with a vmm that says
//! nothing; what is not here is in `raised`, `older` and `two_workers::late`.

use super::raised::{BEFORE, Host, NOW, OLDER, soon};
use super::*;
use crate::link;
use crate::waiting::Source;

const FOR_GOOD: &str = "\"for_good\":true";

impl Host {
    fn is_not_known(&self) -> String {
        crate::waiting::reason(&self.machine, Source::Unknown).unwrap_or_default()
    }

    /// Whether the vmm of the machine says what it holds, from now on.
    fn says_what_it_holds(&self, says: bool) {
        let mut unsaid = self.processes.starts.unsaid.lock().unwrap();
        match says {
            true => unsaid.remove(&self.machine.0),
            false => unsaid.insert(self.machine.0.clone()),
        };
    }

    /// The phase of the machine as its vmm has it.
    fn in_its_vmm(&self) -> Option<i32> {
        let running = self.processes.running.lock().unwrap();
        running.values().find_map(|(_, vmm)| {
            let held = vmm.0.lock().unwrap();
            let holding = held.holding.as_ref();
            holding
                .filter(|(held, _)| held.id == self.machine.0)
                .map(|(_, phase)| *phase)
        })
    }

    fn vmms_told_to_end(&self) -> usize {
        self.processes.ended_within.lock().unwrap().len()
    }

    /// Whether it is written that a machine here is over for good.
    fn writes_for_good(&self) -> bool {
        let file = self.directory.path().join("ended.json");
        let text = std::fs::read_to_string(file).unwrap_or_default();
        text.replace(' ', "").contains(FOR_GOOD)
    }

    /// The cluster has given the machine and its disk to `worker`.
    fn is_given_to(&self, worker: &str) {
        self.local
            .change(|state| {
                let machine = state.machines.get_mut(&self.machine).unwrap();
                (machine.on, machine.arriving) = (Some(worker.into()), None);
                let volume = VolumeName::from(self.volume());
                let disk = state.volumes.get_mut(&volume).unwrap();
                (disk.open, disk.held) = (Some(worker.into()), Some(worker.into()));
            })
            .unwrap();
    }

    /// This worker has said that the machine runs here, with its disk, and the
    /// cluster has neither taken nor refused it.
    fn says_that_it_is_here(&self) {
        let (id, node) = (self.machine.clone(), self.local.node().clone());
        let volume = VolumeName::from(self.volume());
        self.local.says_itself(move |state| {
            let machine = state.machines.get_mut(&id).unwrap();
            (machine.on, machine.arriving) = (Some(node.clone()), None);
            machine.moving = None;
            machine.phase = Phase::Running;
            let disk = state.volumes.get_mut(&volume).unwrap();
            (disk.open, disk.held) = (Some(node.clone()), Some(node.clone()));
        });
    }

    /// Has the worker before have ended in the middle of a strict start.
    fn is_at_its_start(&self) {
        self.local.label_strict(&self.machine, true);
        let file = self.directory.path().join("held.json");
        let mut held: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&file).unwrap()).unwrap();
        let machine = held.get_mut(&self.machine.0);
        machine.expect("the machine is held")["strict_start"] = true.into();
        std::fs::write(file, held.to_string()).unwrap();
    }
}

/// A plain restart of the worker, with no crash before it and no file of any
/// machine: the machine runs on under an older view that has it elsewhere,
/// stopped or not at all, and nothing is ended, let go or started.
#[tokio::test]
async fn a_restart_in_an_older_view_touches_no_machine_that_runs() {
    for what in OLDER {
        let host = Host::new(&format!("plain-restart-{what}")).await;
        let socket = host.socket();
        let agreed = host.older(what);
        let working = host.work(BEFORE);
        working.passes(10, &host).await;
        assert_eq!(host.socket(), socket, "{what}: it runs on");
        assert_eq!(host.vmms_told_to_end(), 0, "{what}");
        assert_eq!(host.let_go(), [""; 0], "{what}: its disks stay here");
        assert!(host.has(&working), "{what}: its record stays");
        assert!(working.is_reached(&host), "{what}: it is reached");
        let waits = host
            .is_not_known()
            .contains("view of the cluster to catch up");
        assert_eq!(waits, what == "stopped", "{what}: {}", host.is_not_known());
        host.follows(agreed);
        working.passes(10, &host).await;
        assert_eq!((host.starts(), host.socket()), (1, socket), "{what}");
        assert_eq!((host.vmms_told_to_end(), host.phase()), (0, Phase::Running));
        assert_eq!((host.is_not_known(), host.told()), Default::default());
        working.end().await;
        host.end();
    }
}

/// A person paused the machine, and the older view is from before that: it is
/// not let run again.
#[tokio::test]
async fn an_older_view_lets_no_paused_machine_run() {
    let host = Host::new("paused-since").await;
    let working = host.work(BEFORE);
    host.wants(Phase::Paused).await;
    want(&host.local, phase_of("paused-since", Phase::Paused)).await;
    working.end().await;
    let agreed = (*host.local.state()).clone();
    host.local.behind(true);
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.wanted, machine.phase) = (Phase::Running, Phase::Running);
        })
        .unwrap();
    let paused = Some(i32::from(machine::Phase::Paused));
    let working = host.work(BEFORE);
    working.passes(10, &host).await;
    assert_eq!(host.in_its_vmm(), paused);
    assert!(host.is_not_known().contains("view of the cluster"));
    host.follows(agreed);
    working.passes(10, &host).await;
    assert_eq!((host.in_its_vmm(), host.phase()), (paused, Phase::Paused));
    assert_eq!(host.is_not_known(), "");
    host.wants(Phase::Running).await;
    want(&host.local, phase_of("paused-since", Phase::Running)).await;
    working.end().await;
    host.end();
}

/// The worker finds a machine that came back and says that it is here, and the
/// cluster, which has it on another worker, has not refused that yet. Until
/// then the worker's view shows its own word as if it were agreed. It counts
/// for nothing: the machine is ended while the word is on its way still, and
/// the storage server is told whose the disk is. So is a paused one. What came
/// back of it is from before the crash, and the other worker may have written
/// its disk since: it is no still copy, which could go on here later.
#[tokio::test]
async fn a_workers_own_word_does_not_make_a_machine_its_own() {
    for paused in [false, true] {
        let host = Host::new(&format!("own-word-{paused}")).await;
        if paused {
            let working = host.work(BEFORE);
            host.wants(Phase::Paused).await;
            want(&host.local, phase_of(&host.machine.0, Phase::Paused)).await;
            working.end().await;
        }
        host.write(&host.record());
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                (machine.wanted, machine.phase) = (Phase::Running, Phase::Running);
            })
            .unwrap();
        host.is_given_to("worker-1");
        host.says_that_it_is_here();
        let working = host.work(NOW);
        let ask = wire::asked::Ask::Volume(wire::AskVolume {
            volume: host.volume(),
        });
        let heard = &working.shared.parts.link.heard;
        let answered = link::answered_for_test(&*host.local, heard, ask).await;
        let Some(wire::answered::To::Volume(answered)) = answered else {
            panic!("it knows the disk");
        };
        assert_eq!(answered.volume.unwrap().open.as_deref(), Some("worker-1"));
        soon("it is ended", || host.processes.count() == 0).await;
        soon("the file is gone", || !host.file().exists()).await;
        for refused in [false, true] {
            if refused {
                host.local.refuses_what_it_said();
            }
            working.passes(10, &host).await;
            let case = format!("paused: {paused}, refused: {refused}");
            assert_eq!(host.in_its_vmm(), None, "{case}");
            assert_eq!(host.starts(), 1, "{case}");
            assert!(!working.is_reached(&host));
        }
        working.end().await;
        host.end();
    }
}

/// A person paused the machine before the server's Linux ended. While the
/// server was down it was brought to another worker, which does not say that it
/// runs there, and then it is this worker's again. What came back of it here is
/// from before the crash and never goes on: it starts from its disks.
#[tokio::test]
async fn a_paused_machine_that_was_elsewhere_since_the_crash_starts_from_its_disks() {
    let host = Host::new("paused-and-elsewhere").await;
    let working = host.work(BEFORE);
    host.wants(Phase::Paused).await;
    want(&host.local, phase_of(&host.machine.0, Phase::Paused)).await;
    working.end().await;
    let older = host.socket();
    host.write(&host.record());
    host.is_given_to("worker-1");
    let working = host.work(NOW);
    working.passes(10, &host).await;
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.on = Some("worker-0".into());
            (machine.wanted, machine.phase) = (Phase::Running, Phase::Stopped);
            let volume = VolumeName::from(host.volume());
            let disk = state.volumes.get_mut(&volume).unwrap();
            (disk.open, disk.held) = (None, None);
        })
        .unwrap();
    let running = Some(i32::from(machine::Phase::Running));
    soon("it runs here", || {
        host.wake();
        (host.in_its_vmm(), host.phase()) == (running, Phase::Running)
    })
    .await;
    assert_ne!(host.socket(), older, "it is not what came back");
    assert_eq!(host.starts(), 2);
    working.end().await;
    host.end();
}

/// The cluster had only just given the machine to this worker as its Linux
/// ended, or had not heard yet that it runs. Until it has agreed that it runs
/// here it may give it back without this worker: so long the file stays, which
/// tells that the machine came back, and it is ended when that happens. Once
/// it is agreed the file goes.
#[tokio::test]
async fn a_machine_that_came_back_is_marked_until_the_cluster_has_it_here() {
    for (on_its_way, given_back) in [(true, true), (true, false), (false, true), (false, false)] {
        let host = Host::new(&format!("marked-{on_its_way}-{given_back}")).await;
        host.write(&host.record());
        host.local.drop_transitions(true);
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                match on_its_way {
                    true => machine.arriving = Some("worker-1".into()),
                    false => machine.phase = Phase::Stopped,
                }
            })
            .unwrap();
        host.says_that_it_is_here();
        let working = host.work(NOW);
        working.passes(10, &host).await;
        assert!(host.file().exists(), "whose it is has not been agreed");
        assert_eq!((host.processes.count(), host.told()), (1, String::new()));
        assert!(working.is_reached(&host), "it is reached meanwhile");
        if given_back {
            host.is_given_to("worker-1");
            soon("it is ended", || host.processes.count() == 0).await;
        } else {
            host.local.drop_transitions(false);
            host.local
                .change(|state| {
                    let machine = state.machines.get_mut(&host.machine).unwrap();
                    (machine.arriving, machine.phase) = (None, Phase::Running);
                })
                .unwrap();
        }
        soon("the file is gone", || !host.file().exists()).await;
        working.passes(5, &host).await;
        assert_eq!(host.processes.count(), usize::from(!given_back));
        assert_eq!(host.starts(), 1, "{on_its_way} {given_back}");
        working.end().await;
        host.end();
    }
}

/// A worker from before this one wrote that a machine had not come here from
/// another worker when it was ended for good, and did not ask whether its view
/// followed the cluster. That is not taken for known: the machine had only
/// just come, so it stands still, and is not carried on as one that comes here
/// anew.
#[tokio::test]
async fn an_older_workers_word_that_a_machine_did_not_come_here_is_not_known() {
    let host = Host::new("older-word").await;
    host.over_for_good("its vmm ended it");
    let file = host.directory.path().join("ended.json");
    let past = std::fs::read_to_string(&file).unwrap();
    assert!(past.contains("\"came\":false"), "{past}");
    std::fs::write(&file, past.replace("\"came\"", "\"arriving\"")).unwrap();
    host.lose_the_vmms();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.arriving = Some("worker-1".into());
        })
        .unwrap();
    let working = host.work(NOW);
    host.is_told(&["its vmm ended it", "stop it"]).await;
    working.passes(5, &host).await;
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}

/// A machine is on its way here, and the cluster has not answered yet that it
/// arrived: it takes that word, so nothing is done to the machine for what the
/// cluster has of it still.
#[tokio::test]
async fn a_machine_on_its_way_here_waits_for_the_word_that_it_arrived() {
    let host = Host::new("own-word-arrives").await;
    host.write(&host.record());
    host.is_given_to("worker-1");
    let node = host.local.node().clone();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.moving = Some(node.clone());
        })
        .unwrap();
    host.says_that_it_is_here();
    let working = host.work(NOW);
    working.passes(10, &host).await;
    assert_eq!((host.processes.count(), host.vmms_told_to_end()), (1, 0));
    assert!(host.file().exists());
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.on, machine.moving) = (Some(node.clone()), None);
        })
        .unwrap();
    host.local.refuses_what_it_said();
    soon("the file is gone", || !host.file().exists()).await;
    working.passes(5, &host).await;
    assert_eq!((host.processes.count(), host.vmms_told_to_end()), (1, 0));
    assert_eq!((host.starts(), host.told()), (1, String::new()));
    working.end().await;
    host.end();
}

/// So it is with a paused one, which the worker's view shows as this worker's
/// and wanted running by its own word alone: the worker that it comes from may
/// have it still, so it is let run only once the cluster has agreed that it is
/// here.
#[tokio::test]
async fn a_paused_machine_on_its_way_here_runs_once_it_is_agreed_that_it_arrived() {
    let host = Host::new("own-word-arrives-paused").await;
    let working = host.work(BEFORE);
    host.wants(Phase::Paused).await;
    want(&host.local, phase_of(&host.machine.0, Phase::Paused)).await;
    working.end().await;
    host.write(&host.record());
    host.is_given_to("worker-1");
    let node = host.local.node().clone();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.wanted, machine.phase) = (Phase::Running, Phase::Running);
            machine.moving = Some(node.clone());
        })
        .unwrap();
    host.says_that_it_is_here();
    let working = host.work(NOW);
    working.passes(10, &host).await;
    let paused = Some(i32::from(machine::Phase::Paused));
    assert_eq!((host.in_its_vmm(), host.vmms_told_to_end()), (paused, 0));
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            (machine.on, machine.moving) = (Some(node.clone()), None);
        })
        .unwrap();
    host.local.refuses_what_it_said();
    let running = Some(i32::from(machine::Phase::Running));
    soon("it is let run", || host.in_its_vmm() == running).await;
    assert_eq!((host.starts(), host.vmms_told_to_end()), (1, 0));
    working.end().await;
    host.end();
}

/// That a machine is over for good is taken back by a person's stop, and not
/// by one that an older view shows.
#[tokio::test]
async fn an_older_view_frees_no_machine_that_is_over_for_good() {
    for what in OLDER {
        let host = Host::new(&format!("over-older-{what}")).await;
        host.over_for_good("it had begun to run and was ended");
        host.lose_the_vmms();
        let agreed = host.older(what);
        let working = host.work(BEFORE);
        working.passes(10, &host).await;
        assert!(host.writes_for_good(), "{what}");
        host.follows(agreed);
        host.is_told(&["had begun to run", "stop it"]).await;
        working.passes(10, &host).await;
        assert_eq!((host.starts(), host.processes.count()), (1, 0), "{what}");
        working.end().await;
        host.end();
    }
}

/// The worker before ended in the middle of the machine's start. While its vmm
/// does not say what it holds, it is not written that the machine is over: it
/// runs, and goes on once the vmm answers.
#[tokio::test]
async fn a_healthy_machine_at_its_start_is_not_over_while_its_vmm_says_nothing() {
    let host = Host::new("starts-in-silence").await;
    host.is_at_its_start();
    host.says_what_it_holds(false);
    let working = host.work(BEFORE);
    working.passes(10, &host).await;
    assert!(!host.writes_for_good(), "whether it is over is not known");
    assert_eq!((host.processes.count(), host.vmms_told_to_end()), (1, 0));
    host.says_what_it_holds(true);
    host.wake();
    soon("it is reached", || working.is_reached(&host)).await;
    working.passes(10, &host).await;
    assert!(!host.writes_for_good(), "it runs");
    assert_eq!((host.processes.count(), host.vmms_told_to_end()), (1, 0));
    assert_eq!((host.starts(), host.phase()), (1, Phase::Running));
    assert_eq!((host.told(), host.is_not_known()), Default::default());
    working.end().await;
    host.end();
}

/// The vmm of a machine at its start is gone. That it is over for good is
/// written once the view follows, and then it stands still.
#[tokio::test]
async fn a_machine_gone_at_its_start_is_over_once_the_view_follows() {
    let host = Host::new("gone-at-its-start").await;
    host.is_at_its_start();
    host.lose_the_vmms();
    host.local.behind(true);
    let working = host.work(BEFORE);
    working.passes(10, &host).await;
    assert!(!host.writes_for_good(), "not in a view that may be older");
    assert_eq!(host.starts(), 1);
    host.local.behind(false);
    host.is_told(&["may have been ended after it had begun to run", "stop it"])
        .await;
    working.passes(5, &host).await;
    assert!(host.writes_for_good());
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}

/// A person stops a machine whose vmm says nothing: the cluster is not told
/// that it is stopped, the person is told what it waits for, and it is stopped
/// once the vmm answers.
#[tokio::test]
async fn a_stop_waits_for_the_vmm_of_its_machine_and_says_so() {
    let host = Host::new("stopped-in-silence").await;
    host.says_what_it_holds(false);
    let working = host.work(BEFORE);
    host.wants(Phase::Stopped).await;
    working.passes(10, &host).await;
    assert_eq!((host.processes.count(), host.vmms_told_to_end()), (1, 0));
    assert_ne!(host.phase(), Phase::Stopped, "it runs");
    assert_eq!(host.let_go(), [""; 0]);
    let why = host.is_not_known();
    for word in ["not known yet: ", "does not say which machine"] {
        assert!(why.contains(word), "{why}");
    }
    host.says_what_it_holds(true);
    host.stop().await;
    soon("its vmm is ended", || host.processes.count() == 0).await;
    assert_eq!((host.is_not_known(), host.starts()), (String::new(), 1));
    working.end().await;
    host.end();
}

/// A vmm that says nothing holds up its own machine and no stop of another,
/// whether that one runs or is gone. The one in it is not touched.
#[tokio::test]
async fn a_stop_does_not_wait_for_the_vmm_of_another_machine() {
    for gone in [false, true] {
        let host = Host::new(&format!("beside-a-silent-one-{gone}")).await;
        let working = host.work(BEFORE);
        let other = format!("the-silent-one-{gone}");
        host.create(&other, "10.64.0.4").await;
        let its = working.sockets.read().unwrap()[&MachineId::from(other.as_str())].clone();
        let mine = working.sockets.read().unwrap()[&host.machine].clone();
        working.end().await;
        if gone {
            let (stop, _) = host
                .processes
                .running
                .lock()
                .unwrap()
                .remove(&mine)
                .unwrap();
            stop.cancel();
            soon("its socket is gone", || !mine.exists()).await;
        }
        host.processes
            .starts
            .unsaid
            .lock()
            .unwrap()
            .insert(other.clone());
        let working = host.work(BEFORE);
        host.wants(Phase::Stopped).await;
        soon("it is stopped", || {
            let state = host.local.state();
            let machine = &state.machines[&host.machine];
            machine.phase == Phase::Stopped && machine.on.is_none()
        })
        .await;
        working.passes(5, &host).await;
        let running: Vec<PathBuf> = host
            .processes
            .running
            .lock()
            .unwrap()
            .keys()
            .cloned()
            .collect();
        assert_eq!(running, [its], "{gone}: the other one runs on");
        assert!(!host.let_go().contains(&format!("{other}.root")), "{gone}");
        assert_eq!(host.is_not_known(), "", "{gone}");
        working.end().await;
        host.end();
    }
}

/// A server that comes back alone, as with the others off or its network cut:
/// its view follows none for as long as there is no leader. What runs there
/// runs on and is reached, no vmm is ended and nothing is let go. A machine
/// that does not run is not started, and says why.
#[tokio::test]
async fn without_a_leader_what_runs_runs_on_and_is_reached() {
    for boot in [BEFORE, NOW] {
        let name = |what: &str| format!("alone-{what}-{}", boot == NOW);
        let host = Host::new(&name("runs")).await;
        let working = host.work(BEFORE);
        let off = MachineId::from(name("off").as_str());
        host.create(&off.0, "10.64.0.4").await;
        let gone = working.sockets.read().unwrap()[&off].clone();
        working.end().await;
        let (stop, _) = host
            .processes
            .running
            .lock()
            .unwrap()
            .remove(&gone)
            .unwrap();
        stop.cancel();
        soon("its socket is gone", || !gone.exists()).await;
        if boot == NOW {
            host.write(&host.record());
        }
        let (socket, starts) = (host.socket(), host.starts());
        host.local.behind(true);
        let working = host.work(boot);
        for _ in 0..6 {
            working.passes(5, &host).await;
            assert_eq!(host.socket(), socket, "it runs on");
            assert!(working.is_reached(&host) && working.says_that_it_runs(&host));
            assert_eq!(host.in_its_vmm(), Some(machine::Phase::Running.into()));
        }
        assert_eq!((host.vmms_told_to_end(), host.starts()), (0, starts));
        assert_eq!(host.let_go(), [""; 0]);
        let waits = crate::waiting::told(&off);
        let waits: Vec<&String> = waits.iter().flatten().collect();
        assert!(
            waits
                .iter()
                .any(|why| why.contains("view of the cluster to catch up")),
            "{waits:?}"
        );
        host.local.behind(false);
        soon("the other one starts", || host.starts() == starts + 1).await;
        assert_eq!(host.phase(), Phase::Running);
        working.end().await;
        host.end();
    }
}

/// Another worker sends a machine here and says at which position it saw that
/// agreed. This worker's view is older and stays so: it waits for the position,
/// and then refuses, also where the older view has the machine coming here from
/// an earlier move. Nothing is made for the machine.
#[tokio::test]
async fn a_request_from_a_later_position_is_refused_in_an_older_view() {
    use crate::proto::workers_server::Workers;
    let host = Host::new("asked-in-an-older-view").await;
    let coming = MachineId::from("coming-in-an-older-view");
    host.local
        .change(|state| {
            let mut machine = state.machines[&host.machine].clone();
            (machine.on, machine.moving) = (Some("worker-1".into()), Some("worker-0".into()));
            (machine.disks, machine.regions) = (Vec::new(), Vec::new());
            state.machines.insert(coming.clone(), machine);
        })
        .unwrap();
    host.local.behind(true);
    let (peers, asked) = crate::peers::peers();
    let working = host.work_asked(Some(host.records(BEFORE, false)), &host.local, Some(asked));
    working.passes(2, &host).await;
    let began = Instant::now();
    let refused = peers
        .expect(tonic::Request::new(crate::proto::ExpectRequest {
            machine: coming.0.clone(),
            from: "worker-1".into(),
            position: host.local.position() + 1000,
            ..crate::proto::ExpectRequest::default()
        }))
        .await
        .expect_err("the older view says nothing of this move");
    assert!(began.elapsed() >= CATCHING_UP, "it waits for the position");
    let why = refused.message();
    assert!(why.contains("view of the cluster to catch up"), "{why}");
    assert!(lock(&working.shared.expecting).is_empty());
    assert_eq!(host.processes.count(), 1, "no vmm is taken for it");
    working.end().await;
    host.end();
}

/// The machine moved here, and what was sent of it is called off by the worker
/// it came from. In an older view it is not here yet: that it came here with
/// its memory is not forgotten for that, since it would be started from its
/// disks then.
#[tokio::test]
async fn an_older_view_does_not_forget_that_a_machine_arrived() {
    use crate::proto::workers_server::Workers;
    let host = Host::new("arrived-before").await;
    host.lose_the_vmms();
    std::fs::remove_file(host.directory.path().join("held.json")).unwrap();
    let kept = serde_json::json!([host.machine.0]).to_string();
    std::fs::write(host.directory.path().join("arriving.json"), kept).unwrap();
    host.local
        .change(|state| {
            let machine = state.machines.get_mut(&host.machine).unwrap();
            machine.arriving = Some("worker-1".into());
        })
        .unwrap();
    let agreed = host.older("elsewhere");
    let (peers, asked) = crate::peers::peers();
    let working = host.work_asked(Some(host.records(BEFORE, false)), &host.local, Some(asked));
    let arrived = || lock(&working.shared.arriving).contains(&host.machine);
    assert!(arrived());
    working.passes(5, &host).await;
    assert!(arrived(), "not for what an older view says");
    let forget = crate::proto::ForgetRequest {
        attempt: String::new(),
        machine: host.machine.0.clone(),
        from: "worker-1".into(),
    };
    peers.forget(tonic::Request::new(forget)).await.unwrap();
    working.passes(5, &host).await;
    assert!(arrived(), "nor when what was sent is called off");
    host.follows(agreed);
    working.passes(5, &host).await;
    assert!(arrived(), "the machine is here");
    assert_eq!(host.starts(), 1);
    working.end().await;
    host.end();
}

/// The vmms found at the start of a worker are asked all at once what they
/// hold: any number of them that do not answer takes no longer than one.
#[tokio::test]
async fn a_worker_that_starts_waits_for_one_vmm_that_says_nothing_at_most() {
    let host = Host::new("behind-many-silent").await;
    let folder = host.directory.path().join("vmm");
    let silent = (0..5).map(|number| folder.join(format!("a-{number}.sock")));
    let silent: Vec<_> = silent
        .map(|socket| std::os::unix::net::UnixListener::bind(socket).unwrap())
        .collect();
    let began = Instant::now();
    let working = host.work(BEFORE);
    soon("it is reached", || working.is_reached(&host)).await;
    let took = began.elapsed();
    assert!(took >= ASKING, "they were asked: {took:?}");
    assert!(took < 3 * ASKING, "one after the other: {took:?}");
    drop(silent);
    working.end().await;
    host.end();
}

/// The worker before was set up to keep its machines and this one is not: a
/// spare vmm of it would keep the machine it is given all the same, and is
/// ended. Any other is used as ever.
#[tokio::test]
async fn a_spare_vmm_that_would_keep_its_machine_is_ended_when_keeping_is_off() {
    for to_keep in [true, false] {
        let host = Host::new(&format!("spare-{to_keep}")).await;
        let spare = host.directory.path().join("vmm").join("vmm-spare.sock");
        host.processes.spawn(&spare).unwrap();
        soon("it listens", || crate::vmm::listened(&spare)).await;
        let of_a_keeper = &host.processes.starts.to_keep;
        of_a_keeper.store(to_keep, std::sync::atomic::Ordering::SeqCst);
        let working = host.work_with(None, &host.local);
        working.passes(3, &host).await;
        let spares = lock(&working.shared.spares).clone();
        let (left, vmms) = match to_keep {
            true => (Vec::new(), 1),
            false => (vec![spare], 2),
        };
        assert_eq!((spares, host.processes.count()), (left, vmms), "{to_keep}");
        working.end().await;
        host.end();
    }
}

/// No machine is started here while a vmm does not say which one it has. One
/// that is to start says so, once and not at every look, and starts when that
/// vmm has answered.
#[tokio::test]
async fn a_start_that_waits_for_the_vmm_of_another_machine_says_so() {
    let host = Host::new("starts-beside-a-silent-one").await;
    let working = host.work(BEFORE);
    host.create("silent-beside-a-start", "10.64.0.4").await;
    host.stop().await;
    working.end().await;
    let starts = host.starts();
    let unsaid = &host.processes.starts.unsaid;
    let other = String::from("silent-beside-a-start");
    unsaid.lock().unwrap().insert(other.clone());
    let working = host.work(BEFORE);
    host.wants(Phase::Running).await;
    let word = "no machine is started here until it answers or has ended";
    soon("it says so", || host.is_not_known().contains(word)).await;
    let told = crate::waiting::told(&host.machine).len();
    working.passes(10, &host).await;
    assert_eq!(crate::waiting::told(&host.machine).len(), told, "once");
    assert_eq!(host.starts(), starts);
    unsaid.lock().unwrap().remove(&other);
    host.wake();
    want(
        &host.local,
        phase_of("starts-beside-a-silent-one", Phase::Running),
    )
    .await;
    assert_eq!(
        (host.starts(), host.is_not_known()),
        (starts + 1, "".into())
    );
    working.end().await;
    host.end();
}
