// SPDX-License-Identifier: Apache-2.0
//! The machine's way to its caller is the one of tests/rounds/cpu: a tap, and the server's card answers for the
//! machine's address. After a takeover the neighbour says once that the address is at its card now.
#[path = "../../../../tests/rounds/cpu/src/network.rs"]
mod shared;
pub use shared::{Network, TAP};

use crate::machine::Failed;
use std::{fs, process::Command};
use virtax_vmm::TakeRequest;

/// The machine knows its neighbour by this address, on each server that it runs on. `up` sets it.
const TAP_ADDRESS: &str = "02:00:00:00:00:91";

/// udev gives a new card an address of its own when the kernel had made one up. It can look at the tap before `up` has
/// set the address and write after that. Then the machine learns udev's address, and the next server, whose tap has the
/// right one, drops what the machine sends: it is not for that card.
pub fn keep_address() -> Result<(), Failed> {
    for (program, words) in [
        ("udevadm", &["settle"][..]),
        ("ip", &["link", "set", TAP, "address", TAP_ADDRESS]),
    ] {
        if !Command::new(program).args(words).status()?.success() {
            return Err(format!("{program} {} failed", words.join(" ")).into());
        }
    }
    let now = fs::read_to_string(format!("/sys/class/net/{TAP}/address"))?;
    if now.trim() != TAP_ADDRESS {
        return Err(format!("the tap has the address {}", now.trim()).into());
    }
    Ok(())
}

/// Sends one ARP answer that was not asked for to everyone in the network of the machine's address.
pub fn announce(take: &TakeRequest) -> Result<(), Failed> {
    let net = take
        .machine
        .as_ref()
        .and_then(|m| m.nets.first())
        .ok_or("no net")?;
    let network = Network::find(&net.address)?;
    let address: std::net::Ipv4Addr = net.address.parse()?;
    let mut mac = [0; 6];
    for (byte, text) in mac.iter_mut().zip(network.card.split(':')) {
        *byte = u8::from_str_radix(text, 16)?;
    }
    let name = fs::read_dir("/sys/class/net")?
        .filter_map(|card| Some(card.ok()?.path()))
        .find(|card| {
            fs::read_to_string(card.join("address")).is_ok_and(|text| text.trim() == network.card)
        })
        .ok_or("the card is gone")?;
    let index: i32 = fs::read_to_string(name.join("ifindex"))?.trim().parse()?;
    // To everyone, from the card, about ARP: an answer that gives the address to the card. It names the card as the one
    // who asked, too. Linux takes any other answer for an address only when what it knows is older than a second.
    let mut frame = vec![0xff; 6];
    frame.extend(mac);
    frame.extend([8, 6, 0, 1, 8, 0, 6, 4, 0, 2]);
    frame.extend(mac);
    frame.extend(address.octets());
    frame.extend(mac);
    frame.extend(address.octets());
    // SAFETY: a socket call without pointers.
    let socket = unsafe { libc::socket(libc::AF_PACKET, libc::SOCK_RAW, 0) };
    if socket < 0 {
        return Err(std::io::Error::last_os_error().into());
    }
    // SAFETY: all zeros are a valid value of this plain struct.
    let mut to: libc::sockaddr_ll = unsafe { std::mem::zeroed() };
    to.sll_family = libc::AF_PACKET as u16;
    to.sll_ifindex = index;
    to.sll_halen = 6;
    // SAFETY: the frame and the address outlive the call, and their lengths are given. The socket is ours to close.
    let sent = unsafe {
        let sent = libc::sendto(
            socket,
            frame.as_ptr().cast(),
            frame.len(),
            0,
            (&raw const to).cast(),
            size_of_val(&to) as u32,
        );
        libc::close(socket);
        sent
    };
    if sent != frame.len() as isize {
        return Err("the address could not be announced".into());
    }
    Ok(())
}
