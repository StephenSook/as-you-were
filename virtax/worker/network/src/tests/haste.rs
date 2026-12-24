use std::collections::BTreeSet;
use std::net::Ipv4Addr;

use aya::programs::Program;
use aya::programs::tc::TcAttachType;

use super::{across_the_restart, attached, evpn, isolated, kernel_name, programs, tap};
use crate::{Network, Scope, system};

/// The programs of the worker's object that the kernel has checked.
fn checked(network: &Network) -> BTreeSet<&str> {
    network
        .ebpf
        .programs()
        .filter(|(_, program)| match program {
            Program::SchedClassifier(program) => program.fd().is_ok(),
            _ => false,
        })
        .map(|(name, _)| name)
        .collect()
}

#[test]
#[ignore = "needs CAP_NET_ADMIN and CAP_BPF: ./check runs it with sudo"]
fn a_network_has_every_program_checked_as_it_opens() {
    isolated("haste-not", |settings| {
        let network = Network::open(settings).expect("the network opens");
        assert_eq!(
            checked(&network),
            BTreeSet::from([
                "at_the_connected_machine",
                "at_the_machine",
                "from_other_hosts",
                "from_the_fabric",
                "from_the_names",
                "from_this_host",
            ])
        );
    });
}

#[test]
#[ignore = "needs CAP_NET_ADMIN and CAP_BPF: ./check runs it with sudo"]
fn a_network_opened_in_haste_has_a_program_checked_as_it_is_attached() {
    isolated("haste", |settings| {
        let mut network = Network::open_in_haste(settings).expect("the network opens");
        let mut expected = BTreeSet::from(["from_other_hosts", "from_this_host"]);
        assert_eq!(checked(&network), expected, "what every host attaches");

        let machine = Ipv4Addr::new(10, 1, 2, 3);
        let index = network
            .tap(&tap("vx-haste"), Scope::Cluster, machine)
            .expect("the tap");
        expected.insert("at_the_machine");
        assert_eq!(checked(&network), expected, "and now that of a machine");
        assert_eq!(
            attached(index, TcAttachType::Ingress),
            [kernel_name("at_the_machine")]
        );

        // What was left out until now is there for whoever asks for it.
        let index = network
            .tap(&tap("vx-haste-con"), evpn(), machine)
            .expect("the tap of a connected network");
        assert!(checked(&network).contains("at_the_connected_machine"));
        assert_eq!(
            attached(index, TcAttachType::Ingress),
            [kernel_name("at_the_connected_machine")]
        );
        assert!(!checked(&network).contains("from_the_fabric"));
    });
}

#[test]
#[ignore = "needs CAP_NET_ADMIN and CAP_BPF: ./check runs it with sudo"]
fn a_network_opened_in_haste_and_then_again_as_a_whole_drops_none_of_a_machines_packets() {
    isolated("haste-whole", |settings| {
        let name = "vx-haste-on";
        let hook = || {
            let index = system::index(name).expect("the tap");
            programs(&[(index, TcAttachType::Ingress)])
        };
        let mut in_haste = Vec::new();
        let across = across_the_restart(
            &settings,
            name,
            |settings| {
                let mut network =
                    Network::open_in_haste(settings.clone()).expect("the network opens in haste");
                network
                    .tap(&tap(name), Scope::Cluster, Ipv4Addr::new(10, 1, 2, 3))
                    .expect("the tap");
                in_haste = hook();
            },
            |_| {},
        );
        assert!(
            in_haste != across.before && in_haste != across.after,
            "each of the three networks put its own program on the tap"
        );
        assert!(
            across.during > 0,
            "the machine sent nothing while the network was opened again"
        );
        assert_eq!(
            across.answered, across.sent,
            "every question across both changes is answered: {}",
            across.unanswered
        );
    });
}
