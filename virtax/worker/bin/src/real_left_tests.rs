//! Whether a machine left this worker, as the worker reads it in the cluster's
//! state, after changes that the cluster's own code applied to that state.

use prost::Message;
use virtax_cluster::apply::{Answer, Outcome, apply_to};
use virtax_cluster::proto::{change::Change, reported::Reported};
use virtax_cluster::rules::NINTH;

use super::*;

const LIVE: &str = "d1-live";

fn apply(agreed: &mut Agreed, change: Change) -> Outcome {
    let change = Some(change);
    apply_to(agreed, cluster::Change { change })
}

fn done(agreed: &mut Agreed, change: Change) -> Answer {
    match apply(agreed, change) {
        Outcome::Done(answer) => answer,
        Outcome::Refused(refusal) => panic!("refused: {refusal:?}"),
    }
}

/// What the program of worker `by` with this incarnation reports.
fn report(by: &str, (incarnation, sequence): (u64, u64), reported: Reported) -> Change {
    Change::Reported(cluster::Reported {
        reported: Some(reported),
        by: String::from(by),
        incarnation,
        sequence,
        made_of: None,
    })
}

fn place(at: u64) -> cluster::Segment {
    cluster::Segment {
        on: String::from("pool"),
        at,
        r#use: None,
    }
}

fn live() -> cluster::StoredLayerName {
    cluster::StoredLayerName {
        name: Some(stored_layer_name::Name::Disk(String::from(LIVE))),
    }
}

fn runs_on(by: &str) -> Reported {
    says(by, model::Phase::Running)
}

fn says(on: &str, to: model::Phase) -> Reported {
    Reported::Transition(cluster::Transition {
        machine: String::from("m1"),
        to: to as i32,
        on: String::from(on),
    })
}

fn moves(to: &str) -> Change {
    Change::MoveMachine(cluster::MoveMachine {
        machine: String::from("m1"),
        to: String::from(to),
        held_still_at_most: None,
        draining: String::new(),
    })
}

/// A call-off of the machine's move, at a time.
fn stayed(at: i64) -> Reported {
    Reported::Stayed(cluster::reported::Stayed {
        machine: String::from("m1"),
        why: String::from("it is called off"),
        doing: cluster::Doing::Move as i32,
        at: Some(prost_types::Timestamp {
            seconds: at,
            nanos: 0,
        }),
        ..Default::default()
    })
}

fn back() -> Change {
    Change::BringBack(cluster::BringBack {
        machine: String::from("m1"),
        from: String::from("w1"),
        to: String::from("w2"),
    })
}

/// The switch of the machine to w2, proposed when the cluster had applied
/// report `sequence` of w1's first program.
fn switch(sequence: u64) -> cluster::Switch {
    cluster::Switch {
        machine: String::from("m1"),
        from: String::from("w1"),
        to: String::from("w2"),
        volumes: vec![cluster::switch::Volume {
            volume: String::from("d1"),
            live: String::from(LIVE),
            end: 4096,
            sequence: 12,
            held: vec![place(7), place(9)],
        }],
        incarnation: 1,
        sequence,
    }
}

/// A machine that runs on w1 with a disk, for whose live layer w1 has two
/// places (its reports 1 and 2), on its way to w2, at the ninth rules.
fn moving() -> Agreed {
    let mut agreed = Agreed::default();
    for (name, at) in [("w1", "10.0.0.1"), ("w2", "10.0.0.2")] {
        let join = cluster::JoinNode {
            name: String::from(name),
            at: String::from(at),
            kind: cluster::NodeKind::Worker as i32,
            applies: None,
            has: Some(model::Has {
                architecture: model::Architecture::X8664 as i32,
                interrupt_controllers: Vec::new(),
            }),
        };
        done(&mut agreed, Change::Join(join));
        let health = cluster::FoundHealth {
            node: String::from(name),
            found: cluster::Found::Alive as i32,
        };
        done(&mut agreed, Change::Health(health));
    }
    let network = cluster::CreateNetwork {
        id: String::from("n1"),
        ..Default::default()
    };
    done(&mut agreed, Change::CreateNetwork(network));
    let disk = cluster::CreateDisk {
        id: String::from("d1"),
        size: 1 << 30,
        live: String::from(LIVE),
        base: String::from("d1-base"),
        ..Default::default()
    };
    done(&mut agreed, Change::CreateDisk(disk));
    let unstamped = |reported| {
        Change::Reported(cluster::Reported {
            reported: Some(reported),
            ..Default::default()
        })
    };
    let ready = Reported::Ready(cluster::ReadyDisk {
        disk: String::from("d1"),
        size: 0,
        says: None,
    });
    done(&mut agreed, unstamped(ready));
    let from = model::start::From::Efi(model::FromEfi {
        architecture: None,
        disk: String::from("d1"),
        size: Some(model::Size {
            cpus: 2,
            memory: 1 << 30,
            most: None,
        }),
    });
    let net = cluster::new_device::Kind::Net(cluster::NewNet {
        name: String::from("eth0"),
        network: String::from("n1"),
        address: String::from("10.1.0.2"),
        ..Default::default()
    });
    let machine = cluster::CreateMachine {
        id: String::from("m1"),
        start: Some(model::Start { from: Some(from) }),
        devices: vec![cluster::NewDevice { kind: Some(net) }],
        on: String::from("w1"),
        ..Default::default()
    };
    done(&mut agreed, Change::CreateMachine(machine));
    done(&mut agreed, unstamped(runs_on("w1")));
    for (sequence, at) in [(1, 7), (2, 9)] {
        let granted = Reported::Granted(cluster::reported::Granted {
            runs: Vec::new(),
            granted: Some(place(at)),
            to: Some(live()),
            by: String::from("w1"),
            also: Vec::new(),
        });
        done(&mut agreed, report("w1", (1, sequence), granted));
    }
    done(&mut agreed, moves("w2"));
    agreed.with_rules(NINTH)
}

fn switched() -> Agreed {
    let mut agreed = moving();
    assert!(has_not_left(&agreed, None), "its move is under way");
    done(&mut agreed, Change::Switch(switch(2)));
    agreed
}

/// The machine as a worker has it.
fn seen(agreed: &Agreed) -> Machine {
    let fitted = Fitted {
        kernel: "/kernel".into(),
        command_line: String::new(),
        firmware: None,
        inside: None,
        kek: None,
    };
    let mut state = from_cluster(agreed, &fitted);
    state.machines.remove(&MachineId::from("m1")).expect("m1")
}

/// Whether w1 finds that the machine did not leave it, which wrote down this
/// call-off while the machine was there.
fn has_not_left(agreed: &Agreed, noted: Option<&str>) -> bool {
    seen(agreed).has_not_left(&NodeName::from("w1"), noted)
}

/// The machine's last call-off, as a worker writes it down.
fn last_call_off(agreed: &Agreed) -> String {
    match seen(agreed).called_off {
        CalledOff::At(at) => at,
        other => panic!("no call-off with a time: {other:?}"),
    }
}

fn is_on(agreed: &Agreed, node: &str) -> bool {
    seen(agreed).on == Some(NodeName::from(node))
}

/// What a second Linux brought back of a machine goes on only if this says that
/// the machine did not leave. After a switch it never says so, whatever brought
/// the machine here again.
#[test]
fn a_machine_that_a_switch_took_away_never_looks_again_as_if_it_had_not_left() {
    let let_go = || {
        Reported::Dropped(cluster::reported::Dropped {
            node: String::from("w2"),
            volumes: vec![String::from("d1")],
        })
    };

    // The switch is undone, and the machine is ordered to move once more.
    for called_off in [false, true] {
        let mut agreed = switched();
        if called_off {
            done(&mut agreed, report("w2", (1, 1), stayed(1)));
        }
        done(&mut agreed, back());
        assert!(is_on(&agreed, "w1"));
        assert!(!has_not_left(&agreed, None), "called off: {called_off}");
        done(&mut agreed, moves("w2"));
        assert_eq!(seen(&agreed).moving, Some(NodeName::from("w2")));
        assert!(!has_not_left(&agreed, None), "called off: {called_off}");
    }

    // A move of it was called off before, and its worker noted that. In the
    // next one it is the same machine until the switch. Then the other worker
    // calls a move off in the same words, as the first one again, and the
    // switch is undone.
    let mut agreed = moving();
    done(&mut agreed, report("w1", (1, 3), stayed(1)));
    let noted = last_call_off(&agreed);
    done(&mut agreed, moves("w2"));
    assert!(has_not_left(&agreed, Some(&noted)));
    assert!(
        !has_not_left(&agreed, None),
        "without the note nothing tells"
    );
    done(&mut agreed, Change::Switch(switch(3)));
    done(&mut agreed, report("w2", (1, 1), stayed(2)));
    done(&mut agreed, back());
    assert!(is_on(&agreed, "w1"));
    assert_ne!(last_call_off(&agreed), noted);
    assert!(!has_not_left(&agreed, Some(&noted)));

    // A word without a time never counts as the same.
    let mut agreed = switched();
    done(&mut agreed, back());
    assert_eq!(seen(&agreed).called_off, CalledOff::Unknown);
    assert!(!has_not_left(&agreed, Some(&noted)));

    // It is stopped where it went, and started where it was.
    for ran in [false, true] {
        let mut agreed = switched();
        if ran {
            done(&mut agreed, report("w2", (1, 1), runs_on("w2")));
        }
        let stop = cluster::StopMachine {
            machine: String::from("m1"),
            ..Default::default()
        };
        done(&mut agreed, Change::StopMachine(stop));
        let stopped = says("w2", model::Phase::Stopped);
        done(&mut agreed, report("w2", (1, 2), stopped));
        done(&mut agreed, report("w2", (1, 3), let_go()));
        let start = cluster::StartMachine {
            machine: String::from("m1"),
            on: String::from("w1"),
        };
        done(&mut agreed, Change::StartMachine(start));
        assert!(is_on(&agreed, "w1"));
        assert!(!has_not_left(&agreed, None), "ran: {ran}");
    }

    // It is hibernated where it went, and woken where it was.
    let mut agreed = switched();
    done(&mut agreed, report("w2", (1, 1), runs_on("w2")));
    let hibernate = cluster::HibernateMachine {
        machine: String::from("m1"),
    };
    done(&mut agreed, Change::HibernateMachine(hibernate));
    let hibernated = says("w2", model::Phase::Hibernated);
    done(&mut agreed, report("w2", (1, 2), hibernated));
    done(&mut agreed, report("w2", (1, 3), let_go()));
    let wake = cluster::WakeMachine {
        machine: String::from("m1"),
        on: String::from("w1"),
    };
    done(&mut agreed, Change::WakeMachine(wake));
    assert!(is_on(&agreed, "w1"));
    assert!(!has_not_left(&agreed, None));

    // It moves back.
    let mut agreed = switched();
    done(&mut agreed, report("w2", (1, 1), runs_on("w2")));
    done(&mut agreed, moves("w1"));
    let home = cluster::Switch {
        from: String::from("w2"),
        to: String::from("w1"),
        ..switch(1)
    };
    done(&mut agreed, Change::Switch(home));
    assert!(is_on(&agreed, "w1"));
    assert!(!has_not_left(&agreed, None));
}

/// Below the ninth rules the cluster's word does not tell it.
#[test]
fn below_the_ninth_rules_no_machine_is_known_as_one_that_did_not_leave() {
    let mut agreed = moving();
    for (rules, last, stayed) in [
        (8, CalledOff::Unknown, false),
        (NINTH, CalledOff::Never, true),
    ] {
        agreed = agreed.with_rules(rules);
        assert_eq!(seen(&agreed).called_off, last, "{rules}");
        assert_eq!(has_not_left(&agreed, None), stayed, "{rules}");
    }
}

/// A worker keeps its answer that a machine did not leave it, and lets what it
/// holds of the machine run by that after the move is called off, without a
/// second look. It takes the answer only once a report of its own is applied.
/// From then on a switch that the program before it proposed is refused. Here
/// with that switch, its undoing and the call-off in every order, with the
/// machine running and paused, and with a move of it called off before.
#[test]
fn no_switch_of_an_earlier_program_is_taken_once_its_worker_knows_that_a_machine_did_not_leave() {
    #[derive(Debug, Clone, Copy, PartialEq)]
    enum Comes {
        FirstReport,
        Switch,
        Undone,
        CallOff,
    }
    // What came of the switch, or why not, and whether the worker knew before.
    let played = |order: [Comes; 4], phase: model::Phase, before: bool| {
        let mut agreed = moving();
        let mut noted = None;
        if before {
            done(&mut agreed, report("w1", (1, 3), stayed(1)));
            noted = Some(last_call_off(&agreed));
            done(&mut agreed, moves("w2"));
        }
        let paused =
            agreed.update::<virtax_cluster::state::Machines, _>(&String::from("m1"), |machine| {
                machine.set_wanted(phase);
                machine.set_phase(phase);
            });
        assert!(matches!(paused, Some(Ok(()))));
        let case = format!("{order:?}, {phase:?}, called off before: {before}");
        let old = Change::Switch(switch(if before { 3 } else { 2 }));
        let (mut sequence, mut knows, mut switched) = (0, false, None);
        for comes in order {
            match comes {
                Comes::FirstReport | Comes::CallOff => {
                    sequence += 1;
                    let first = Reported::Local(cluster::reported::Local {
                        layers: vec![live()],
                        incarnation: 1,
                        sequence: 2,
                        ..Default::default()
                    });
                    let of_call_off = comes == Comes::CallOff;
                    let reported = if of_call_off { stayed(2) } else { first };
                    // ignored: a call-off is refused where the switch was taken.
                    let _ = apply(&mut agreed, report("w1", (2, sequence), reported));
                }
                Comes::Switch => {
                    let was = agreed.clone();
                    let why = match apply(&mut agreed, old.clone()) {
                        Outcome::Done(_) => None,
                        Outcome::Refused(refusal) => {
                            assert!(agreed == was, "{case}: a refused one changes nothing");
                            let not = cluster::NotSwitched::decode(refusal.detail.as_slice());
                            Some(not.expect("why it did not switch").why)
                        }
                    };
                    assert!(why.is_some() || !knows, "{case}: taken after all");
                    switched = Some(why);
                }
                Comes::Undone => {
                    let undone = matches!(apply(&mut agreed, back()), Outcome::Done(_));
                    assert_eq!(undone, switched == Some(None), "{case}");
                }
            }
            let told = agreed.table::<ReportedUpTo>().told("w1");
            let follows = told.is_some_and(|(incarnation, _)| incarnation == 2);
            knows |= follows && has_not_left(&agreed, noted.as_deref());
        }
        let why = switched.expect("the switch is in each order");
        let hidden = why.is_none() && knows;
        assert!(!hidden, "{case}: it left, and nothing says so");
        (why, knows, agreed)
    };

    let since = "the worker it leaves has reported since it proposed the switch";
    let all = [
        Comes::FirstReport,
        Comes::Switch,
        Comes::Undone,
        Comes::CallOff,
    ];
    let (mut taken, mut refused) = (0, 0);
    for phase in [model::Phase::Running, model::Phase::Paused] {
        for before in [false, true] {
            let (why, knows, agreed) = played(all, phase, before);
            assert_eq!((why.as_deref(), knows), (Some(since), true));
            assert!(is_on(&agreed, "w1"));
            assert_eq!(seen(&agreed).moving, None);

            for number in 0..4_usize.pow(4) {
                let order = [1, 4, 16, 64].map(|place| all[number / place % 4]);
                if all.iter().any(|one| !order.contains(one)) {
                    continue;
                }
                let at = |one| order.iter().position(|comes| *comes == one);
                let (why, ..) = played(order, phase, before);
                let reported = at(Comes::FirstReport).min(at(Comes::CallOff));
                assert_eq!(why.is_none(), at(Comes::Switch) < reported, "{order:?}");
                match why {
                    None => taken += 1,
                    Some(_) => refused += 1,
                }
            }
        }
    }
    assert_eq!((taken, refused), (4 * 8, 4 * 16));
}
