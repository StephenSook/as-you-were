//! The machine's way to the far end, the same on the server and in its second Linux: a tap, and the server's card
//! answers for the machine's address. The server's own network stays as it is.

use serde::{Deserialize, Serialize};
use std::fs;
use std::process::Command;

pub const TAP: &str = "cpu0";
/// The machine knows its neighbour by this address, so the tap must have it again after the crash.
const TAP_MAC: &str = "02:00:00:00:00:91";
/// What the machine learns instead of it in the control of that.
const ANOTHER: &str = "02:00:00:00:00:92";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Network {
    /// The server's card by its MAC: its name is another one in the second Linux.
    pub card: String,
    /// The server's own address with the length of its network, and the machine's.
    pub server: String,
    pub machine: String,
}

fn ip(arguments: &str) -> Result<String, String> {
    let failed = |error: &dyn std::fmt::Display| format!("ip {arguments}: {error}");
    let done = Command::new("ip").args(arguments.split_whitespace()).output().map_err(|error| failed(&error))?;
    if done.status.success() {
        Ok(String::from_utf8_lossy(&done.stdout).into_owned())
    } else {
        Err(failed(&String::from_utf8_lossy(&done.stderr).trim()))
    }
}

/// udev gives a new card an address of its own making, and may do so after this program has: it looks whether somebody
/// has chosen one before it sets its own. So it has to be done with the card first.
fn settled() -> Result<(), String> {
    match Command::new("udevadm").args(["settle", "--timeout=10"]).status() {
        Ok(done) if done.success() => Ok(()),
        Ok(done) => Err(format!("udevadm settle: {done}")),
        Err(error) => Err(format!("udevadm settle: {error}")),
    }
}

fn set(name: &str, value: &str) -> Result<(), String> {
    let path = format!("/proc/sys/net/ipv4/{name}");
    fs::write(&path, value).map_err(|error| format!("{path}: {error}"))
}

impl Network {
    /// The card that has an address in the machine's network.
    pub fn find(machine: &str) -> Result<Self, String> {
        let network = machine.rsplit_once('.').ok_or("the machine's address is none")?.0.to_owned() + ".";
        for line in ip("-o -4 address show")?.lines() {
            let words: Vec<&str> = line.split_whitespace().collect();
            if let [_, name, "inet", server, ..] = words[..]
                && server.starts_with(&network)
            {
                let path = format!("/sys/class/net/{name}/address");
                let card = fs::read_to_string(&path).map_err(|error| format!("{path}: {error}"))?;
                let (card, server) = (card.trim().to_owned(), server.to_owned());
                return Ok(Self { card, server, machine: machine.to_owned() });
            }
        }
        Err(format!("no card has an address beside {machine}"))
    }

    fn name(&self) -> Result<String, String> {
        let cards = fs::read_dir("/sys/class/net").map_err(|error| format!("/sys/class/net: {error}"))?;
        cards
            .filter_map(|card| Some(card.ok()?.path()))
            .find(|card| fs::read_to_string(card.join("address")).is_ok_and(|mac| mac.trim() == self.card))
            .and_then(|card| Some(card.file_name()?.to_string_lossy().into_owned()))
            .ok_or(format!("no network card has the address {}", self.card))
    }

    /// `udev`: whether it runs here. The second Linux has none, and a machine there waits for nothing.
    pub fn up(&self, udev: bool, another: bool) -> Result<(), String> {
        let (card, address) = (self.name()?, if another { ANOTHER } else { TAP_MAC });
        ip(&format!("tuntap add dev {TAP} mode tap multi_queue vnet_hdr"))?;
        if udev {
            settled()?;
        }
        ip(&format!("link set {TAP} address {address} up"))?;
        ip(&format!("address replace {} dev {card}", self.server))?;
        ip(&format!("link set {card} up"))?;
        ip(&format!("route replace {}/32 dev {TAP}", self.machine))?;
        set("ip_forward", "1")?;
        for name in [&card, TAP] {
            set(&format!("conf/{name}/proxy_arp"), "1")?;
            set(&format!("neigh/{name}/proxy_delay"), "0")?;
        }
        Ok(())
    }
}
