//! The taps of the machines that this worker found running. Each is asked
//! for again, pass after pass, until it has this worker's program or its
//! machine is over. None waits for another machine's: a machine that did not
//! come back after its host's Linux ended stays without a tap for as long as
//! somebody has not decided about it.

use std::collections::BTreeMap;

use virtax_network::{Error, FoundTap, Place, Routes, TapName};

use super::raised::WAITS_FOR_VIEW;
use crate::names::{MachineId, NodeName};
use crate::state::{Net, State};

pub(super) type Found = Vec<(MachineId, Vec<Net>)>;

/// Why a tap does not have this worker's program, by its name.
pub(super) type Why = BTreeMap<String, String>;

/// The taps of this host that the routes put in last lead to, by their names.
pub(super) type Routed = BTreeMap<String, FoundTap>;

/// The taps that `routes` lead to, once an apply that ended like this has put
/// in every route but those to taps that are not there. `followed` says whether
/// the view that they are of followed the cluster: older ones can lead to a tap
/// whose machine is on another worker by now, and no tap goes by them.
pub(super) fn routed(
    applied: &Result<(), Error>,
    routes: &Routes,
    followed: bool,
) -> Option<Routed> {
    if !followed || !matches!(applied, Ok(()) | Err(Error::NoTap(_))) {
        return None;
    }
    let here = routes.nets.iter().filter_map(|net| match &net.place {
        Place::Here { tap } => Some((
            tap.to_string(),
            FoundTap {
                tap: tap.clone(),
                scope: net.scope,
                address: net.address,
            },
        )),
        Place::On { .. } => None,
    });
    Some(here.collect())
}

/// What the cluster says of a net that a monitor here holds.
#[derive(Debug, PartialEq, Eq)]
pub(super) enum Says {
    Here,
    /// Not now, and that can change.
    NotNow(&'static str),
    /// Not any more.
    Gone,
}

/// What `state` says of `net` of machine `id` to this worker, `node`.
/// `followed` says whether the view followed the cluster before `state` was
/// read: until then it can be from before the machine got the net, or from
/// before the cluster gave the machine to another worker, which has its
/// address since. One that is to be stopped still runs, for as long as it was
/// given, and its tap is taken away with it.
pub(super) fn says(
    state: &State,
    followed: bool,
    node: &NodeName,
    id: &MachineId,
    net: &Net,
) -> Says {
    if !followed {
        return Says::NotNow(WAITS_FOR_VIEW);
    }
    let Some(machine) = state.machines.get(id) else {
        return Says::NotNow("the state does not say its net yet");
    };
    if !machine.shape.nets.iter().any(|wanted| wanted.is(net)) {
        return Says::Gone;
    }
    match &machine.on {
        Some(on) if on == node => Says::Here,
        Some(_) => Says::NotNow("the state has its machine on another worker"),
        None => Says::NotNow("the state has its machine on no worker"),
    }
}

/// Has `take` put this worker's program on the taps of `found`, and answers
/// with what is left to do and why. `runs` says whether a machine still runs
/// here: one that is over drops out, and so does a net that is gone. A tap is
/// taken only once `routed` has the way to it: a machine whose tap opens
/// before that would send, and hear no answer.
pub(super) fn taps(
    found: Found,
    routed: &Routed,
    runs: impl Fn(&MachineId) -> bool,
    says: impl Fn(&MachineId, &Net) -> Says,
    name: impl Fn(&MachineId, &Net) -> String,
    take: impl FnOnce(&[FoundTap]) -> Vec<(TapName, String)>,
) -> (Found, Why) {
    let (mut ready, mut why) = (Vec::new(), Why::new());
    let mut left: Found = Vec::new();
    for (id, its) in found.into_iter().filter(|(id, _)| runs(id)) {
        let mut open = Vec::new();
        for net in its {
            let tap = name(&id, &net);
            let way = routed
                .get(&tap)
                .filter(|way| net.address.parse() == Ok(way.address));
            match (says(&id, &net), way) {
                (Says::Here, Some(way)) => ready.push(way.clone()),
                (Says::Here, None) => {
                    why.insert(tap, "the way to it is not put in yet".into());
                }
                (Says::NotNow(not), _) => {
                    why.insert(tap, not.into());
                }
                (Says::Gone, _) => {
                    let gone = "the state gives its machine no such net any more";
                    why.insert(tap, gone.into());
                    continue;
                }
            }
            open.push(net);
        }
        left.push((id, open));
    }
    why.extend(
        take(&ready)
            .into_iter()
            .map(|(tap, why)| (tap.to_string(), why)),
    );
    for (id, open) in &mut left {
        open.retain(|net| why.contains_key(&name(id, net)));
    }
    left.retain(|(_, open)| !open.is_empty());
    (left, why)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::{Boot, InterruptController, Machine, Phase, Shape};
    use virtax_network::{Egress, NetRoute, NetworkId, Position, Scope};

    const HERE: &str = "worker-0";

    fn net(name: &str, last: u8) -> Net {
        Net {
            name: name.into(),
            address: format!("10.64.0.{last}"),
            scope: None,
            routes: Vec::new(),
        }
    }

    fn tap(id: &str, net: &str) -> String {
        format!("{id}-{net}")
    }

    /// The state has these machines, each with its nets on its worker.
    fn state(machines: &[(&str, &str, Vec<Net>)]) -> State {
        let mut state = State::new(0, Vec::new());
        for (id, on, nets) in machines {
            let machine = Machine {
                shape: Shape {
                    cpus: 1,
                    memory: 0,
                    boot: "root".into(),
                    nets: nets.clone(),
                },
                most: None,
                boot: Boot::Kernel {
                    kernel: "/kernel".into(),
                    command_line: String::new(),
                    assets: None,
                },
                disks: Vec::new(),
                on: Some((*on).into()),
                phase: Phase::Running,
                wanted: Phase::Running,
                from: None,
                regions: Vec::new(),
                begin: None,
                moving: None,
                gently: None,
                held_still_at_most: None,
                ended: None,
                arriving: None,
                interrupt_controller: InterruptController::default(),
            };
            state.machines.insert((*id).into(), machine);
        }
        state
    }

    /// The routes of that state, as this worker puts them in.
    fn routes(state: &State) -> Routes {
        let nets = state.machines.iter().flat_map(|(id, machine)| {
            machine.shape.nets.iter().map(|net| NetRoute {
                scope: crate::net::scope_of_net(net).expect("a scope"),
                address: net.address.parse().expect("an address"),
                network: NetworkId::new("net_a"),
                place: match machine.on == Some(HERE.into()) {
                    true => Place::Here {
                        tap: tap(&id.0, &net.name.0).parse().expect("a name"),
                    },
                    false => Place::On {
                        worker: [10, 50, 0, 2].into(),
                    },
                },
                egress: Egress::Everything,
                at: Position(1),
                owner: id.0.clone(),
                name: net.name.0.clone(),
            })
        });
        Routes {
            nets: nets.collect(),
            ..Routes::default()
        }
    }

    /// One pass over `found`: `routed` is in, these machines run, the state
    /// is this one, and the network refuses these taps.
    fn pass(
        found: Found,
        routed_to: &State,
        running: &[&str],
        (state, follows): (&State, bool),
        refused: &[&str],
    ) -> (Vec<String>, Found, Why) {
        let mut asked = Vec::new();
        let (left, why) = taps(
            found,
            &routed(&Ok(()), &routes(routed_to), true).expect("they are in"),
            |id| running.contains(&id.0.as_str()),
            |id, net| says(state, follows, &HERE.into(), id, net),
            |id, net| tap(&id.0, &net.name.0),
            |ready| {
                asked.extend(ready.iter().map(|tap| tap.tap.to_string()));
                let no = |tap: &&FoundTap| refused.contains(&tap.tap.as_str());
                let refused = ready.iter().filter(no);
                refused
                    .map(|tap| (tap.tap.clone(), "no MTU".into()))
                    .collect()
            },
        );
        (asked, left, why)
    }

    fn found(id: &str, nets: Vec<Net>) -> Found {
        vec![(id.into(), nets)]
    }

    #[test]
    fn a_tap_is_asked_for_until_it_is_taken_and_holds_up_no_other() {
        let nets = || vec![net("x", 2), net("y", 3)];
        let state = state(&[("a", HERE, nets()), ("c", HERE, vec![net("x", 4)])]);
        let both = [found("a", nets()), found("c", vec![net("x", 4)])].concat();
        let (asked, left, why) = pass(both, &state, &["a", "c"], (&state, true), &["a-y"]);
        assert_eq!(asked, ["a-x", "a-y", "c-x"]);
        assert_eq!(left, found("a", vec![net("y", 3)]));
        assert_eq!(why, Why::from([("a-y".into(), "no MTU".into())]));
        let (asked, left, why) = pass(left, &state, &["a", "c"], (&state, true), &[]);
        assert_eq!((asked, left, why), (vec!["a-y".into()], vec![], Why::new()));
    }

    /// Only a view that follows the cluster says that a net is gone.
    #[test]
    fn a_net_that_the_state_lacks_is_given_up_once_the_view_follows() {
        let its = || found("a", vec![net("x", 2)]);
        let full = state(&[("a", HERE, vec![net("x", 2)])]);
        let other = state(&[("a", HERE, vec![net("x", 9)])]);
        for (lacks, follows, stays) in [
            (state(&[]), false, true),
            (state(&[]), true, true),
            (other.clone(), false, true),
            (other, true, false),
        ] {
            let (asked, left, why) = pass(its(), &full, &["a"], (&lacks, follows), &[]);
            assert_eq!((asked, left == its()), (vec![], stays), "{follows}");
            assert_eq!((why.len(), why["a-x"] == WAITS_FOR_VIEW), (1, !follows));
        }
    }

    /// What an older view says is not true for that, also where it has the
    /// machine here and the way to it is in.
    #[test]
    fn a_view_that_does_not_follow_opens_no_tap() {
        let its = || found("a", vec![net("x", 2)]);
        let here = state(&[("a", HERE, vec![net("x", 2)])]);
        let (asked, left, why) = pass(its(), &here, &["a"], (&here, false), &[]);
        assert_eq!((asked, left), (vec![], its()));
        assert_eq!(why["a-x"], WAITS_FOR_VIEW);
        let (asked, left, why) = pass(its(), &here, &["a"], (&here, true), &[]);
        assert_eq!((asked, left, why), (vec!["a-x".into()], vec![], Why::new()));
    }

    #[test]
    fn a_tap_waits_for_its_own_route() {
        let its = || found("a", vec![net("x", 2)]);
        let now = state(&[("a", HERE, vec![net("x", 2)])]);
        let elsewhere = state(&[("a", "worker-1", vec![net("x", 2)])]);
        let before = state(&[("a", HERE, vec![net("x", 9)])]);
        for routed in [state(&[]), elsewhere.clone(), before] {
            let (asked, left, why) = pass(its(), &routed, &["a"], (&now, true), &[]);
            assert_eq!((asked, left), (vec![], its()));
            assert_eq!(why["a-x"], "the way to it is not put in yet");
        }
        // The route is still in, and the machine belongs to another by now.
        let (asked, left, why) = pass(its(), &now, &["a"], (&elsewhere, true), &[]);
        assert_eq!((asked, left), (vec![], its()));
        assert_eq!(why["a-x"], "the state has its machine on another worker");
        // It is over, and its monitor here still ends.
        let mut over = now.clone();
        over.machines.get_mut(&MachineId::from("a")).unwrap().on = None;
        let (asked, left, why) = pass(its(), &now, &["a"], (&over, true), &[]);
        assert_eq!((asked, left), (vec![], its()));
        assert_eq!(why["a-x"], "the state has its machine on no worker");
        let (asked, left, _) = pass(its(), &now, &["a"], (&now, true), &[]);
        assert_eq!((asked, left), (vec!["a-x".into()], vec![]));
    }

    /// Its guest may need the network until it is down.
    #[test]
    fn a_machine_that_is_to_stop_gets_its_tap() {
        let its = found("a", vec![net("x", 2)]);
        let mut state = state(&[("a", HERE, vec![net("x", 2)])]);
        state
            .machines
            .get_mut(&MachineId::from("a"))
            .unwrap()
            .wanted = Phase::Stopped;
        let (asked, left, _) = pass(its, &state, &["a"], (&state, true), &[]);
        assert_eq!((asked, left), (vec!["a-x".into()], vec![]));
    }

    #[test]
    fn a_machine_that_is_over_drops_out() {
        let its = found("a", vec![net("x", 2)]);
        let state = state(&[("a", HERE, vec![net("x", 2)])]);
        let (asked, left, why) = pass(its, &state, &[], (&state, true), &[]);
        assert_eq!((asked, left, why), (vec![], vec![], Why::new()));
    }

    #[test]
    fn the_routes_are_in_also_when_a_tap_is_not_there() {
        let gone = || "tap0".parse::<TapName>().expect("a name");
        let all = routes(&state(&[
            ("a", HERE, vec![net("x", 2)]),
            ("b", "worker-1", vec![net("x", 3)]),
        ]));
        for applied in [Ok(()), Err(Error::NoTap(gone()))] {
            assert!(routed(&applied, &all, false).is_none(), "an older view");
            let routed = routed(&applied, &all, true).expect("they are in");
            let one = &routed["a-x"];
            assert_eq!((routed.len(), one.scope), (1, Scope::Cluster));
            assert_eq!(one.address, std::net::Ipv4Addr::new(10, 64, 0, 2));
        }
        assert!(routed(&Err(Error::NoEdge), &all, true).is_none());
    }
}
