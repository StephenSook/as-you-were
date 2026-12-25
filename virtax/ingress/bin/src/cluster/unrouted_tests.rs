use virtax_machine::proto::Phase as P;

use super::*;
use crate::public::routes;

fn member(
    kind: learner::Kind,
    health: proto::Health,
    membership: proto::Membership,
) -> proto::Member {
    proto::Member {
        node: Some(proto::Learner { kind: Some(kind) }),
        health: health.into(),
        membership: membership.into(),
        ..Default::default()
    }
}

/// One node with one machine that has a public port, in the state given.
fn one_node(
    phase: P,
    wanted: P,
    on: bool,
    health: proto::Health,
    membership: proto::Membership,
    there: bool,
) -> virtax_cluster::state::State {
    use virtax_cluster::state::{Machines, Members, Ports, Ranges, State};
    use virtax_machine::proto::{Device, NetDevice, Shape};
    let mut state = State::from(proto::State::default());
    let ingress = learner::Kind::Ingress(proto::Ingress {
        name: "ingress-0".into(),
        at: "10.255.255.250".into(),
    });
    let worker = learner::Kind::Worker(proto::Worker {
        name: "worker-0".into(),
        at: "10.255.255.249".into(),
    });
    let Ok(_) = state.put::<Members>(member(ingress, health, proto::Membership::Serving));
    if there {
        let Ok(_) = state.put::<Members>(member(worker, health, membership));
    }
    let Ok(_) = state.put::<Machines>(proto::Placed {
        id: "m1".into(),
        shape: Some(Shape {
            devices: vec![Device {
                kind: Some(device::Kind::Net(NetDevice {
                    name: "eth0".into(),
                    address: Some("10.64.0.2".into()),
                    ..Default::default()
                })),
            }],
            ..Default::default()
        }),
        on: on.then(|| "worker-0".into()),
        phase: phase.into(),
        wanted: wanted.into(),
        ..Default::default()
    });
    let Ok(_) = state.put::<Ranges>(proto::Range {
        name: "ports".into(),
        r#use: proto::RangeUse::Ports.into(),
        blocks: vec!["203.0.113.10/32".into()],
        held: vec![proto::range::Held {
            address: "203.0.113.10".into(),
            by: "ingress-0".into(),
        }],
        only: Vec::new(),
    });
    let _ = state.put::<Ports>(proto::PublicPort {
        id: "p1".into(),
        address: "203.0.113.10".into(),
        port: 30000,
        protocol: proto::Protocol::Tcp.into(),
        to: Some(proto::Target {
            machine: "m1".into(),
            net: "eth0".into(),
            port: 8080,
        }),
        ..Default::default()
    });
    state
}

/// The ports carried and the machines with a route, as the ingress node makes them of a state.
fn carried(state: &virtax_cluster::state::State) -> (usize, usize) {
    let made = routes(
        &view(state, None),
        &NodeName::from("ingress-0".to_owned()),
        None,
    );
    (made.public.len(), made.nets.len())
}

#[test]
fn a_port_is_without_a_route_only_when_its_machine_is_on_no_worker() {
    let phases = [P::Stopped, P::Running, P::Paused, P::Hibernated];
    let mut seen = 0;
    for phase in phases {
        for wanted in phases {
            for health in [proto::Health::Alive, proto::Health::Dead] {
                for membership in [
                    proto::Membership::Serving,
                    proto::Membership::Draining,
                    proto::Membership::Drained,
                ] {
                    assert_eq!(
                        carried(&one_node(phase, wanted, true, health, membership, true)),
                        (1, 1),
                        "on its worker: {phase:?} {wanted:?} {health:?} {membership:?}"
                    );
                    assert_eq!(
                        carried(&one_node(phase, wanted, false, health, membership, true)),
                        (1, 0),
                        "on none"
                    );
                    assert_eq!(
                        carried(&one_node(phase, wanted, true, health, membership, false)),
                        (1, 0),
                        "its worker has left"
                    );
                    seen += 1;
                }
            }
        }
    }
    assert_eq!(seen, 96);
    assert_eq!(
        carried(&virtax_cluster::state::State::default()),
        (0, 0),
        "a view of nothing takes the port away with the route"
    );
}
