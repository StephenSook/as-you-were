use std::sync::Arc;

use virtax_cluster::proto::{self, Arriving, Health, Membership, learner};
use virtax_cluster::state::State;
use virtax_machine::proto::Phase;

use super::*;

fn machine(id: &str, on: &str) -> Machine {
    let mut machine = Machine {
        id: id.to_owned(),
        on: Some(on.to_owned()),
        ..Default::default()
    };
    machine.set_phase(Phase::Running);
    machine
}

pub(crate) fn worker(name: &str, at: &str) -> Member {
    let mut member = Member {
        node: Some(proto::Learner {
            kind: Some(learner::Kind::Worker(proto::Worker {
                name: name.to_owned(),
                at: at.to_owned(),
            })),
        }),
        ..Default::default()
    };
    member.set_health(Health::Alive);
    member
}

/// A cluster with two workers and a machine on each.
fn cluster() -> State {
    let machines = vec![machine("mch_1", "worker-1"), machine("mch_2", "worker-2")];
    let mut state = crate::machines_held::with(Default::default(), machines);
    for (name, at) in [("worker-1", "192.0.2.1"), ("worker-2", "192.0.2.2")] {
        let Ok(_) = state.put::<Members>(worker(name, at));
    }
    drop(state.take_touched());
    state
}

/// What `changes`, made one after the other, touched: a step that covers all
/// of them.
pub(crate) fn step(state: &mut State, changes: &[&dyn Fn(&mut State)]) -> Since {
    let mut pieces = Vec::new();
    for change in changes {
        change(state);
        pieces.push(Arc::new(state.take_touched()));
    }
    Since::of(pieces)
}

pub(crate) fn has(state: &mut State, id: &str, phase: Phase) {
    let changed = state.update::<Machines, ()>(&id.to_owned(), |machine| machine.set_phase(phase));
    assert!(matches!(changed, Some(Ok(()))), "{id} is there");
}

fn member(state: &mut State, name: &str, change: impl Fn(&mut Member)) {
    let changed = state.update::<Members, ()>(&name.to_owned(), change);
    assert!(matches!(changed, Some(Ok(()))), "{name} is there");
}

/// The machines and the servers that took a turn.
type Names = (Vec<&'static str>, Vec<&'static str>);

/// What took a turn as `change` was made.
fn turned_by(change: &dyn Fn(&mut State)) -> Names {
    let turns = Turns::default();
    turns.begin(10);
    let mut state = cluster();
    turns.step(11, Some(&step(&mut state, &[change])));
    let turned = turns.between(10, 11).expect("all of it is known");
    let machines = ["mch_1", "mch_2", "mch_3"].into_iter();
    let servers = ["worker-1", "worker-2", "worker-3"].into_iter();
    (
        machines.filter(|id| turned.has_machine(id)).collect(),
        servers.filter(|name| turned.has_server(name)).collect(),
    )
}

/// A control node that lags takes several changes in one step. A machine that
/// was stopped and started in it is as it was, and no event tells of it.
#[test]
fn a_machine_stopped_and_started_in_one_step_took_a_turn() {
    let turns = Turns::default();
    turns.begin(10);
    let before = cluster();
    let mut state = before.clone();
    let since = step(
        &mut state,
        &[&|state| has(state, "mch_1", Phase::Stopped), &|state| {
            has(state, "mch_1", Phase::Running)
        }],
    );
    assert_eq!(
        crate::cluster::differences_since(&before, &state, Some(&since)),
        [],
        "no event tells of it"
    );
    turns.step(12, Some(&since));
    let turned = turns.between(10, 12).expect("all of it is known");
    assert!(turned.has_machine("mch_1") && !turned.has_machine("mch_2"));
    assert_eq!(
        turns.between(12, 12),
        Some(Turned::default()),
        "and no more"
    );
}

#[test]
fn a_machine_takes_a_turn_with_where_and_how_it_runs() {
    let one = |id| -> Names { (vec![id], Vec::new()) };
    let comes = |state: &mut State| {
        let Ok(_) = state.put::<Machines>(machine("mch_3", "worker-1"));
    };
    let goes = |state: &mut State| drop(state.delete::<Machines>(&"mch_1".to_owned()));
    let moves = |state: &mut State| {
        crate::machines_held::change(state, 0, |machine| machine.on = Some("worker-2".into()));
    };
    let arrives = |state: &mut State| {
        crate::machines_held::change(state, 0, |machine| {
            machine.arriving = Some(Arriving::default());
        });
    };
    let gets_a_network = |state: &mut State| {
        crate::machines_held::change(state, 0, |machine| {
            machine.shape = Some(Shape {
                devices: vec![Default::default()],
                ..Default::default()
            });
        });
    };
    assert_eq!(turned_by(&gets_a_network), one("mch_1"));
    assert_eq!(turned_by(&comes), one("mch_3"));
    assert_eq!(turned_by(&goes), one("mch_1"));
    assert_eq!(turned_by(&moves), one("mch_1"));
    assert_eq!(turned_by(&arrives), one("mch_1"));
    assert_eq!(
        turned_by(&|state| has(state, "mch_2", Phase::Paused)),
        one("mch_2")
    );
}

/// Whoever is asked every few seconds would else never say yes.
#[test]
fn what_a_machine_waits_for_and_what_a_server_has_free_are_no_turns() {
    let says = |state: &mut State| {
        crate::machines_held::change(state, 0, |machine| {
            machine.waiting = Some("a disk".into());
            machine.name = "web".into();
        });
        member(state, "worker-1", |member| member.memory_in_use = Some(7));
    };
    assert_eq!(turned_by(&says), Names::default());
}

#[test]
fn a_server_takes_a_turn_as_it_comes_goes_or_changes_its_part() {
    let one = |name| -> Names { (Vec::new(), vec![name]) };
    let goes = |state: &mut State| drop(state.delete::<Members>(&"worker-1".to_owned()));
    let comes = |state: &mut State| {
        let Ok(_) = state.put::<Members>(worker("worker-3", "192.0.2.3"));
    };
    let is_another = |state: &mut State| {
        member(state, "worker-2", |member| {
            *member = worker("worker-2", "192.0.2.9");
        });
    };
    let dies = |state: &mut State| {
        member(state, "worker-2", |member| member.set_health(Health::Dead));
    };
    let drains = |state: &mut State| {
        member(state, "worker-2", |member| {
            member.set_membership(Membership::Draining);
        });
    };
    assert_eq!(turned_by(&goes), one("worker-1"));
    assert_eq!(turned_by(&comes), one("worker-3"));
    for change in [&is_another as &dyn Fn(&mut State), &dies, &drains] {
        assert_eq!(turned_by(change), one("worker-2"));
    }
}

/// Another server under the name of one that left, both in one step: the row
/// may be the same to the letter.
#[test]
fn a_server_that_left_and_came_back_in_one_step_took_a_turn() {
    let turns = Turns::default();
    turns.begin(10);
    let mut state = cluster();
    let since = step(
        &mut state,
        &[
            &|state| drop(state.delete::<Members>(&"worker-1".to_owned())),
            &|state| {
                let Ok(_) = state.put::<Members>(worker("worker-1", "192.0.2.1"));
            },
        ],
    );
    turns.step(12, Some(&since));
    let turned = turns.between(10, 12).expect("all of it is known");
    assert!(turned.has_server("worker-1") && !turned.has_server("worker-2"));
}

#[test]
fn what_is_not_known_whole_is_not_known() {
    let nothing = Since::default();
    let turns = Turns::default();
    assert_eq!(turns.between(0, 0), None, "it has not begun");
    turns.begin(10);
    turns.step(12, Some(&nothing));
    assert_eq!(turns.between(9, 12), None, "from before it began");
    assert_eq!(turns.between(10, 13), None, "further than it has come");
    assert_eq!(turns.between(10, 12), Some(Turned::default()));
    turns.step(80, None);
    assert_eq!(turns.between(12, 80), None, "the steps between are lost");
    assert_eq!(turns.between(80, 80), Some(Turned::default()));

    let mut taken_in = cluster();
    let whole = step(
        &mut taken_in,
        &[&|state| *state = State::from(proto::State::default())],
    );
    turns.step(81, Some(&whole));
    assert_eq!(turns.between(80, 81), None, "a state was taken in whole");
}

/// The oldest turns go. Whoever asks about a time before the first that is
/// left is not told that nothing happened.
#[test]
fn what_was_dropped_is_not_known() {
    let turns = Turns::default();
    turns.begin(0);
    let mut state = cluster();
    let all = u64::try_from(KEPT).unwrap() + 2;
    for at in 1..=all {
        let phase = [Phase::Running, Phase::Paused][usize::from(at % 2 == 1)];
        let since = step(&mut state, &[&|state| has(state, "mch_1", phase)]);
        turns.step(at, Some(&since));
    }
    assert_eq!(turns.lock().turns.len(), KEPT);
    assert_eq!(turns.between(1, all), None);
    let turned = turns.between(2, all).expect("from there on all are kept");
    assert!(turned.has_machine("mch_1"));
}
