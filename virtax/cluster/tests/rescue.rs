// SPDX-License-Identifier: Apache-2.0
#![allow(deprecated, reason = "compare and reload whole snapshots")]
use virtax_cluster::apply::{Outcome, Refusal, apply_to};
use virtax_cluster::proto::{self as p, change::Change, reported::Reported};
use virtax_cluster::state::{Machines, Members, Points, State, Volumes};
use virtax_cluster::{Whose, whose};
use virtax_machine::proto::{self as m, Phase};

fn apply(state: &mut State, change: Change) -> Outcome {
    apply_to(
        state,
        p::Change {
            change: Some(change),
        },
    )
}

/// The reason is general, and the detail beside it names the rule.
fn said(r: &Refusal) -> String {
    format!("{} {}", r.reason, String::from_utf8_lossy(&r.detail))
}

fn done(state: &mut State, change: Change) {
    if let Outcome::Refused(r) = apply(state, change) {
        panic!("{}", said(&r));
    }
}

fn refused(state: &mut State, change: Change) {
    let before = state.clone();
    assert!(matches!(apply(state, change), Outcome::Refused(_)));
    assert!(*state == before, "refusal changed state");
}

fn placed(state: &State) -> &p::Placed {
    state
        .table::<Machines>()
        .get(&"vm".into())
        .expect("fixture")
}

// The number stands for the program, and for the Linux under it where the program is the only one there.
fn report(by: &str, boot: u64, sequence: u64, what: Reported) -> Change {
    Change::Reported(p::Reported {
        by: by.into(),
        incarnation: boot,
        sequence,
        reported: Some(what),
        ..Default::default()
    })
}

fn runs_on(by: &str, program: u64, linux: u64) -> Change {
    Change::RunsOn(p::RunsOn {
        node: by.into(),
        incarnation: program,
        linux,
    })
}

fn transition(by: &str, boot: u64, seq: u64, to: Phase) -> Change {
    report(
        by,
        boot,
        seq,
        Reported::Transition(p::Transition {
            machine: "vm".into(),
            on: by.into(),
            to: to as i32,
        }),
    )
}

fn segment(at: u64) -> p::Segment {
    p::Segment {
        on: "pool".into(),
        at,
        ..Default::default()
    }
}

fn described(value: &str) -> m::Described {
    m::Described {
        labels: Some(m::Labels {
            labels: [("recovery".into(), value.into())].into(),
        }),
        ..Default::default()
    }
}

fn running(strict: bool) -> State {
    running_at(strict, virtax_cluster::APPLIES.to)
}

fn running_at(strict: bool, rules: u32) -> State {
    let mut state = State::decode(&prost::Message::encode_to_vec(&p::State {
        rules,
        ..Default::default()
    }))
    .expect("current rules");
    for worker in ["home", "peer"] {
        done(
            &mut state,
            Change::Join(p::JoinNode {
                name: worker.into(),
                at: worker.into(),
                kind: p::NodeKind::Worker as i32,
                applies: Some(virtax_cluster::APPLIES),
                has: Some(virtax_cluster::host_has()),
            }),
        );
        // Join checks compatibility. Built records the member's vote for a raise.
        done(
            &mut state,
            Change::Built(p::Built {
                node: worker.into(),
                build: "rescue".into(),
                applies: Some(virtax_cluster::APPLIES),
                ..Default::default()
            }),
        );
    }
    for disk in ["boot", "data"] {
        done(
            &mut state,
            Change::CreateDisk(p::CreateDisk {
                id: disk.into(),
                size: 1 << 30,
                live: format!("{disk}-live"),
                base: format!("{disk}-base"),
                ..Default::default()
            }),
        );
        done(
            &mut state,
            report(
                "",
                0,
                0,
                Reported::Ready(p::ReadyDisk {
                    disk: disk.into(),
                    ..Default::default()
                }),
            ),
        );
    }
    done(
        &mut state,
        Change::CreateMachine(p::CreateMachine {
            id: "vm".into(),
            on: "home".into(),
            described: strict.then(|| described("strict")),
            start: Some(m::Start {
                from: Some(m::start::From::Efi(m::FromEfi {
                    disk: "boot".into(),
                    size: Some(m::Size {
                        cpus: 1,
                        memory: 1 << 30,
                        most: None,
                    }),
                    ..Default::default()
                })),
            }),
            devices: vec![p::NewDevice {
                kind: Some(p::new_device::Kind::Block(m::BlockDevice {
                    name: "extra".into(),
                    disk: "data".into(),
                    ..Default::default()
                })),
            }],
            ..Default::default()
        }),
    );
    if strict {
        done(&mut state, runs_on("home", 11, 11));
    }
    done(&mut state, transition("home", 11, 1, Phase::Running));
    for (seq, disk) in [(2, "boot"), (3, "data")] {
        done(
            &mut state,
            report(
                "home",
                11,
                seq,
                Reported::Granted(p::reported::Granted {
                    by: "home".into(),
                    granted: Some(segment(seq)),
                    to: Some(p::StoredLayerName {
                        name: Some(p::stored_layer_name::Name::Disk(format!("{disk}-live"))),
                    }),
                    ..Default::default()
                }),
            ),
        );
    }
    announce(&mut state, "peer", 22);
    let loaded = State::decode(&state.encode()).expect("reload fixture");
    assert!(
        loaded == state,
        "fixture round trip: {:?}",
        state.differing_tables(&loaded)
    );
    state
}

fn announce(state: &mut State, node: &str, boot: u64) {
    if placed(state).recovery.is_some() {
        done(state, runs_on(node, boot, boot));
    }
    done(
        state,
        report(
            node,
            boot,
            1,
            Reported::Local(p::reported::Local::default()),
        ),
    );
}

#[tokio::test]
async fn strict_needs_a_node_key_before_proposal() {
    use virtax_cluster::{Cluster, Learner, Node, NodeAddress, NodeName, NotProposed, Worker};
    let node = Node::Learner(Learner::Worker(Worker {
        name: NodeName::from("home".to_owned()),
        at: NodeAddress::from("home".to_owned()),
    }));
    let cluster =
        Cluster::new(node, toml::from_str("controls=[]").expect("configuration")).expect("cluster");
    for strict in [false, true] {
        let c = Change::CreateMachine(p::CreateMachine {
            described: strict.then(|| described("strict")),
            ..Default::default()
        });
        let answer = cluster
            .proposer()
            .propose(p::Change { change: Some(c) })
            .await;
        if strict {
            assert!(matches!(answer, Err(NotProposed::Recovery(why)) if why.contains("node key")));
        } else {
            assert!(matches!(answer, Err(NotProposed::NoLeader)));
        }
    }
}

#[test]
fn stale_destination_boot() {
    let mut s = lost();
    let mut stale = claim("peer");
    stale.boot -= 1;
    refused(&mut s, Change::ReserveRescue(stale));
    done(&mut s, Change::ReserveRescue(claim("peer")));
    announce(&mut s, "peer", 23);
    refused(&mut s, Change::TakeOverMachine(take()));
}

#[test]
fn local_and_old_boot() {
    let mut s = running(true);
    done(&mut s, Change::ReserveRescue(claim("home")));
    let mut local = take();
    local.operation = "home".into();
    done(&mut s, Change::TakeOverMachine(local));
    let Change::FinishRescue(mut f) = finish() else {
        unreachable!()
    };
    f.operation = "home".into();
    f.opened = 1;
    refused(&mut s, Change::FinishRescue(f.clone()));
    f.opened = 2;
    done(&mut s, Change::FinishRescue(f));
    refused(&mut s, transition("home", 11, 4, Phase::Stopped));
    done(&mut s, runs_on("home", 22, 22));
    done(&mut s, transition("home", 22, 1, Phase::Paused));
    assert_eq!(placed(&s).phase(), Phase::Paused);
}

fn claim(to: &str) -> p::ReserveRescue {
    p::ReserveRescue {
        machine: "vm".into(),
        from: "home".into(),
        to: to.into(),
        operation: to.into(),
        expected_epoch: 1,
        previous_boot: 11,
        boot: 22,
    }
}

fn take() -> p::TakeOverMachine {
    p::TakeOverMachine {
        machine: "vm".into(),
        operation: "peer".into(),
        epoch: 2,
        boot: 22,
        save: 7,
        fenced: 2,
        volumes: [(2, "boot"), (3, "data")]
            .into_iter()
            .map(|(at, disk)| p::switch::Volume {
                volume: disk.into(),
                live: format!("{disk}-live"),
                end: at * 4096,
                sequence: at,
                held: vec![segment(at)],
            })
            .collect(),
    }
}

fn finish() -> Change {
    Change::FinishRescue(p::FinishRescue {
        machine: "vm".into(),
        operation: "peer".into(),
        epoch: 2,
        boot: 22,
        opened: 2,
    })
}

#[test]
fn owner_number_does_not_wrap() {
    for current in [u64::MAX - 1, u64::MAX] {
        let mut s = lost();
        let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), |m| {
            m.recovery.as_mut().expect("strict").epoch = current;
        }) else {
            panic!("missing machine")
        };
        let mut c = claim("peer");
        c.expected_epoch = current;
        if current == u64::MAX {
            refused(&mut s, Change::ReserveRescue(c));
        } else {
            done(&mut s, Change::ReserveRescue(c));
        }
        assert_eq!(
            placed(&s).recovery.as_ref().expect("strict").epoch,
            u64::MAX
        );
    }
}

#[test]
fn race_both_doors() {
    for (a, b) in [("home", "peer"), ("peer", "home")] {
        let mut s = if a == "peer" { lost() } else { running(true) };
        done(&mut s, Change::ReserveRescue(claim(a)));
        refused(&mut s, Change::ReserveRescue(claim(b)));
        assert_eq!(placed(&s).recovery.as_ref().expect("fixture").epoch, 2);
    }
}

#[test]
fn stale_report() {
    let mut s = lost();
    let mut wrong = claim("home");
    wrong.previous_boot += 1;
    refused(&mut s, Change::ReserveRescue(wrong));
    done(&mut s, Change::ReserveRescue(claim("peer")));
    refused(&mut s, transition("home", 11, 4, Phase::Stopped));
    done(&mut s, Change::TakeOverMachine(take()));
    refused(&mut s, transition("peer", 22, 1, Phase::Running));
    done(&mut s, finish());
    refused(&mut s, transition("home", 11, 5, Phase::Stopped));
    refused(&mut s, transition("peer", 21, 6, Phase::Stopped));
    refused(&mut s, transition("", 0, 0, Phase::Stopped));
    done(&mut s, transition("peer", 22, 2, Phase::Paused));
    assert_eq!(placed(&s).phase(), Phase::Paused);
}

#[test]
fn wrong_disk() {
    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    refused(&mut s, finish());
    for flaw in 0..7 {
        let mut t = take();
        match flaw {
            0 => {
                t.volumes.pop();
            }
            1 => t.volumes[1] = t.volumes[0].clone(),
            2 => t.volumes[1].live = "old".into(),
            3 => t.volumes[1].held.clear(),
            4 => t.volumes[0].held.push(segment(2)),
            5 => t.volumes[0].held[0].at = 3,
            _ => t.fenced = 1,
        }
        refused(&mut s, Change::TakeOverMachine(t));
    }
    done(&mut s, Change::TakeOverMachine(take()));
    for d in take().volumes {
        let v = s.table::<Volumes>().get(&d.volume).expect("fixture");
        assert_eq!(v.open.as_deref(), Some("peer"));
        assert_eq!(v.held.as_deref(), Some("peer"));
        let left = v.left.as_ref().expect("fixture");
        assert_eq!(
            (&left.layer, left.end, left.sequence),
            (&d.live, d.end, d.sequence)
        );
    }
    let held: Vec<_> = s
        .segments()
        .iter()
        .filter_map(|v| match &v.r#use {
            Some(p::segment::Use::Held(h)) => Some(h.by.as_str()),
            _ => None,
        })
        .collect();
    assert_eq!(held, ["peer", "peer"]);
}

#[test]
fn duplicate_after_reload() {
    let mut s = lost();
    for c in [
        Change::ReserveRescue(claim("peer")),
        Change::TakeOverMachine(take()),
        finish(),
    ] {
        let outcome = apply(&mut s, c.clone());
        assert!(matches!(outcome, Outcome::Done(_)), "{outcome:?}");
        let mut again = State::decode(&s.encode()).expect("fixture");
        assert!(again == s, "round trip: {:?}", s.differing_tables(&again));
        assert_eq!(apply(&mut again, c), outcome);
        assert!(again == s);
        s = again;
    }
    let r = placed(&s).recovery.as_ref().expect("fixture");
    assert_eq!((r.epoch, r.save, r.restore_required), (2, 7, false));
    let mut bad = take();
    bad.save += 1;
    refused(&mut s, Change::TakeOverMachine(bad));
    let mut next = claim("home");
    next.expected_epoch = 2;
    next.from = "peer".into();
    next.previous_boot = 22;
    next.boot = 33;
    announce(&mut s, "home", 33);
    done(&mut s, found("home", p::Found::Alive));
    done(&mut s, found("peer", p::Found::Dead));
    done(&mut s, Change::ReserveRescue(next));
    assert_eq!(placed(&s).recovery.as_ref().expect("fixture").epoch, 3);
    refused(&mut s, finish());
}

#[test]
fn ordinary_commands_and_mode() {
    let mut s = running(false);
    assert!(placed(&s).recovery.is_none());
    refused(&mut s, Change::ReserveRescue(claim("peer")));
    let mut replay = State::decode(&s.encode()).expect("fixture");
    for c in [
        transition("home", 11, 4, Phase::Paused),
        transition("home", 11, 5, Phase::Running),
    ] {
        let actual = apply(&mut s, c.clone());
        assert!(matches!(actual, Outcome::Done(_)));
        assert_eq!(actual, apply(&mut replay, c));
        assert!(s == replay);
    }
    let mut strict = running(true);
    for (state, label) in [(&mut strict, "keep"), (&mut s, "strict")] {
        refused(
            state,
            Change::UpdateMachine(p::UpdateMachine {
                machine: "vm".into(),
                described: Some(described(label)),
            }),
        );
    }
    done(
        &mut strict,
        Change::Health(p::FoundHealth {
            node: "home".into(),
            found: p::Found::Crashed as i32,
        }),
    );
    let member = strict
        .table::<Members>()
        .get(&"home".into())
        .expect("fixture");
    assert_eq!(member.health(), p::Health::Crashed);
}

#[test]
fn refused_owner_can_pass_an_unfinished_reservation() {
    for carried in [false, true] {
        let mut s = lost();
        done(&mut s, Change::ReserveRescue(claim("peer")));
        if carried {
            done(&mut s, Change::TakeOverMachine(take()));
        }
        let mut s = State::decode(&s.encode()).expect("restart");
        done(&mut s, found("home", p::Found::Alive));
        if carried {
            done(&mut s, found("peer", p::Found::Dead));
        }
        let mut back = claim("home");
        back.operation = "back".into();
        back.boot = 11;
        back.expected_epoch = 2;
        if carried {
            back.from = "peer".into();
            back.previous_boot = 22;
        }
        if carried {
            let mut stale = back.clone();
            stale.boot -= 1;
            refused(&mut s, Change::ReserveRescue(stale));
        }
        done(&mut s, Change::ReserveRescue(back));
        refused(&mut s, Change::TakeOverMachine(take()));
        refused(&mut s, finish());
        let mut t = take();
        t.operation = "back".into();
        t.boot = 11;
        t.epoch = 3;
        t.fenced = 3;
        done(&mut s, Change::TakeOverMachine(t));
        done(
            &mut s,
            Change::FinishRescue(p::FinishRescue {
                machine: "vm".into(),
                operation: "back".into(),
                epoch: 3,
                boot: 11,
                opened: 3,
            }),
        );
        let r = placed(&s).recovery.as_ref().unwrap();
        assert_eq!((r.epoch, r.boot, r.restore_required), (3, 11, false));
    }
}

const TAGGED: u32 = (1 << 31) | 9;

fn found(node: &str, found: p::Found) -> Change {
    Change::Health(p::FoundHealth {
        node: node.into(),
        found: found as i32,
    })
}

fn health(how: p::Found) -> Change {
    found("peer", how)
}

/// A machine whose server is gone.
fn lost() -> State {
    let mut s = running(true);
    done(&mut s, found("home", p::Found::Dead));
    s
}

/// No change brings a strict machine into a move. The claim does not lean on
/// that: with a move in its record, made by hand here, it is refused.
#[test]
fn a_machine_in_a_move_is_not_claimed() {
    let by_hand: [fn(&mut p::Placed); 3] = [
        |m| m.moving = Some("peer".into()),
        |m| m.arriving = Some(Default::default()),
        |m| m.from = Some("peer".into()),
    ];
    for in_a_move in by_hand {
        let mut s = lost();
        let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), in_a_move) else {
            panic!("missing machine")
        };
        let claimed = Change::ReserveRescue(claim("peer"));
        refused_for(&mut s, claimed, "phase or move changed");
    }
    done(&mut lost(), Change::ReserveRescue(claim("peer")));
}

fn strict_changes() -> [Change; 6] {
    [
        Change::CreateMachine(p::CreateMachine {
            id: "new".into(),
            described: Some(described("strict")),
            ..Default::default()
        }),
        Change::UpdateMachine(p::UpdateMachine {
            machine: "vm".into(),
            described: Some(described("strict")),
        }),
        Change::ReserveRescue(claim("peer")),
        Change::TakeOverMachine(take()),
        finish(),
        health(p::Found::Crashed),
    ]
}

#[test]
fn rescue_rules_refuse_before_the_raise() {
    let mut s = running_at(false, 9);
    let before = s.encode();
    for c in strict_changes().into_iter().take(5) {
        let label = matches!(c, Change::CreateMachine(_) | Change::UpdateMachine(_));
        let Outcome::Refused(r) = apply(&mut s, c) else {
            panic!("accepted before raise")
        };
        let why = r.decode::<p::Malformed>().expect("malformed change").what;
        if label {
            assert_eq!(
                r.reason, why,
                "the caller needs the fix in the status message"
            );
        }
        assert!(
            if label {
                why.contains("upgrade") && why.contains("recovery=strict")
            } else {
                why.contains("change is empty")
            },
            "{why}"
        );
        assert!(before == s.encode());
    }
}

#[test]
fn rescue_rules_crash_below_is_dead() {
    let mut s = running_at(false, 9);
    done(&mut s, health(p::Found::Crashed));
    assert_eq!(
        s.table::<Members>().get(&"peer".into()).unwrap().health(),
        p::Health::Dead
    );
}

#[tokio::test]
async fn rescue_rules_block_even_a_keyed_sender_without_agreement() {
    use virtax_cluster::{Cluster, Learner, Node, NodeAddress, NodeName, NotProposed, Worker};
    let node = Node::Learner(Learner::Worker(Worker {
        name: NodeName::from("home".to_owned()),
        at: NodeAddress::from("home".to_owned()),
    }));
    let cluster = Cluster::new(
        node,
        toml::from_str("controls=[]\nnode_key=\"node\"").unwrap(),
    )
    .unwrap();
    for c in strict_changes() {
        let result = cluster
            .proposer()
            .propose(p::Change { change: Some(c) })
            .await;
        assert!(
            matches!(&result, Err(NotProposed::Recovery(why)) if why.contains("upgrade")),
            "{result:?}"
        );
    }
}

fn snapshot_at(s: &State, rules: u32) -> State {
    // proto::State alone omits the cluster's separately encoded tables.
    State::decode(&s.encode())
        .expect("snapshot with tables")
        .with_rules(rules)
}

#[test]
fn rescue_rules_ordinary_replay_and_upgrade_from_snapshot() {
    let mut old = running_at(false, 9);
    let mut new = running(false);
    assert_eq!(virtax_cluster::rules_of(&new), TAGGED);
    for c in [
        transition("home", 11, 4, Phase::Paused),
        transition("home", 11, 5, Phase::Running),
        health(p::Found::Dead),
        health(p::Found::Alive),
    ] {
        assert_eq!(apply(&mut old, c.clone()), apply(&mut new, c));
        assert!(snapshot_at(&old, TAGGED).encode() == new.encode());
    }
    let mut resumed = State::decode(&old.encode()).unwrap();
    assert!(resumed.encode() == old.encode());
    done(
        &mut resumed,
        Change::RaiseRules(p::RaiseRules { to: TAGGED }),
    );
    assert!(resumed.encode() == new.encode());
    assert!(placed(&resumed).recovery.is_none());
}

#[test]
fn rescue_rules_raise_during_a_rescue() {
    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    // A member that is away holds each raise back.
    done(&mut s, found("home", p::Found::Alive));
    // A pre-gate build could have kept an in-flight reservation at nine.
    let mut below = snapshot_at(&s, 9);
    refused(&mut below, Change::TakeOverMachine(take()));
    refused(&mut below, finish());
    done(&mut below, Change::RaiseRules(p::RaiseRules { to: TAGGED }));
    assert!(s.encode() == below.encode());
    // A delayed duplicate raise must leave the reservation alone.
    refused(&mut s, Change::RaiseRules(p::RaiseRules { to: TAGGED }));
    let mut replay = State::decode(&below.encode()).unwrap();
    for c in [Change::TakeOverMachine(take()), finish()] {
        done(&mut s, c.clone());
        done(&mut replay, c);
        assert!(s.encode() == replay.encode());
    }
}

#[test]
fn restarted_destination_can_be_replaced_at_either_boundary() {
    for carried in [false, true] {
        let mut s = lost();
        done(&mut s, Change::ReserveRescue(claim("peer")));
        if carried {
            done(&mut s, Change::TakeOverMachine(take()));
        }
        announce(&mut s, "peer", 23);
        let mut s = State::decode(&s.encode()).unwrap();
        refused(&mut s, finish());
        if !carried {
            refused(&mut s, Change::TakeOverMachine(take()));
        }
        // The new Linux of the destination has no right of the one before it.
        refused(&mut s, transition("peer", 23, 2, Phase::Running));
        let mut next = claim("peer");
        next.expected_epoch = 2;
        next.operation = "restart".into();
        next.boot = 23;
        if carried {
            next.from = "peer".into();
            next.previous_boot = 22;
        }
        done(&mut s, Change::ReserveRescue(next));
        let check = |s: &mut State| {
            *s = State::decode(&s.encode()).unwrap();
            refused(s, Change::TakeOverMachine(take()));
            refused(s, finish());
        };
        check(&mut s);
        let mut t = take();
        t.operation = "restart".into();
        t.epoch = 3;
        t.fenced = 3;
        t.boot = 23;
        done(&mut s, Change::TakeOverMachine(t));
        check(&mut s);
        done(
            &mut s,
            Change::FinishRescue(p::FinishRescue {
                machine: "vm".into(),
                operation: "restart".into(),
                epoch: 3,
                boot: 23,
                opened: 3,
            }),
        );
        check(&mut s);
        let r = placed(&s).recovery.as_ref().unwrap();
        assert_eq!((r.epoch, r.boot, r.restore_required), (3, 23, false));
    }
}

fn stop() -> Change {
    Change::StopMachine(p::StopMachine {
        machine: "vm".into(),
        force: true,
        grace: 0,
    })
}

fn start(on: &str) -> Change {
    Change::StartMachine(p::StartMachine {
        machine: "vm".into(),
        on: on.into(),
    })
}

fn owner(s: &State) -> (u64, u64) {
    let r = placed(s).recovery.as_ref().expect("strict");
    (r.epoch, r.boot)
}

#[test]
fn a_worker_restart_keeps_the_linux_owners_grant_stop_and_start() {
    for strict in [false, true] {
        let mut s = running(strict);
        done(&mut s, runs_on("home", 77, 11));
        let grant = Reported::Granted(p::reported::Granted {
            by: "home".into(),
            granted: Some(segment(4)),
            to: Some(p::StoredLayerName {
                name: Some(p::stored_layer_name::Name::Disk("data-live".into())),
            }),
            ..Default::default()
        });
        done(&mut s, report("home", 77, 1, grant));
        done(&mut s, stop());
        done(&mut s, transition("home", 77, 2, Phase::Stopped));
        assert_eq!(placed(&s).phase(), Phase::Stopped);
        done(&mut s, start("home"));
        if strict {
            // The owner is a Linux, so a program that has not said its own cannot make one.
            refused(&mut s, transition("home", 78, 1, Phase::Running));
        }
        done(&mut s, transition("home", 77, 3, Phase::Running));
        assert_eq!(placed(&s).phase(), Phase::Running);
        if strict {
            assert_eq!(owner(&s), (2, 11));
            // A program that has not said its Linux, and one that says another Linux.
            refused(&mut s, transition("home", 78, 1, Phase::Stopped));
            done(&mut s, runs_on("home", 78, 12));
            refused(&mut s, transition("home", 78, 1, Phase::Stopped));
        }
    }
}

#[test]
fn a_stopped_machine_lets_its_disks_go_and_starts_anywhere_under_a_new_number() {
    for strict in [false, true] {
        let mut s = running(strict);
        done(&mut s, stop());
        done(&mut s, transition("home", 11, 4, Phase::Stopped));
        // Its server starts again before the disks are let go.
        done(&mut s, runs_on("home", 12, 12));
        let let_go = Reported::Dropped(p::reported::Dropped {
            node: "home".into(),
            volumes: vec!["boot".into(), "data".into()],
        });
        done(&mut s, report("home", 12, 1, let_go));
        for disk in ["boot", "data"] {
            assert_eq!(s.table::<Volumes>().get(&disk.into()).unwrap().held, None);
        }
        done(&mut s, start("peer"));
        done(&mut s, transition("peer", 22, 2, Phase::Running));
        if strict {
            assert_eq!(owner(&s), (2, 22));
            // A claim of the run that ended.
            refused(&mut s, Change::ReserveRescue(claim("home")));
        }
        let late = apply(&mut s, transition("home", 12, 2, Phase::Running));
        assert!(matches!(late, Outcome::Refused(_)));
    }
}

#[test]
fn the_next_linux_of_a_server_claims_its_machine_unless_it_was_given_away() {
    let claimed = || {
        let mut s = running(true);
        done(&mut s, runs_on("home", 22, 22));
        refused(&mut s, transition("home", 22, 1, Phase::Running));
        done(&mut s, Change::ReserveRescue(claim("home")));
        s
    };
    let mut s = claimed();
    let mut t = take();
    t.operation = "home".into();
    done(&mut s, Change::TakeOverMachine(t));
    done(
        &mut s,
        Change::FinishRescue(p::FinishRescue {
            machine: "vm".into(),
            operation: "home".into(),
            epoch: 2,
            boot: 22,
            opened: 2,
        }),
    );
    done(&mut s, transition("home", 22, 1, Phase::Running));
    assert_eq!(owner(&s), (2, 22));

    // It was away for long, and the peer has the machine: with the number that it knows, and with the current one.
    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, Change::TakeOverMachine(take()));
    done(&mut s, finish());
    for (expected_epoch, previous_boot) in [(1, 11), (2, 11), (2, 22)] {
        let mut late = claim("home");
        late.boot = 33;
        (late.expected_epoch, late.previous_boot) = (expected_epoch, previous_boot);
        refused(&mut s, Change::ReserveRescue(late));
    }
    done(&mut s, runs_on("home", 33, 33));
    refused(&mut s, transition("home", 33, 1, Phase::Running));
}

#[test]
fn a_program_that_ended_does_not_speak_for_the_linux_after_it() {
    let mut s = running(true);
    done(&mut s, runs_on("home", 12, 12));
    done(&mut s, runs_on("home", 11, 11));
    refused(&mut s, transition("home", 11, 9, Phase::Paused));
    for (program, linux) in [(0, 12), (13, 0)] {
        refused(&mut s, runs_on("home", program, linux));
    }
    refused(&mut s, runs_on("nowhere", 1, 1));
    refused(&mut running_at(false, 9), runs_on("home", 12, 12));
}

fn refused_for(state: &mut State, change: Change, why: &str) {
    let before = state.clone();
    let Outcome::Refused(r) = apply(state, change) else {
        panic!("accepted, and not refused for: {why}")
    };
    assert!(said(&r).contains(why), "{} instead of: {why}", said(&r));
    assert!(*state == before, "refusal changed state");
}

fn drain(node: &str) -> Change {
    Change::Drain(p::DrainNode { node: node.into() })
}

/// The machine goes on with the peer, from save 7 and under owner number 2.
fn rescued() -> State {
    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, Change::TakeOverMachine(take()));
    done(&mut s, finish());
    s
}

#[test]
fn a_claim_names_the_place_of_the_machine_and_a_server_that_can_take_it() {
    let placement = "source placement, phase or move changed";
    let mut elsewhere = claim("home");
    elsewhere.from = "peer".into();
    refused_for(
        &mut running(true),
        Change::ReserveRescue(elsewhere),
        placement,
    );

    let mut s = lost();
    let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), |m| m.set_phase(Phase::Stopped))
    else {
        panic!("missing machine")
    };
    refused_for(&mut s, Change::ReserveRescue(claim("peer")), placement);

    let mut s = running(true);
    done(&mut s, drain("peer"));
    refused_for(
        &mut s,
        Change::ReserveRescue(claim("peer")),
        "destination does not take machines",
    );

    let mut s = lost();
    done(
        &mut s,
        Change::Capacity(p::Capacity {
            node: "peer".into(),
            cpus: 1,
            memory_total: 1 << 29,
            ..Default::default()
        }),
    );
    refused(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, found("home", p::Found::Alive));
    done(&mut s, Change::ReserveRescue(claim("home")));

    // A second claim cannot go by the name of the one before it.
    let mut again = claim("home");
    again.expected_epoch = 2;
    again.boot = 23;
    refused_for(&mut s, Change::ReserveRescue(again.clone()), "competing");
    again.operation = "again".into();
    done(&mut s, Change::ReserveRescue(again));
}

#[test]
fn what_changed_after_the_claim_stops_the_take_over() {
    let claimed = || {
        let mut s = lost();
        done(&mut s, Change::ReserveRescue(claim("peer")));
        s
    };
    let mut s = claimed();
    done(&mut s, drain("peer"));
    refused_for(
        &mut s,
        Change::TakeOverMachine(take()),
        "destination does not take machines",
    );

    let mut s = claimed();
    let Some(Ok(())) = s.update::<Volumes, _>(&"data".into(), |v| v.held = Some("third".into()))
    else {
        panic!("missing volume")
    };
    refused_for(
        &mut s,
        Change::TakeOverMachine(take()),
        "live layer has another holder",
    );

    let mut s = claimed();
    done(&mut s, Change::TakeOverMachine(take()));
    let mut other = take();
    other.save += 1;
    refused_for(&mut s, Change::TakeOverMachine(other), "different takeover");
}

#[test]
fn a_rescue_ends_only_after_a_take_over_and_never_goes_to_an_older_save() {
    // At the machine's own server nothing but the take-over shows that its disks were put back.
    let mut s = running(true);
    done(&mut s, Change::ReserveRescue(claim("home")));
    let Change::FinishRescue(mut early) = finish() else {
        unreachable!()
    };
    early.operation = "home".into();
    refused_for(&mut s, Change::FinishRescue(early), "missing takeover");

    let mut s = rescued();
    announce(&mut s, "home", 33);
    let mut next = claim("home");
    next.from = "peer".into();
    (next.expected_epoch, next.previous_boot, next.boot) = (2, 22, 33);
    done(&mut s, found("home", p::Found::Alive));
    done(&mut s, found("peer", p::Found::Dead));
    done(&mut s, Change::ReserveRescue(next));
    let mut t = take();
    t.operation = "home".into();
    (t.epoch, t.fenced, t.boot, t.save) = (3, 3, 33, 6);
    refused_for(&mut s, Change::TakeOverMachine(t.clone()), "old save");
    t.save = 7;
    done(&mut s, Change::TakeOverMachine(t));
}

#[test]
fn only_the_owner_speaks_for_the_disks() {
    let layer = || p::StoredLayerName {
        name: Some(p::stored_layer_name::Name::Disk("data-live".into())),
    };
    let reports: [fn(&str, p::StoredLayerName) -> Reported; 6] = [
        |_, _| {
            Reported::Frozen(p::reported::Frozen {
                frozen: "data".into(),
                live: "data-live-2".into(),
            })
        },
        |_, _| {
            Reported::DiskWaiting(p::reported::DiskWaiting {
                disk: "data".into(),
                why: Some("room".into()),
            })
        },
        |by, layer| {
            Reported::Granted(p::reported::Granted {
                by: by.into(),
                granted: Some(segment(9)),
                to: Some(layer),
                ..Default::default()
            })
        },
        |by, layer| {
            Reported::GivenBack(p::reported::GivenBack {
                layer: Some(layer),
                segments: vec![p::SegmentAt {
                    on: "pool".into(),
                    at: 3,
                }],
                node: by.into(),
                ..Default::default()
            })
        },
        |_, layer| Reported::Whole(layer),
        |by, _| {
            Reported::Dropped(p::reported::Dropped {
                node: by.into(),
                volumes: vec!["data".into()],
            })
        },
    ];
    for what in reports {
        let mut s = rescued();
        refused_for(
            &mut s,
            report("home", 11, 9, what("home", layer())),
            "not from the active owner",
        );
        done(&mut s, report("peer", 22, 9, what("peer", layer())));
    }
}

#[test]
fn a_strict_machine_is_not_moved_and_its_disk_stays_as_it_is_during_a_rescue() {
    let ways = || {
        [
            Change::MoveMachine(p::MoveMachine {
                machine: "vm".into(),
                to: "peer".into(),
                ..Default::default()
            }),
            Change::Switch(p::Switch {
                machine: "vm".into(),
                from: "home".into(),
                to: "peer".into(),
                volumes: take().volumes,
                ..Default::default()
            }),
            Change::BringBack(p::BringBack {
                machine: "vm".into(),
                from: "home".into(),
                to: "peer".into(),
            }),
        ]
    };
    for way in ways() {
        refused_for(
            &mut running(true),
            way,
            "strict machine requires a completed rescue",
        );
    }
    let [move_it, ..] = ways();
    done(&mut running(false), move_it);

    let grow = |size| {
        Change::GrowDisk(p::GrowDisk {
            disk: "data".into(),
            size,
        })
    };
    let mut s = running(true);
    done(&mut s, grow(2 << 30));
    done(&mut s, found("home", p::Found::Dead));
    done(&mut s, Change::ReserveRescue(claim("peer")));
    refused_for(&mut s, grow(3 << 30), "not from the active owner");
    done(&mut s, Change::TakeOverMachine(take()));
    done(&mut s, finish());
    done(&mut s, grow(3 << 30));
}

#[test]
fn a_machine_is_not_claimed_from_a_server_that_runs_it() {
    let alive = "the server that has the machine is alive";
    let mut s = running(true);
    refused_for(&mut s, Change::ReserveRescue(claim("peer")), alive);
    // The server is there again with another Linux, or it crashed and only its memory counts.
    for change in [
        runs_on("home", 12, 12),
        found("home", p::Found::Crashed),
        found("home", p::Found::Dead),
    ] {
        let mut s = running(true);
        done(&mut s, change);
        done(&mut s, Change::ReserveRescue(claim("peer")));
    }
}

#[test]
fn a_stop_ends_a_rescue_that_cannot_end_and_only_while_the_machine_runs_nowhere() {
    for carried in [false, true] {
        let mut s = lost();
        done(&mut s, Change::ReserveRescue(claim("peer")));
        if carried {
            done(&mut s, Change::TakeOverMachine(take()));
            refused_for(
                &mut s,
                stop(),
                "the server that takes the machine over is alive and may run it",
            );
            announce(&mut s, "peer", 23);
        }
        done(&mut s, found("home", p::Found::Alive));
        refused_for(&mut s, stop(), "the server that had the machine is alive");
        done(&mut s, found("home", p::Found::Dead));

        done(&mut s, stop());
        assert_eq!(placed(&s).phase(), Phase::Stopped);
        assert_eq!(placed(&s).on, None);
        assert_eq!(owner(&s), (3, 0));
        for late in [
            Change::ReserveRescue(claim("peer")),
            Change::TakeOverMachine(take()),
            finish(),
        ] {
            refused(&mut s, late);
        }
        for by in ["home", "peer"] {
            let boot = if by == "home" { 11 } else { 22 };
            let late = apply(&mut s, transition(by, boot, 9, Phase::Running));
            assert!(matches!(late, Outcome::Refused(_)), "{late:?}");
        }
        let mut s = State::decode(&s.encode()).unwrap();
        done(
            &mut s,
            Change::RemoveMachine(p::RemoveMachine {
                machine: "vm".into(),
            }),
        );
    }
}

#[test]
fn a_machine_starts_again_after_a_rescue_was_given_up() {
    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, stop());
    // The server that had it may still write its disks, so another one waits until they are let go.
    done(&mut s, start("peer"));
    assert_eq!(placed(&s).on, None);
    refused(&mut s, transition("peer", 22, 2, Phase::Running));
    done(&mut s, found("home", p::Found::Alive));
    let let_go = Reported::Dropped(p::reported::Dropped {
        node: "home".into(),
        volumes: vec!["boot".into(), "data".into()],
    });
    done(&mut s, report("home", 11, 9, let_go));
    done(&mut s, transition("peer", 22, 2, Phase::Running));
    assert_eq!(owner(&s), (3, 22));
}

/// A machine that a leader without these rules labelled, after the raise.
fn labelled_before_the_raise() -> State {
    let mut s = running_at(false, 9);
    let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), |m| {
        m.labels.insert("recovery".into(), "strict".into());
        m.labels.insert("app".into(), "db".into());
    }) else {
        panic!("missing machine")
    };
    done(&mut s, Change::RaiseRules(p::RaiseRules { to: TAGGED }));
    // Only under the new rules can a server say which Linux it runs.
    done(&mut s, runs_on("home", 11, 11));
    done(&mut s, runs_on("peer", 22, 22));
    s
}

fn label(value: &str) -> Change {
    Change::UpdateMachine(p::UpdateMachine {
        machine: "vm".into(),
        described: Some(described(value)),
    })
}

#[test]
fn a_label_from_before_the_raise_makes_a_machine_strict_once_it_is_stopped() {
    let mut s = labelled_before_the_raise();
    assert!(placed(&s).recovery.is_none());
    let commands = "vx machine stop vm. Once it is stopped, make it strict with: \
                    vx machine update vm --label 'app=db' --label 'recovery=strict'";
    refused_for(&mut s, label("strict"), commands);
    done(&mut s, stop());
    refused_for(&mut s, label("strict"), commands);
    done(&mut s, transition("home", 11, 9, Phase::Stopped));
    done(&mut s, label("strict"));
    assert_eq!(owner(&s), (1, 0));
    done(&mut s, start("home"));
    done(&mut s, transition("home", 11, 10, Phase::Running));
    assert_eq!(owner(&s), (1, 11));
    done(&mut s, found("home", p::Found::Dead));
    done(&mut s, Change::ReserveRescue(claim("peer")));

    // Without the label it stays what it is, and a machine that never had it is not made strict.
    let mut s = labelled_before_the_raise();
    done(&mut s, label("keep"));
    assert!(placed(&s).recovery.is_none());
    done(&mut s, stop());
    done(&mut s, transition("home", 11, 9, Phase::Stopped));
    refused_for(
        &mut s,
        label("strict"),
        "recovery mode is fixed at creation",
    );
}

/// What the Linux before the crash, the one after it and the neighbour are told.
fn told(s: &State) -> [Whose; 3] {
    // As the current owner would ask: with the owner number the record holds now, or 0 if the machine is gone.
    let epoch = s
        .table::<Machines>()
        .get(&"vm".into())
        .and_then(|m| m.recovery.as_ref())
        .map_or(0, |r| r.epoch);
    [("home", 11), ("home", 22), ("peer", 22)]
        .map(|(node, linux)| whose(s, "vm", node, linux, epoch))
}

fn not_decided(w: &Whose, why: &str) -> bool {
    matches!(w, Whose::NotDecided(said) if said.contains(why))
}

#[test]
fn a_strict_machine_belongs_to_the_linux_that_the_record_names_and_to_no_other() {
    let at = |node: &str| Whose::Anothers(node.into());
    let s = running(true);
    let [old, next, peer] = told(&s);
    assert_eq!((old, peer), (Whose::Ours, at("home")));
    assert!(
        not_decided(&next, "no vote gave it to this one"),
        "{next:?}"
    );
    let mut unknown = running(true);
    let Some(Ok(())) = unknown.update::<Machines, _>(&"vm".into(), |m| {
        m.recovery.as_mut().expect("strict").boot = 0;
    }) else {
        panic!("missing machine")
    };
    for (s, linux) in [(&s, 0), (&unknown, 0), (&unknown, 11)] {
        let w = whose(s, "vm", "home", linux, 1);
        assert!(not_decided(&w, "no vote"), "asked as {linux}: {w:?}");
    }

    // Through either door it is decided for all of them at once, and only when the new owner has said the last word.
    for door in ["home", "peer"] {
        let mut s = if door == "peer" {
            lost()
        } else {
            running(true)
        };
        done(&mut s, Change::ReserveRescue(claim(door)));
        for w in told(&s) {
            assert!(not_decided(&w, "its vote has not ended"), "{door}: {w:?}");
        }
        let mut taken = take();
        taken.operation = door.into();
        done(&mut s, Change::TakeOverMachine(taken));
        let mine = usize::from(door == "peer") + 1;
        let before = told(&s);
        assert!(
            not_decided(&before[mine], "opened its disks"),
            "{door}: {before:?}"
        );
        done(
            &mut s,
            Change::FinishRescue(p::FinishRescue {
                machine: "vm".into(),
                operation: door.into(),
                epoch: 2,
                boot: 22,
                opened: 2,
            }),
        );
        let after = told(&s);
        assert_eq!(after[mine], Whose::Ours, "{door}");
        for (n, w) in after.iter().enumerate().filter(|(n, _)| *n != mine) {
            assert!(
                *w == at(door) || (door == "home" && n == 0 && not_decided(w, "no vote")),
                "{door}, asker {n}: {w:?}"
            );
        }
        // The answer survives a restart of the cluster's node.
        assert_eq!(told(&State::decode(&s.encode()).unwrap()), after);
    }
}

#[test]
fn a_machine_that_was_stopped_given_up_or_removed_runs_on_no_server() {
    let over = [Whose::Over, Whose::Over, Whose::Over];
    let mut s = running(true);
    done(&mut s, stop());
    // The one that runs it is the one that ends it.
    assert_eq!(told(&s)[0], Whose::Ours);
    done(&mut s, transition("home", 11, 9, Phase::Stopped));
    assert_eq!(told(&s), over);
    done(&mut s, start("peer"));
    assert_eq!(told(&s), over, "the run before the next start");

    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, stop());
    assert_eq!(told(&s), over, "given up");
    done(
        &mut s,
        Change::RemoveMachine(p::RemoveMachine {
            machine: "vm".into(),
        }),
    );
    assert_eq!(told(&s), over, "removed");
    assert_eq!(whose(&running(false), "vm", "peer", 22, 1), Whose::Ordinary);
}

#[test]
fn a_copy_of_an_owner_number_a_rescue_moved_past_is_not_told_ours() {
    // The machine is reserved for the peer, given up, then started again on the peer under the same Linux. The new
    // run has a later owner number. A copy from before, on the same server and Linux, must not be told it is this
    // server's: that would be two servers running one machine.
    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, stop());
    done(&mut s, start("peer"));
    done(&mut s, found("home", p::Found::Alive));
    done(
        &mut s,
        report(
            "home",
            11,
            9,
            Reported::Dropped(p::reported::Dropped {
                node: "home".into(),
                volumes: vec!["boot".into(), "data".into()],
            }),
        ),
    );
    done(&mut s, transition("peer", 22, 2, Phase::Running));
    let (now, boot) = owner(&s);
    assert_eq!(boot, 22);
    assert_eq!(whose(&s, "vm", "peer", 22, now), Whose::Ours);
    for past in 1..now {
        assert_eq!(
            whose(&s, "vm", "peer", 22, past),
            Whose::Over,
            "a copy of owner number {past}, which the rescue moved past, is not this server's to run"
        );
    }
}

#[test]
fn an_over_limit_update_that_is_refused_adopts_nothing() {
    let mut s = labelled_before_the_raise();
    done(&mut s, stop());
    done(&mut s, transition("home", 11, 9, Phase::Stopped));
    let before = s.encode();
    let mut labels: std::collections::HashMap<String, String> =
        (0..256).map(|i| (format!("k{i}"), "v".into())).collect();
    labels.insert("recovery".into(), "strict".into());
    let over = Change::UpdateMachine(p::UpdateMachine {
        machine: "vm".into(),
        described: Some(m::Described {
            labels: Some(m::Labels { labels }),
            ..Default::default()
        }),
    });
    assert!(matches!(apply(&mut s, over), Outcome::Refused(_)));
    assert!(
        placed(&s).recovery.is_none(),
        "a refused update made it strict"
    );
    assert!(s.encode() == before, "a refused update changed the state");
}

/// The help a running machine gives names a `vx machine update` command, and a label value is the operator's text.
#[test]
fn the_help_to_adopt_a_running_machine_quotes_its_labels() {
    // A value with a quote is escaped, so it cannot end its word and begin a command of its own.
    let mut s = labelled_before_the_raise();
    let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), |m| {
        m.labels.insert("note".into(), "a'b; rm -rf /".into());
    }) else {
        panic!("missing machine")
    };
    let why = said(&must_refuse(&mut s, label("strict")));
    assert!(
        why.contains("a'\\''b"),
        "the quote in a label value is not escaped: {why}"
    );
    assert!(
        !why.contains("a'b; rm"),
        "a label value went into the command unquoted: {why}"
    );
    // A value with a character a terminal acts on: the labels are left out, and the command stays printable.
    let mut s = labelled_before_the_raise();
    let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), |m| {
        m.labels.insert("note".into(), "a\nb".into());
    }) else {
        panic!("missing machine")
    };
    let why = said(&must_refuse(&mut s, label("strict")));
    assert!(
        !why.contains("note=a"),
        "a label value with a control character is in the command: {why:?}"
    );
    assert!(
        why.contains("repeating the machine's labels"),
        "the command with such a label is not made safe: {why}"
    );
}

fn must_refuse(s: &mut State, change: Change) -> Refusal {
    match apply(s, change) {
        Outcome::Refused(r) => r,
        other => panic!("not refused: {other:?}"),
    }
}

#[test]
fn a_strict_machine_does_not_lose_its_recovery_label_even_stopped() {
    let mut s = running(true); // strict, recovery record present
    done(&mut s, stop());
    done(&mut s, transition("home", 11, 9, Phase::Stopped));
    assert!(placed(&s).recovery.is_some());
    // An update whose labels name another mode or none is refused, and the record stays.
    let mut none = described("");
    none.labels = Some(m::Labels {
        labels: [("app".into(), "db".into())].into(),
    });
    let none = Change::UpdateMachine(p::UpdateMachine {
        machine: "vm".into(),
        described: Some(none),
    });
    for update in [label("app"), none] {
        refused_for(&mut s, update, "recovery mode is fixed at creation");
    }
    assert!(
        placed(&s).recovery.is_some(),
        "the strict record was dropped"
    );
    assert_eq!(
        placed(&s).labels.get("recovery").map(String::as_str),
        Some("strict"),
        "the strict label was removed"
    );
}

/// The whole rescue of the machine by a Linux of its own server, after the claim.
fn end_at_home(s: &mut State, operation: &str, epoch: u64, boot: u64) -> [Change; 2] {
    let taken = Change::TakeOverMachine(p::TakeOverMachine {
        operation: operation.into(),
        epoch,
        fenced: epoch,
        boot,
        ..take()
    });
    let ended = Change::FinishRescue(p::FinishRescue {
        machine: "vm".into(),
        operation: operation.into(),
        epoch,
        boot,
        opened: epoch,
    });
    assert_eq!(placed(s).recovery.as_ref().map(|r| r.epoch), Some(epoch));
    [taken, ended]
}

#[test]
fn a_claim_of_a_server_ends_when_the_server_starts_another_linux() {
    for carried in [false, true] {
        let mut s = running(true);
        done(&mut s, Change::ReserveRescue(claim("home")));
        let [taken, ended] = end_at_home(&mut s, "home", 2, 22);
        if carried {
            done(&mut s, taken.clone());
        }
        // The server starts again, and the worker on the third Linux says so.
        done(&mut s, runs_on("home", 33, 33));
        let mut s = State::decode(&s.encode()).unwrap();
        let old = if carried { ended } else { taken };
        refused_for(&mut s, old, "another Linux since the claim");
        // The third Linux is not locked out: it claims under the next number and ends the rescue.
        let mut next = claim("home");
        next.operation = "third".into();
        next.expected_epoch = 2;
        next.previous_boot = if carried { 22 } else { 11 };
        next.boot = 33;
        done(&mut s, Change::ReserveRescue(next));
        for change in end_at_home(&mut s, "third", 3, 33) {
            done(&mut s, change);
        }
        let r = placed(&s).recovery.as_ref().unwrap();
        assert_eq!((r.epoch, r.boot, r.restore_required), (3, 33, false));
    }
}

/// Linux 22 of a server claims and takes over, and no worker on it has said
/// anything. Then `boot` claims, and ends the rescue.
fn claims_again(boot: u64) {
    let mut s = running(true);
    done(&mut s, Change::ReserveRescue(claim("home")));
    let [taken, _] = end_at_home(&mut s, "home", 2, 22);
    done(&mut s, taken);
    let mut next = claim("home");
    next.operation = "again".into();
    next.expected_epoch = 2;
    next.previous_boot = 22;
    next.boot = boot;
    done(&mut s, Change::ReserveRescue(next));
    for change in end_at_home(&mut s, "again", 3, boot) {
        done(&mut s, change);
    }
    done(&mut s, runs_on("home", boot, boot));
    done(&mut s, transition("home", boot, 1, Phase::Paused));
}

#[test]
fn a_linux_that_has_said_nothing_may_claim_again() {
    claims_again(22);
}

#[test]
fn the_linux_after_one_that_said_nothing_may_claim() {
    claims_again(33);
}

const NOT_THE_OWNER: &str = "not from the active owner";

fn wish(to: Phase) -> Change {
    let machine = "vm".into();
    match to {
        Phase::Paused => Change::PauseMachine(p::PauseMachine { machine }),
        Phase::Hibernated => Change::HibernateMachine(p::HibernateMachine { machine }),
        _ => stop(),
    }
}

fn let_go(node: &str) -> Reported {
    Reported::Dropped(p::reported::Dropped {
        node: node.into(),
        volumes: vec!["boot".into(), "data".into()],
    })
}

/// The server started again and nothing claimed the machine. The worker tells
/// a person to stop it then, and reports it stopped once it runs nowhere.
#[test]
fn a_machine_whose_linux_ended_can_be_stopped_and_only_then_by_the_next_linux() {
    for before in [Phase::Running, Phase::Paused, Phase::Hibernated] {
        let mut s = running(true);
        if before != Phase::Running {
            done(&mut s, wish(before));
        }
        if before == Phase::Hibernated {
            // Its state was taken already, so it cannot be claimed. No point of that name is there to start from.
            let named = |m: &mut p::Placed| m.from = Some("point".into());
            let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), named) else {
                panic!("missing machine")
            };
        }
        done(&mut s, runs_on("home", 33, 33));
        let stopped = transition("home", 33, 2, Phase::Stopped);
        let disks = report("home", 33, 1, let_go("home"));
        for early in [stopped.clone(), disks.clone()] {
            refused_for(&mut s, early, NOT_THE_OWNER);
        }
        done(&mut s, stop());
        for wrong in [
            transition("home", 11, 9, Phase::Stopped),
            transition("home", 33, 1, Phase::Running),
            transition("peer", 22, 2, Phase::Stopped),
            report("peer", 22, 2, let_go("peer")),
            report(
                "home",
                33,
                1,
                Reported::Frozen(p::reported::Frozen {
                    frozen: "data".into(),
                    live: "data-live-2".into(),
                }),
            ),
        ] {
            refused_for(&mut s, wrong, NOT_THE_OWNER);
        }
        done(&mut s, disks);
        done(&mut s, stopped);
        assert_eq!((placed(&s).phase(), owner(&s)), (Phase::Stopped, (2, 0)));
        if before == Phase::Hibernated {
            continue;
        }
        done(&mut s, start("peer"));
        done(&mut s, transition("peer", 22, 2, Phase::Running));
        assert_eq!(owner(&s), (2, 22));
    }
}

/// Linux 22 has the machine and has said nothing yet. A late word of the
/// program on the Linux before it does not end that run.
#[test]
fn a_late_stop_of_the_linux_before_does_not_end_the_run_of_a_silent_one() {
    let mut s = running(true);
    done(&mut s, Change::ReserveRescue(claim("home")));
    for change in end_at_home(&mut s, "home", 2, 22) {
        done(&mut s, change);
    }
    done(&mut s, stop());
    let late = transition("home", 11, 9, Phase::Stopped);
    refused_for(&mut s, late, NOT_THE_OWNER);
    done(&mut s, runs_on("home", 22, 22));
    done(&mut s, transition("home", 22, 1, Phase::Stopped));
    assert_eq!(owner(&s), (3, 0));
}

#[test]
fn a_wish_that_was_not_carried_out_goes_along_with_a_rescue() {
    for to in [Phase::Stopped, Phase::Paused, Phase::Hibernated] {
        let mut s = running(true);
        done(&mut s, wish(to));
        done(&mut s, found("home", p::Found::Dead));
        done(&mut s, Change::ReserveRescue(claim("peer")));
        done(&mut s, Change::TakeOverMachine(take()));
        done(&mut s, finish());
        let m = placed(&s);
        assert_eq!((m.phase(), m.wanted()), (Phase::Running, to));
        if to != Phase::Hibernated {
            done(&mut s, transition("peer", 22, 2, to));
            assert_eq!(placed(&s).phase(), to);
        }
    }
}

/// The same when Linux 22 has ended too and 33 has the machine: 22 says itself
/// and its stop late, and 33 has said nothing.
#[test]
fn a_late_stop_does_not_end_the_run_of_the_linux_two_after() {
    let (mut s, ended) = taken_in_silence();
    done(&mut s, ended);
    let mut next = claim("home");
    next.operation = "again".into();
    (next.expected_epoch, next.previous_boot, next.boot) = (2, 22, 33);
    done(&mut s, Change::ReserveRescue(next));
    for change in end_at_home(&mut s, "again", 3, 33) {
        done(&mut s, change);
    }
    done(&mut s, stop());
    done(&mut s, runs_on("home", 22, 22));
    let late = transition("home", 22, 1, Phase::Stopped);
    refused_for(&mut s, late, NOT_THE_OWNER);
    done(&mut s, runs_on("home", 33, 33));
    done(&mut s, transition("home", 33, 1, Phase::Stopped));
    assert_eq!(owner(&s), (4, 0));
}

/// `home` takes its own machine over with Linux 22, which says nothing.
fn taken_in_silence() -> (State, Change) {
    let mut s = running(true);
    done(&mut s, Change::ReserveRescue(claim("home")));
    let [taken, ended] = end_at_home(&mut s, "home", 2, 22);
    done(&mut s, taken);
    (s, ended)
}

#[test]
fn a_silent_linux_runs_its_machine_as_long_as_its_server_lives() {
    let had = "the server that had the machine is alive";
    let takes = "the server that takes the machine over is alive and may run it";
    // The same Linux tries again, or the one after it does. Neither has said anything.
    for (boot, why) in [(22, had), (33, takes)] {
        let (mut s, _) = taken_in_silence();
        let mut next = claim("home");
        next.operation = "again".into();
        (next.expected_epoch, next.previous_boot, next.boot) = (2, 22, boot);
        done(&mut s, Change::ReserveRescue(next));
        let [taken, _] = end_at_home(&mut s, "again", 3, boot);
        done(&mut s, taken);
        refused_for(&mut s, stop(), why);
        done(&mut s, found("home", p::Found::Dead));
        done(&mut s, stop());
        assert_eq!(owner(&s), (4, 0));
    }
    let (mut s, ended) = taken_in_silence();
    done(&mut s, ended);
    let mut theirs = claim("peer");
    (theirs.expected_epoch, theirs.previous_boot) = (2, 22);
    let theirs = Change::ReserveRescue(theirs);
    refused_for(
        &mut s,
        theirs.clone(),
        "the server that has the machine is alive",
    );
    done(&mut s, found("home", p::Found::Dead));
    done(&mut s, theirs);
}

/// Linux 22 had the machine and has ended, and Linux 33 of the same server took
/// it over. A late word of 22 does not say that 33 has ended.
#[test]
fn a_late_word_of_the_linux_before_does_not_end_the_silent_one() {
    let alive = "the server that has the machine is alive";
    for late in 0..3 {
        let (mut s, ended) = taken_in_silence();
        done(&mut s, ended);
        let mut next = claim("home");
        next.operation = "again".into();
        (next.expected_epoch, next.previous_boot, next.boot) = (2, 22, 33);
        done(&mut s, Change::ReserveRescue(next));
        for (step, change) in end_at_home(&mut s, "again", 3, 33).into_iter().enumerate() {
            if step == late {
                done(&mut s, runs_on("home", 22, 22));
            }
            done(&mut s, change);
        }
        if late == 2 {
            done(&mut s, runs_on("home", 22, 22));
        }
        let mut theirs = claim("peer");
        (theirs.expected_epoch, theirs.previous_boot, theirs.boot) = (3, 33, 22);
        let theirs = Change::ReserveRescue(theirs);
        refused_for(&mut s, theirs.clone(), alive);
        done(&mut s, runs_on("home", 33, 33));
        refused_for(&mut s, theirs.clone(), alive);
        done(&mut s, runs_on("home", 44, 44));
        done(&mut s, theirs);
    }
}

/// The clock of the server stood further back for Linux 44, so a late word of
/// 22 has the higher program number. It takes nothing back that 44 said.
#[test]
fn a_late_word_of_the_linux_before_does_not_take_back_the_word_of_the_next() {
    let newer = "the destination has started another Linux since the claim";
    let (mut s, ended) = taken_in_silence();
    done(&mut s, ended);
    let mut next = claim("home");
    next.operation = "again".into();
    (next.expected_epoch, next.previous_boot, next.boot) = (2, 22, 33);
    done(&mut s, Change::ReserveRescue(next));
    let [taken, ended] = end_at_home(&mut s, "again", 3, 33);
    done(&mut s, taken);
    done(&mut s, runs_on("home", 200, 44));
    refused_for(&mut s, ended.clone(), newer);
    done(&mut s, runs_on("home", 300, 22));
    refused_for(&mut s, ended, newer);
    done(&mut s, stop());
}

/// A program on a Linux that is there is heard, also when it is a new one.
#[test]
fn a_linux_that_another_server_or_its_own_claim_followed_is_still_heard() {
    // `home` was taken for dead, and comes back with the same Linux and a new worker.
    let mut s = rescued();
    done(&mut s, runs_on("home", 12, 11));
    refused_for(
        &mut s,
        transition("home", 12, 1, Phase::Paused),
        NOT_THE_OWNER,
    );
    let mut back = claim("home");
    (back.from, back.expected_epoch) = ("peer".into(), 2);
    (back.previous_boot, back.boot) = (22, 11);
    done(&mut s, found("peer", p::Found::Dead));
    done(&mut s, found("home", p::Found::Alive));
    done(&mut s, Change::ReserveRescue(back));
    for change in end_at_home(&mut s, "home", 3, 11) {
        done(&mut s, change);
    }
    done(&mut s, transition("home", 12, 2, Phase::Paused));
    // The same Linux claims once more, and then its worker speaks.
    let (mut s, _) = taken_in_silence();
    let mut next = claim("home");
    next.operation = "again".into();
    (next.expected_epoch, next.previous_boot) = (2, 22);
    done(&mut s, Change::ReserveRescue(next));
    for change in end_at_home(&mut s, "again", 3, 22) {
        done(&mut s, change);
    }
    done(&mut s, runs_on("home", 22, 22));
    done(&mut s, transition("home", 22, 1, Phase::Paused));
}

/// A worker asks for places at once and not in the order of its reports, so
/// the ask has no reporter and no program (`propose_grant` in the worker).
#[test]
fn a_disk_gets_places_from_the_ask_that_a_worker_makes() {
    let ask = |by: &str, at| {
        report(
            "",
            0,
            0,
            Reported::Granted(p::reported::Granted {
                by: by.into(),
                granted: Some(segment(at)),
                to: Some(p::StoredLayerName {
                    name: Some(p::stored_layer_name::Name::Disk("data-live".into())),
                }),
                ..Default::default()
            }),
        )
    };
    let mut s = running(true);
    done(&mut s, ask("home", 8));
    refused_for(&mut s, ask("peer", 9), NOT_THE_OWNER);
    refused_for(&mut s, ask("third", 9), NOT_THE_OWNER);
    done(&mut s, runs_on("home", 33, 33));
    refused_for(&mut s, ask("home", 9), NOT_THE_OWNER);

    // What the machine wrote last is brought into the pool after its stop, until the server lets the disk go.
    let mut s = running(true);
    done(&mut s, stop());
    done(&mut s, transition("home", 11, 4, Phase::Stopped));
    done(&mut s, ask("home", 8));
    refused_for(&mut s, ask("peer", 9), "does not have the disk");
    done(&mut s, report("home", 11, 5, let_go("home")));
    refused_for(&mut s, ask("home", 9), "does not have the disk");
    done(&mut s, start("home"));
    done(&mut s, ask("home", 9));
    // An ordinary machine beside it is asked for as virtax has it.
    done(&mut s, stop());
    done(&mut s, transition("home", 11, 6, Phase::Stopped));
    done(&mut s, report("home", 11, 7, let_go("home")));
    let Some(Ok(())) = s.update::<Machines, _>(&"vm".into(), |m| m.recovery = None) else {
        panic!("missing machine")
    };
    let strict = p::Placed {
        id: "strict".into(),
        recovery: Some(p::Recovery::default()),
        ..Default::default()
    };
    let Ok(None) = s.put::<Machines>(strict) else {
        panic!("no such machine before")
    };
    done(&mut s, ask("home", 10));

    let mut s = lost();
    done(&mut s, Change::ReserveRescue(claim("peer")));
    done(&mut s, Change::TakeOverMachine(take()));
    refused_for(&mut s, ask("peer", 9), NOT_THE_OWNER);
    done(&mut s, finish());
    refused_for(&mut s, ask("home", 9), NOT_THE_OWNER);
    done(&mut s, ask("peer", 9));
}

#[test]
fn a_hibernation_is_called_off_by_the_owner_and_by_no_other() {
    let mut s = running(true);
    done(&mut s, wish(Phase::Hibernated));
    done(&mut s, point("home", 11, 4, "vm.sleep"));
    let stays = |doing: p::Doing| {
        Reported::Stayed(p::reported::Stayed {
            machine: "vm".into(),
            why: "its gate is closed".into(),
            doing: doing as i32,
            point: "vm.sleep".into(),
            ..Default::default()
        })
    };
    let hibernation = || stays(p::Doing::Hibernation);
    refused_for(&mut s, report("peer", 22, 2, hibernation()), NOT_THE_OWNER);
    refused_for(
        &mut s,
        report("home", 11, 5, stays(p::Doing::Move)),
        NOT_THE_OWNER,
    );
    done(&mut s, report("home", 11, 5, hibernation()));
    let m = placed(&s);
    assert_eq!((m.wanted(), &m.from), (Phase::Running, &None));
    // So a neighbour can take it when its server ends.
    done(&mut s, found("home", p::Found::Dead));
    done(&mut s, Change::ReserveRescue(claim("peer")));
}

/// Its worker has taken the state of the machine for a hibernation.
fn point(by: &str, boot: u64, sequence: u64, name: &str) -> Change {
    let taken = p::TakenHere {
        point: name.into(),
        // An older worker names the machine in the point alone.
        machine: name.strip_prefix("vm.").map_or("vm", |_| "").into(),
        of: Some(p::Taken::default()),
    };
    report(by, boot, sequence, Reported::Taken(taken))
}

#[test]
fn a_hibernation_point_is_that_of_the_owner_and_of_no_other() {
    for claimed_only in [true, false] {
        let mut s = running(true);
        done(&mut s, wish(Phase::Hibernated));
        done(&mut s, found("home", p::Found::Dead));
        done(&mut s, Change::ReserveRescue(claim("peer")));
        if !claimed_only {
            done(&mut s, Change::TakeOverMachine(take()));
            done(&mut s, finish());
        }
        for late in ["vm.late", "late"] {
            refused_for(&mut s, point("home", 11, 9, late), NOT_THE_OWNER);
        }
        // One that a person asked for is kept, and the machine does not start from it.
        let named = m::Point {
            id: "named".into(),
            ..Default::default()
        };
        let Ok(None) = s.put::<Points>(named) else {
            panic!("no such point before")
        };
        done(&mut s, point("home", 11, 9, "named"));
        assert_eq!(placed(&s).from, None);
        if !claimed_only {
            done(&mut s, point("peer", 22, 2, "vm.own"));
            done(&mut s, point("home", 11, 10, "vm.later"));
            assert_eq!(placed(&s).from.as_deref(), Some("vm.own"));
            refused_for(&mut s, point("home", 11, 11, "vm.own"), NOT_THE_OWNER);
        }
    }
    // Without the wish a point is nothing that the machine starts from.
    let mut s = rescued();
    done(&mut s, point("home", 11, 9, "vm.late"));
    assert_eq!(placed(&s).from, None);
}

/// The worker of the Linux that claimed can be there before the rescue ends.
#[test]
fn the_linux_that_claimed_may_speak_before_its_rescue_ends() {
    for at in 0..2 {
        let mut s = running(true);
        done(&mut s, Change::ReserveRescue(claim("home")));
        for (step, change) in end_at_home(&mut s, "home", 2, 22).into_iter().enumerate() {
            if step == at {
                done(&mut s, runs_on("home", 22, 22));
            }
            done(&mut s, change);
        }
        assert_eq!(owner(&s), (2, 22));
        done(&mut s, transition("home", 22, 1, Phase::Paused));
    }
}

#[test]
fn a_report_of_a_strict_machine_names_its_server_and_no_other() {
    let runs = |by: &str, boot, on: &str| {
        let what = Reported::Transition(p::Transition {
            machine: "vm".into(),
            on: on.into(),
            to: Phase::Running as i32,
        });
        report(by, boot, 9, what)
    };
    // Between two runs the record names the server and no Linux.
    let mut s = running(true);
    done(&mut s, stop());
    done(&mut s, transition("home", 11, 4, Phase::Stopped));
    done(&mut s, start("home"));
    assert_eq!(
        (placed(&s).on.as_deref(), owner(&s)),
        (Some("home"), (2, 0))
    );
    refused_for(&mut s, runs("peer", 22, "peer"), NOT_THE_OWNER);
    refused_for(&mut s, runs("home", 11, "peer"), NOT_THE_OWNER);
    done(&mut s, runs("home", 11, "home"));

    let moved = Reported::Moved(p::reported::Moved {
        machine: "vm".into(),
        to: "peer".into(),
        from: "home".into(),
    });
    refused_for(&mut s, report("home", 11, 10, moved), NOT_THE_OWNER);

    // The owner reports, and names another server as the one that has the disk.
    let layer = || p::StoredLayerName {
        name: Some(p::stored_layer_name::Name::Disk("data-live".into())),
    };
    let granted = Reported::Granted(p::reported::Granted {
        by: "peer".into(),
        granted: Some(segment(9)),
        to: Some(layer()),
        ..Default::default()
    });
    for what in [granted, let_go("peer")] {
        refused_for(
            &mut s,
            report("home", 11, 10, what),
            "strict disk sender differs from reporter",
        );
    }
}
