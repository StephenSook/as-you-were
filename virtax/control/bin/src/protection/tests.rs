use virtax_cluster::proto::{Arriving, Health};
use virtax_cluster::state::Members;

use super::*;
use crate::turns::tests::{has, step, worker};

const W: &str = "worker-2";
/// How far the cluster had come as the worker began to ask its machines, and
/// how far it is now.
const ASKED_AT: u64 = 90;
const NOW: u64 = 100;
/// Where the workers are.
const AT: &str = "192.0.2.2";

fn machine(id: &str, name: &str, on: &str, phase: Phase) -> Placed {
    let mut placed = Placed {
        id: id.to_owned(),
        name: name.to_owned(),
        on: Some(on.to_owned()),
        ..Default::default()
    };
    placed.set_phase(phase);
    placed.set_wanted(phase);
    placed
}

/// A control node that has come as far as [`NOW`], of a cluster with two
/// machines on the worker that hold their memory, one that is stopped there,
/// and one elsewhere.
struct Control {
    at: u64,
    state: State,
    turns: Turns,
    leads: bool,
    shown: &'static str,
}

fn cluster() -> Control {
    let mut state = crate::machines_held::with(
        Default::default(),
        vec![
            machine("mch_1", "web", W, Phase::Running),
            machine("mch_2", "", W, Phase::Paused),
            machine("mch_3", "off", W, Phase::Stopped),
            machine("mch_4", "away", "worker-3", Phase::Running),
        ],
    );
    for name in [W, "worker-3", "worker-9"] {
        let Ok(_) = state.put::<Members>(worker(name, AT));
    }
    drop(state.take_touched());
    let turns = Turns::default();
    turns.begin(50);
    turns.step(NOW, Some(&virtax_cluster::state::Since::default()));
    Control {
        at: NOW,
        state,
        turns,
        leads: true,
        shown: AT,
    }
}

impl Control {
    /// What it answers of `worker` once it was told `heard`.
    fn of(&self, worker: &str, heard: Heard) -> Option<Protection> {
        let here = Here {
            at: self.at,
            state: &self.state,
            turns: &self.turns,
            leads: self.leads,
            shown: self.shown,
        };
        of(worker, &here, heard)
    }

    /// `changes` are agreed, one after the other, and it takes them in one
    /// step.
    fn agrees(&mut self, changes: &[&dyn Fn(&mut State)]) {
        self.at += changes.len() as u64;
        let since = step(&mut self.state, changes);
        self.turns.step(self.at, Some(&since));
    }
}

/// What a machine says that would go on.
fn asked(machine: &str) -> MachineProtection {
    MachineProtection {
        machine: machine.to_owned(),
        ready: true,
        ..Default::default()
    }
}

/// What one says that would not.
fn would_end(machine: &str, lacks: &[&str]) -> MachineProtection {
    MachineProtection {
        ready: false,
        lacks: lacks.iter().map(|lack| String::from(*lack)).collect(),
        ..asked(machine)
    }
}

/// The word of a server that is ready, with two machines that lack nothing.
fn ready() -> ProtectionSaid {
    ProtectionSaid {
        worker: W.to_owned(),
        server_ready: true,
        asked_ms_ago: Some(4_000),
        as_of: Some(ASKED_AT),
        view: Some(NOW),
        machines: vec![asked("mch_1"), asked("mch_2")],
        ..Default::default()
    }
}

/// `said` came after `took` milliseconds.
fn heard(took: u64, said: ProtectionSaid) -> Heard {
    Ok(Some((said, Duration::from_millis(took))))
}

/// Holds that `answer` is not known, for `why` alone.
#[track_caller]
fn not_known_for(answer: Option<Protection>, why: &str) {
    let answer = answer.expect("it is said that it is not known");
    assert_eq!(answer.answer(), Answer::NotKnown, "{why}");
    assert!(
        answer.because.len() == 1 && answer.because[0].contains(why),
        "{why}: {:?}",
        answer.because
    );
    assert!(answer.unprotected.is_empty());
}

/// The answer to a word that took nine milliseconds to come.
fn answer(said: ProtectionSaid) -> Protection {
    let answer = cluster().of(W, heard(9, said));
    answer.expect("the worker keeps its machines")
}

#[test]
fn a_ready_server_whose_machines_all_lack_nothing_is_protected() {
    let yes = answer(ready());
    assert_eq!((yes.answer(), yes.machines), (Answer::Yes, 2));
    assert!(yes.because.is_empty() && yes.unprotected.is_empty());
    assert_eq!(
        yes.asked_ms_ago,
        Some(4_009),
        "and the time it took to come"
    );
    let none = ProtectionSaid {
        worker: "worker-9".into(),
        machines: Vec::new(),
        ..ready()
    };
    let empty = cluster().of("worker-9", heard(0, none.clone()));
    let empty = empty.expect("it says so");
    assert_eq!((empty.answer(), empty.machines), (Answer::Yes, 0));
    // That it has none is from the same round, and gets old as well.
    let lately = "were not asked in the last 30 s";
    for asked_ms_ago in [None, Some(30_000)] {
        let old = ProtectionSaid {
            asked_ms_ago,
            ..none.clone()
        };
        not_known_for(cluster().of("worker-9", heard(0, old)), lately);
    }
}

#[test]
fn nothing_that_is_missing_or_old_ever_makes_a_yes() {
    let with = |change: fn(&mut ProtectionSaid)| {
        let mut said = ready();
        change(&mut said);
        answer(said)
    };
    let cases = [
        (
            with(|said| said.server_unknown = Some("the file does not read".into())),
            "the file does not read",
        ),
        (
            with(|said| drop(said.machines.remove(0))),
            "web was not asked yet",
        ),
        (
            with(|said| drop(said.machines.remove(1))),
            "mch_2 was not asked yet",
        ),
        (
            with(|said| said.machines[0].unknown = Some("its vmm does not say".into())),
            "of web, its vmm does not say",
        ),
        (
            with(|said| said.machines[1].ready = false),
            "of mch_2, it is not said in so many words that it is protected",
        ),
        (
            with(|said| said.server_ready = false),
            "the worker does not say in so many words that this server is ready",
        ),
        (
            with(|said| said.as_of = None),
            "its machines were not all asked yet",
        ),
        (
            with(|said| said.asked_ms_ago = None),
            "its machines were not asked in the last 30 s",
        ),
        (
            with(|said| said.asked_ms_ago = Some(29_991)),
            "its machines were not asked in the last 30 s",
        ),
    ];
    for (answer, why) in cases {
        assert_eq!(answer.answer(), Answer::NotKnown, "{why}");
        assert_eq!(answer.because, [why]);
    }
}

/// A word with nothing in it is what an answer comes to that was cut short, or
/// one from a program that knows less: it is no yes, though it names nothing
/// that is lacking.
#[test]
fn an_empty_word_is_no_yes_also_of_a_server_without_machines() {
    let another = "another server answers at its address";
    not_known_for(
        cluster().of(W, heard(0, ProtectionSaid::default())),
        another,
    );
    for worker in [W, "worker-9"] {
        let named = ProtectionSaid {
            worker: worker.into(),
            ..Default::default()
        };
        let asked_at = "were not all asked yet";
        not_known_for(cluster().of(worker, heard(0, named.clone())), asked_at);
        let asked = ProtectionSaid {
            as_of: Some(ASKED_AT),
            asked_ms_ago: Some(0),
            ..named
        };
        let view = "does not say how far it follows";
        not_known_for(cluster().of(worker, heard(0, asked.clone())), view);
        let silent = ProtectionSaid {
            view: Some(NOW),
            ..asked
        };
        let answer = cluster().of(worker, heard(0, silent)).expect("it says so");
        assert_eq!(answer.answer(), Answer::NotKnown);
        let words = "does not say in so many words that this server is";
        assert!(answer.because[0].contains(words), "{:?}", answer.because);
    }
}

/// One that died while it was asked is as one that was dead before.
#[test]
fn a_dead_worker_and_one_that_does_not_answer_are_not_known() {
    let silent = || Err(String::from("this server did not answer within 1 s"));
    for (alive, heard, why) in [
        (true, silent(), "did not answer within 1 s"),
        (false, silent(), "did not answer within 1 s"),
        (false, heard(0, ready()), "dead for the cluster"),
    ] {
        let mut cluster = cluster();
        if !alive {
            cluster.agrees(&[&dies]);
        }
        let answer = cluster.of(W, heard);
        assert_eq!(answer.as_ref().map(|answer| answer.machines), Some(2));
        not_known_for(answer, why);
    }
}

fn dies(state: &mut State) {
    is_as_well_as(state, Health::Dead.into());
}

fn is_as_well_as(state: &mut State, health: i32) {
    let changed = state.update::<Members, ()>(&W.to_owned(), |member| member.health = health);
    assert!(matches!(changed, Some(Ok(()))));
}

/// Of a number that a later build may agree on, protobuf's own reading is the
/// first one of the list, and that is alive.
#[test]
fn a_health_or_a_phase_that_is_not_known_here_is_no_yes() {
    let mut sick = cluster();
    is_as_well_as(&mut sick.state, 7);
    not_known_for(sick.of(W, heard(0, ready())), "dead for the cluster");
    // One that is to stop holds its memory until it is said to have stopped,
    // also when the worker does not name it any more.
    let mut unnamed = ready();
    unnamed.machines.remove(0);
    for wanted in [Phase::Running, Phase::Stopped] {
        let mut strange = cluster();
        crate::machines_held::change(&mut strange.state, 0, |machine| {
            machine.phase = 9;
            machine.set_wanted(wanted);
        });
        for said in [ready(), unnamed.clone()] {
            let answer = strange.of(W, heard(0, said));
            assert_eq!(answer.as_ref().map(|answer| answer.machines), Some(2));
            not_known_for(answer, "does not know how web runs");
        }
    }
}

/// While the turns were waited for, one more machine started: the state that is
/// answered from has it.
#[tokio::test(start_paused = true)]
async fn what_is_answered_from_is_read_again_after_a_wait() {
    let turns = Turns::default();
    turns.begin(NOW);
    let read = std::cell::Cell::new(0_u64);
    let agreed = || {
        read.set(read.get() + 1);
        if read.get() == 3 {
            turns.begin(NOW + 2);
        }
        (NOW + read.get().min(2), read.get())
    };
    assert_eq!(settled(&turns, agreed).await, (NOW + 2, 3));
    // Turns that never come as far are not waited for, and then `between` says
    // that it does not know.
    let began = tokio::time::Instant::now();
    let (at, ()) = settled(&turns, || (NOW + 3, ())).await;
    let took = began.elapsed();
    assert!((WRITTEN..2 * WRITTEN).contains(&took), "{took:?}");
    assert_eq!(turns.between(NOW + 2, at), None);
}

/// It has not heard yet of all that the worker has: another one leads, and
/// there can be a machine that it does not know. It says at once that it does
/// not know, whatever the word is.
#[test]
fn a_control_node_that_is_behind_the_worker_or_does_not_lead_does_not_know() {
    let behind = "has not yet heard of all that the cluster agreed";
    let mut lacks = ready();
    lacks.server_lacks = vec!["no room".into()];
    for said in [ready(), lacks] {
        let further = [(NOW + 1, ASKED_AT), (NOW, NOW + 1)];
        for (view, as_of) in further {
            let said = ProtectionSaid {
                view: Some(view),
                as_of: Some(as_of),
                ..said.clone()
            };
            not_known_for(cluster().of(W, heard(0, said)), behind);
        }
        let mut follows = cluster();
        follows.leads = false;
        not_known_for(follows.of(W, heard(0, said)), "does not lead any more");
    }
}

/// A control node that does not lead says what the one that leads told it,
/// and that the word is older by the time it took to come.
#[test]
fn what_the_one_that_leads_says_is_passed_on_with_its_age() {
    let second = Duration::from_secs(1);
    assert_eq!(passed_on(Ok(None), second, 2), None);
    let silent = passed_on(Err("no control node leads".into()), second, 2);
    assert_eq!(silent.as_ref().map(|said| said.machines), Some(2));
    not_known_for(silent, "no control node leads");
    let yes = |ago| Protection {
        answer: Answer::Yes.into(),
        machines: 3,
        asked_ms_ago: ago,
        ..Default::default()
    };
    let said = passed_on(Ok(Some(yes(Some(28_999)))), second, 2);
    assert_eq!(said, Some(yes(Some(29_999))));
    for ago in [Some(29_000), None] {
        let said = passed_on(Ok(Some(yes(ago))), second, 2);
        assert_eq!(said.as_ref().map(|said| said.machines), Some(3));
        not_known_for(said, "not asked in the last 30 s");
    }
    let no = Protection {
        because: vec!["no room".into()],
        answer: Answer::No.into(),
        ..yes(None)
    };
    assert_eq!(passed_on(Ok(Some(no.clone())), second, 2), Some(no));
    // What a machine lacked is as old as the rest that the machines said.
    let of_a_machine = |ago| Protection {
        answer: Answer::No.into(),
        unprotected: vec![Unprotected::default()],
        ..yes(Some(ago))
    };
    let said = passed_on(Ok(Some(of_a_machine(28_999))), second, 2);
    assert_eq!(said, Some(of_a_machine(29_999)));
    let said = passed_on(Ok(Some(of_a_machine(29_000))), second, 2);
    not_known_for(said, "not asked in the last 30 s");
    let empty = passed_on(Ok(Some(Protection::default())), second, 2);
    assert_eq!(empty.map(|said| said.answer()), Some(Answer::NotKnown));
}

/// A stand-in for the control node that leads: it says this, or never answers.
struct Leader(Option<Result<proto::ProtectionAnswer, Status>>);

#[tonic::async_trait]
impl Leading for Leader {
    async fn protection(
        &self,
        request: Request<proto::ProtectionRequest>,
    ) -> Result<Response<proto::ProtectionAnswer>, Status> {
        let asked = request.into_inner();
        assert_eq!((&*asked.worker, &*asked.at), (W, AT));
        match &self.0 {
            Some(says) => says.clone().map(Response::new),
            None => std::future::pending().await,
        }
    }
}

/// What a control node is told that asks the one that leads, which serves
/// `leads`, and how long that took.
async fn told_by(leads: tonic::service::Routes) -> (Result<Option<Protection>, String>, Duration) {
    let at = virtax_program::testing::loopback().to_string();
    let listener = tokio::net::TcpListener::bind((at.as_str(), virtax_cluster::ports::NODES))
        .await
        .expect("it is free");
    let incoming = tokio_stream::wrappers::TcpListenerStream::new(listener);
    let server = tonic::transport::Server::builder().add_routes(leads);
    let serving = tokio::spawn(server.serve_with_incoming(incoming));
    let began = Instant::now();
    let told = ask_the_leader(&at, &NodeProof::new(None), W, AT).await;
    let took = began.elapsed();
    serving.abort();
    (told, took)
}

/// The one that leads can be of virtax's own build, which does not know the
/// question. Then this control node says why it is not known, at once: it does
/// not ask the worker itself, and that is no error.
#[tokio::test]
async fn beside_a_leading_control_node_of_virtax_it_is_not_known_and_no_error() {
    let (told, took) = told_by(tonic::service::Routes::default()).await;
    assert!(took < Duration::from_secs(1), "{took:?}");
    let said = passed_on(told, took, 2);
    assert_eq!(said.as_ref().map(|said| said.machines), Some(2));
    not_known_for(said, "is of a build that does not say it");
}

#[tokio::test]
async fn what_the_one_that_leads_does_not_say_is_not_known_and_not_waited_for() {
    let answer = |protection: Option<Vec<u8>>| Some(Ok(proto::ProtectionAnswer { protection }));
    let leads = |says| tonic::service::Routes::new(LeadingServer::new(Leader(says)));
    let second = Duration::from_secs(1);
    for (says, why) in [
        (None, "did not answer within 2 s"),
        (Some(Err(Status::unavailable("it is over"))), "it is over"),
        (answer(Some(vec![0xff])), "does not read"),
    ] {
        let waits = says.is_none();
        let (told, took) = told_by(leads(says)).await;
        not_known_for(passed_on(told, took, 2), why);
        let limit = if waits { 3 * second } else { second };
        assert!(took < limit && (!waits || took >= 2 * second), "{took:?}");
    }
    let (told, _) = told_by(leads(answer(None))).await;
    assert_eq!(told, Ok(None));
    let yes = Protection {
        answer: Answer::Yes.into(),
        ..Default::default()
    };
    let (told, _) = told_by(leads(answer(Some(yes.encode_to_vec())))).await;
    assert_eq!(told, Ok(Some(yes)));
}

/// Another server has its address by now, and is ready itself.
#[test]
fn the_word_of_another_server_says_nothing_of_this_one() {
    let said = ProtectionSaid {
        worker: "worker-3".into(),
        ..ready()
    };
    let answer = cluster().of(W, heard(0, said));
    not_known_for(answer, "another server answers at its address");
}

/// What it does not know the changes of, it does not know: it was started
/// after the machines were asked.
#[test]
fn a_control_node_that_began_later_does_not_know_what_changed_before() {
    let mut said = ready();
    said.as_of = Some(49);
    let why = "does not know what changed since this server was asked";
    not_known_for(cluster().of(W, heard(0, said.clone())), why);
    said.as_of = Some(50);
    let answer = cluster().of(W, heard(0, said)).expect("it says so");
    assert_eq!(answer.answer(), Answer::Yes);
}

/// Stopped and started since it was asked: what its last run said is not of
/// this one, whether it was a yes or a no.
#[test]
fn a_machine_that_was_started_again_is_not_known_until_it_is_asked_again() {
    let mut lacks = ready();
    lacks.machines[0] = would_end("mch_1", &["its disk is full"]);
    for said in [ready(), lacks] {
        let mut cluster = cluster();
        cluster.agrees(&[&|state| has(state, "mch_1", Phase::Stopped), &|state| {
            has(state, "mch_1", Phase::Running)
        }]);
        let answer = cluster.of(W, heard(0, said.clone()));
        not_known_for(answer, "web changed since it was asked");
        // Asked after the first of the two, and after both.
        for (as_of, wanted) in [(NOW + 1, false), (NOW + 2, true)] {
            let said = ProtectionSaid {
                as_of: Some(as_of),
                ..said.clone()
            };
            let answer = cluster.of(W, heard(0, said)).expect("it says so");
            assert_eq!(answer.answer() != Answer::NotKnown, wanted, "{as_of}");
        }
    }
}

/// What another machine lacks stays a no, whatever is not known beside it.
#[test]
fn what_changed_of_one_machine_takes_nothing_from_the_no_of_another() {
    let mut said = ready();
    said.machines[1] = would_end("mch_2", &["no room"]);
    let mut cluster = cluster();
    cluster.agrees(&[&|state| has(state, "mch_1", Phase::Paused)]);
    let no = cluster.of(W, heard(0, said)).expect("it says so");
    assert_eq!((no.answer(), no.unprotected.len()), (Answer::No, 1));
    assert_eq!(no.because, ["web changed since it was asked"]);
}

/// A machine that comes from another worker runs there until this one says
/// that it runs here.
#[test]
fn a_machine_on_its_way_here_is_not_known() {
    let mut cluster = cluster();
    crate::machines_held::change(&mut cluster.state, 0, |machine| {
        machine.arriving = Some(Arriving {
            from: "worker-3".into(),
        });
    });
    let answer = cluster.of(W, heard(0, ready()));
    not_known_for(answer, "web is still on its way to this server");
}

/// Another server under the name of one that left: the word is of the one
/// before, a no of it as well as a yes.
#[test]
fn another_server_under_the_same_name_is_not_known() {
    let mut lacks = ready();
    lacks.server_lacks = vec!["no room".into()];
    for said in [ready(), lacks] {
        let mut cluster = cluster();
        cluster.agrees(&[
            &|state| drop(state.delete::<Members>(&W.to_owned())),
            &|state| {
                let Ok(_) = state.put::<Members>(worker(W, AT));
            },
        ]);
        let answer = cluster.of(W, heard(0, said));
        not_known_for(answer, "came into the cluster or changed there");
    }
}

/// Whoever asked is shown a server that has left, and the one that has its name
/// by now is ready: that is not said of the one that is shown.
#[test]
fn the_yes_of_a_server_is_not_said_beside_the_address_of_another_one() {
    let mut lacks = ready();
    lacks.server_lacks = vec!["no room".into()];
    for said in [ready(), lacks] {
        let mut cluster = cluster();
        cluster.shown = "192.0.2.7";
        let answer = cluster.of(W, heard(0, said));
        not_known_for(answer, "another server has this name by now");
    }
}

/// How old the word of the machines is counts from when they were asked, and
/// the time that the answer took counts too. An old reason for a no is no
/// reason either.
#[test]
fn what_the_machines_said_counts_for_half_a_minute_in_all() {
    let cluster = cluster();
    let mut lacks = ready();
    lacks.machines[0] = would_end("mch_1", &["no room"]);
    for (said, before, took, wanted) in [
        (ready(), 29_000, 999, Answer::Yes),
        (ready(), 29_000, 1_000, Answer::NotKnown),
        (lacks.clone(), 29_999, 0, Answer::No),
        (lacks, 30_000, 0, Answer::NotKnown),
    ] {
        let said = ProtectionSaid {
            asked_ms_ago: Some(before),
            ..said
        };
        let answer = cluster.of(W, heard(took, said)).expect("it says so");
        assert_eq!(answer.answer(), wanted, "{before} ms before, {took} ms");
        let ago = u32::try_from(before + took).expect("it is short");
        assert_eq!(answer.asked_ms_ago, Some(ago));
    }
}

#[test]
fn an_answer_that_was_left_empty_is_no_yes() {
    assert_eq!(Protection::default().answer(), Answer::NotKnown);
}

#[test]
fn a_server_that_lacks_something_is_not_protected_whatever_else_is_known() {
    let reasons = ["a card is unknown", "no room"].map(String::from);
    let mut said = ProtectionSaid {
        server_ready: false,
        server_lacks: reasons.to_vec(),
        machines: Vec::new(),
        ..ready()
    };
    let no = answer(said.clone());
    assert_eq!((no.answer(), no.because), (Answer::No, reasons.to_vec()));
    said.machines = vec![would_end("mch_1", &["its disk is full"])];
    assert!(answer(said).unprotected.is_empty(), "all of them would end");
}

#[test]
fn one_machine_that_would_end_makes_it_a_no_with_its_name() {
    let mut said = ready();
    said.machines[0] = would_end("mch_1", &["its disk is full", "no room"]);
    said.machines[1].unknown = Some("its vmm does not say".into());
    let no = answer(said);
    assert_eq!((no.answer(), no.machines), (Answer::No, 2));
    let web = Unprotected {
        machine: "mch_1".into(),
        name: "web".into(),
        because: vec!["its disk is full".into(), "no room".into()],
    };
    assert_eq!(no.unprotected, [web]);
    assert_eq!(no.because, ["of mch_2, its vmm does not say"]);
}

/// A machine that the worker still held as it answered is there, whatever the
/// cluster has of it and its vmm says of it, and also with nothing else there. One
/// that was moved away since it was asked and that the worker holds no more is
/// not.
#[test]
fn a_machine_that_only_the_worker_has_is_no_yes() {
    for told in [asked("mch_4"), would_end("mch_4", &["no room"])] {
        let mut said = ready();
        said.machines.push(told.clone());
        let holds = "the worker still holds away, which the cluster does not have there";
        not_known_for(Some(answer(said)), holds);
        let alone = ProtectionSaid {
            worker: "worker-9".into(),
            machines: vec![told],
            ..ready()
        };
        not_known_for(cluster().of("worker-9", heard(0, alone)), holds);
    }
    let mut said = ready();
    said.machines.push(asked("mch_7"));
    not_known_for(Some(answer(said)), "still holds mch_7, which");

    let mut left = cluster();
    left.agrees(&[&|state| {
        crate::machines_held::change(state, 0, |machine| machine.on = Some("worker-3".into()));
    }]);
    let still = left.of(W, heard(0, ready()));
    not_known_for(still, "the worker still holds web");
    let mut gone = ready();
    gone.machines.remove(0);
    let gone = left.of(W, heard(0, gone)).expect("it says so");
    assert_eq!((gone.answer(), gone.machines), (Answer::Yes, 1));
}

/// Its vmm runs, and the cluster has it as stopped until its init has answered:
/// that can take as long as the machine runs.
#[test]
fn a_machine_that_is_to_run_is_not_known_before_the_worker_says_that_it_does() {
    let starts = || {
        let mut cluster = cluster();
        crate::machines_held::change(&mut cluster.state, 2, |machine| {
            assert_eq!(machine.name, "off");
            machine.set_wanted(Phase::Running);
        });
        cluster
    };
    let why = "off is to run there, and the worker has not said yet that it does";
    let mut named = ready();
    named.machines.push(asked("mch_3"));
    for said in [ready(), named] {
        let answer = starts().of(W, heard(0, said));
        assert_eq!(answer.as_ref().map(|answer| answer.machines), Some(3));
        not_known_for(answer, why);
    }
    // What its vmm says that it lacks counts from the first moment.
    let mut lacks = ready();
    lacks.machines.push(would_end("mch_3", &["no room"]));
    let no = starts().of(W, heard(0, lacks)).expect("it says so");
    assert_eq!((no.answer(), &*no.unprotected[0].name), (Answer::No, "off"));
}

#[test]
fn a_worker_that_does_not_know_the_question_has_no_answer() {
    let mut cluster = cluster();
    assert_eq!(cluster.of(W, Ok(None)), None);
    cluster.leads = false;
    assert_eq!(cluster.of(W, Ok(None)), None);
}
