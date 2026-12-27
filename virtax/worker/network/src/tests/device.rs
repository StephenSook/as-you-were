use netlink_packet_core::{NetlinkMessage, NetlinkPayload};
use netlink_packet_route::RouteNetlinkMessage;
use netlink_packet_route::link::LinkAttribute;
use netlink_sys::Socket;
use netlink_sys::protocols::NETLINK_ROUTE;
use virtax_network_maps as maps;

use super::{dummies, isolated};
use crate::{DEVICE, Network};

// RTNLGRP_LINK in linux/rtnetlink.h.
const LINKS: u32 = 1;

/// What the kernel tells everyone who listens for devices, as udev does:
/// the hardware address the device `name` had at each word about it.
fn told(socket: &mut Socket, name: &str) -> Vec<Vec<u8>> {
    socket.set_non_blocking(true).expect("no waiting");
    let mut addresses = Vec::new();
    while let Ok((message, _)) = socket.recv_from_full() {
        let message = NetlinkMessage::<RouteNetlinkMessage>::deserialize(&message)
            .expect("a word about a device");
        let NetlinkPayload::InnerMessage(RouteNetlinkMessage::NewLink(link)) = message.payload
        else {
            continue;
        };
        if link
            .attributes
            .contains(&LinkAttribute::IfName(name.to_owned()))
        {
            addresses.extend(
                link.attributes
                    .into_iter()
                    .find_map(|attribute| match attribute {
                        LinkAttribute::Address(address) => Some(address),
                        _ => None,
                    }),
            );
        }
    }
    addresses
}

#[test]
#[ignore = "needs CAP_NET_ADMIN and CAP_BPF: ./check runs it with sudo"]
fn the_workers_device_is_never_seen_without_its_hardware_address() {
    isolated("device-address", |settings| {
        assert!(dummies(), "this host makes no dummy, so nothing is shown");
        let gateway = maps::hardware(settings.gateway.octets());
        let mut socket = Socket::new(NETLINK_ROUTE).expect("a netlink socket");
        socket.bind_auto().expect("its address");
        socket.add_membership(LINKS).expect("words about devices");

        let _network = Network::open_in_haste(settings).expect("the network opens");

        let addresses = told(&mut socket, DEVICE);
        assert!(!addresses.is_empty(), "the kernel tells of {DEVICE}");
        assert!(
            addresses.iter().all(|address| *address == gateway),
            "udev gives a device with an address by chance another one, and can be late with it: {addresses:02x?}"
        );
    });
}
