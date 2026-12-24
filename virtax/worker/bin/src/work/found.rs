//! The taps of the machines that this worker found running. Each is asked
//! for again, pass after pass, until it has this worker's program or its
//! machine is over. None waits for another machine's: a machine that did not
//! come back after its host's Linux ended stays without a tap for as long as
//! somebody has not decided about it.

use std::collections::BTreeMap;

use virtax_network::{Error, FoundTap, TapName};

use crate::names::MachineId;
use crate::state::Net;

pub(super) type Found = Vec<(MachineId, Vec<Net>)>;

/// Why a tap does not have this worker's program, by its name.
pub(super) type Why = BTreeMap<String, String>;

/// Whether an apply that ended like this put every route in but those to
/// taps that are not there.
pub(super) fn routed(applied: &Result<(), Error>) -> bool {
    matches!(applied, Ok(()) | Err(Error::NoTap(_)))
}

/// Has `take` put this worker's program on the taps of `found`, and answers
/// with what is left to do and why. `runs` says whether a machine still runs
/// here, and `nets` what the state gives it now: a machine that is over and a
/// net that was taken away drop out.
pub(super) fn taps<'state>(
    found: Found,
    runs: impl Fn(&MachineId) -> bool,
    nets: impl Fn(&MachineId) -> Option<&'state [Net]>,
    name: impl Fn(&MachineId, &Net) -> String,
    take: impl FnOnce(&[FoundTap]) -> Vec<(TapName, String)>,
) -> (Found, Why) {
    let (mut ready, mut why) = (Vec::new(), Why::new());
    let mut left: Found = Vec::new();
    for (id, its) in found.into_iter().filter(|(id, _)| runs(id)) {
        let wanted = nets(&id);
        let mut open = Vec::new();
        for net in its {
            let tap = name(&id, &net);
            let given = wanted.map(|nets| nets.iter().find(|wanted| wanted.is(&net)));
            let scope = match given {
                Some(Some(net)) => crate::net::scope_of_net(net),
                Some(None) => {
                    why.insert(
                        tap,
                        "the state gives its machine no such net any more".into(),
                    );
                    continue;
                }
                None => None,
            };
            match (tap.parse(), net.address.parse(), scope) {
                (Ok(tap), Ok(address), Some(scope)) => ready.push(FoundTap {
                    tap,
                    scope,
                    address,
                }),
                (Ok(_), Ok(_), None) => {
                    why.insert(tap, "the state does not say its net yet".into());
                }
                _ => {
                    why.insert(tap, "its name or its net's address cannot be read".into());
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
    use std::collections::BTreeSet;
    use virtax_network::Scope;

    fn net(name: &str, last: u8) -> Net {
        Net {
            name: name.into(),
            address: format!("10.64.0.{last}"),
            scope: None,
            routes: Vec::new(),
        }
    }

    /// One pass over `found`: these machines run, the state says these nets,
    /// and the network refuses these taps.
    fn pass(
        found: Found,
        running: &[&str],
        state: &[(&str, Vec<Net>)],
        refused: &[&str],
    ) -> (Vec<String>, Found, Why) {
        let mut asked = Vec::new();
        let (left, why) = taps(
            found,
            |id| running.contains(&id.0.as_str()),
            |id| {
                let one = state.iter().find(|(name, _)| *name == id.0);
                one.map(|(_, nets)| nets.as_slice())
            },
            |id, net| format!("{}-{}", id.0, net.name.0),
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

    #[test]
    fn a_tap_is_asked_for_until_it_is_taken_and_holds_up_no_other() {
        let state = [
            ("a", vec![net("x", 2), net("y", 3)]),
            ("c", vec![net("x", 4)]),
        ];
        let found: Found = state
            .iter()
            .map(|(id, nets)| (MachineId::from(*id), nets.clone()))
            .collect();
        let (asked, left, why) = pass(found, &["a", "c"], &state, &["a-y"]);
        assert_eq!(asked, ["a-x", "a-y", "c-x"]);
        assert_eq!(left, [(MachineId::from("a"), vec![net("y", 3)])]);
        assert_eq!(why, Why::from([("a-y".into(), "no MTU".into())]));
        let (asked, left, why) = pass(left, &["a", "c"], &state, &[]);
        assert_eq!((asked, left, why), (vec!["a-y".into()], vec![], Why::new()));
    }

    #[test]
    fn a_tap_waits_for_the_state_to_say_its_net() {
        let found = || vec![(MachineId::from("a"), vec![net("x", 2)])];
        let unread = Net {
            scope: Some(0),
            ..net("x", 2)
        };
        for state in [vec![], vec![("a", vec![unread])]] {
            let (asked, left, why) = pass(found(), &["a"], &state, &[]);
            assert!(asked.is_empty());
            assert_eq!(left, found());
            assert_eq!(why["a-x"], "the state does not say its net yet");
        }
        let routed = Net {
            scope: Some(4001),
            ..net("x", 2)
        };
        let (asked, left, _) = pass(found(), &["a"], &[("a", vec![routed])], &[]);
        assert_eq!((asked, left), (vec!["a-x".into()], vec![]));
    }

    #[test]
    fn a_machine_that_is_over_and_a_net_that_was_taken_away_drop_out() {
        let found = || {
            vec![
                (MachineId::from("a"), vec![net("x", 2)]),
                (MachineId::from("b"), vec![net("x", 3)]),
            ]
        };
        // The state still has b here, but nothing of it runs.
        let state = [("a", vec![net("x", 9)]), ("b", vec![net("x", 3)])];
        let (asked, left, why) = pass(found(), &["a"], &state, &[]);
        assert_eq!((asked, left), (vec![], vec![]));
        assert_eq!(
            why.keys().collect::<BTreeSet<_>>(),
            BTreeSet::from([&"a-x".to_owned()])
        );
    }

    #[test]
    fn the_routes_are_in_also_when_a_tap_is_not_there() {
        let tap = || "tap0".parse::<TapName>().expect("a name");
        assert!(routed(&Ok(())) && routed(&Err(Error::NoTap(tap()))));
        assert!(!routed(&Err(Error::NoEdge)));
        assert_eq!(
            Scope::Cluster,
            crate::net::scope_of_net(&net("x", 2)).expect("the cluster's own")
        );
    }
}
