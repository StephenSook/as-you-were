//! Cards that write into memory by themselves. They do not stop when Linux dies: whatever they were asked for before,
//! they still bring. So the loader writes down every card that can do it, and the second Linux takes the bus away from
//! each of them before it looks at any kept memory. A card that is not on the list is a reason not to go on, unless a
//! driver of the second Linux' kernel shows that it stopped.

use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io;
use std::os::unix::fs::FileExt;
use std::path::{Path, PathBuf};

pub const PCI: &str = "/sys/bus/pci/devices";
/// The loader's list of cards, for whoever comes after the first program. `/run` goes along into the server's own system,
/// and the image with its own copy does not.
pub const CARDS: &str = "/run/raise/cards";

/// Drivers that are part of the second Linux' kernel and have their card before the first program runs. Each of them
/// resets the card, and it keeps the bus: the driver would not take it a second time. Where Linux 7.0 does it stands
/// above the name. A driver that is not here proves nothing about the old orders. One that is a module has no card yet at
/// that moment, so its card is only taken off the bus. All of these are built into Ubuntu's 7.0.0-56-generic.
///
/// The second word is whether a card that does not stop is left without the driver. Then a card that has the driver has
/// ended whatever it was asked for before. For the other two that is not sure: a card of theirs goes through when it is on
/// the list, and docs/LIMITS.md says so. Linux has waited for all five when it starts the first program
/// (init/main.c:1584, drivers/base/dd.c:364).
const RESETS: [(&str, bool); 5] = [
    // drivers/usb/host/ehci-hcd.c:698, ehci_setup: halted, or no driver. The reset comes after that.
    ("ehci-pci", true),
    // drivers/usb/host/ohci-hcd.c:601 to 607, ohci_run: reset, or no driver.
    ("ohci-pci", true),
    // drivers/usb/host/pci-quirks.c:663 to 673, uhci_reset_hc: reset and told to stop. When it does not, that is only a
    // warning. One that is stopped and asleep already is not touched (706).
    ("uhci_hcd", false),
    // drivers/virtio/virtio.c:548, register_virtio_device: reset. The old kind, before virtio 1.0, is not asked whether it
    // has done so (drivers/virtio/virtio_pci_legacy.c:97 to 100).
    ("virtio-pci", false),
    // drivers/usb/host/xhci.c:5483 and 5491, xhci_gen_setup: halted and reset, or no driver.
    ("xhci_hcd", true),
];

/// Whether the second Linux' own kernel resets a card with this driver.
pub fn resets(driver: &str) -> bool {
    RESETS.iter().any(|(name, _)| *name == driver)
}

/// Whether a card that has this driver in the second Linux has stopped for sure, also one that is on no list.
pub fn stops(driver: &str) -> bool {
    RESETS.contains(&(driver, true))
}

/// Drivers that keep their card also when it did not let go of what the dead Linux had given it, and what they write into
/// the kernel's log when it did. The security processor of AMD (drivers/crypto/ccp) has a ring in memory that it reaches by
/// its address there, past the bus and past the IOMMU (tee-dev.c, tee_alloc_ring). Its driver has a ring that is still in
/// use ended and makes a new one (tee_init_ring). When that fails the card stays with the driver all the same (sp-dev.c,
/// sp_init).
const SAYS: [(&str, &str); 1] = [("ccp", "tee enabled")];

/// The last word of a line of the list.
const HELD: &str = "held";
const FREE: &str = "free";

/// No driver has this name. The kernel offers a card with such a word in its `driver_override` to no other one.
const NOBODY: &str = "off-until-the-restart";

const COMMAND: u64 = 4;
const MAY_WRITE: u16 = 1 << 2;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Card {
    /// The address on the bus, for example 0000:01:00.0.
    pub at: String,
    /// Maker and kind, for example 8086:159b.
    pub id: String,
    pub driver: Option<String>,
    /// That driver is part of the kernel and no module.
    built_in: bool,
    /// Who says where it writes, when that is not its driver.
    others: Option<&'static str>,
    /// Its writes go through the tables of an IOMMU, so they land only where Linux let it write.
    pub held: bool,
    /// It shows a picture, and nothing else needs it.
    picture: bool,
    /// One that does more than to pass on what others send, or a part of the server's chipset that says it is one.
    bridge: bool,
    folder: PathBuf,
}

impl Card {
    /// Why nobody can say where this card writes.
    pub fn unknown(&self) -> Option<String> {
        let Card { at, id, .. } = self;
        match (self.others, self.driver.as_deref()) {
            // The tables do not help here: what they allow is just what is not known.
            (Some(others), _) => Some(format!("card {at} ({id}) writes where {others} says")),
            (None, None) => Some(format!("card {at} ({id}) may write into memory and has no driver")),
            // Better said now than after the crash.
            (None, Some(driver)) if self.built_in && !resets(driver) => Some(format!(
                "card {at} ({id}) has {driver}, a part of the kernel, and nothing says that this resets it"
            )),
            // drivers/pci/iov.c:808 to 812, sriov_init, for each card that is found. `quiet` then misses it. A virtual
            // function that a computer below gives to this server has no such link, and stays.
            (None, Some(_)) => self.folder.join("physfn").exists().then(|| {
                format!(
                    "card {at} ({id}) is a virtual function of a card of this server, and Linux switches those off \
                     while it looks for its cards, so after a crash it would not answer any more"
                )
            }),
        }
    }

    fn line(&self) -> String {
        let reach = if self.held { HELD } else { FREE };
        format!("{} {} {} {reach}\n", self.at, self.id, self.driver.as_deref().unwrap_or("-"))
    }

    fn command(&self) -> io::Result<u16> {
        let mut bytes = [0; 2];
        File::open(self.folder.join("config"))?.read_exact_at(&mut bytes, COMMAND)?;
        Ok(u16::from_le_bytes(bytes))
    }

    /// The power management of an old chipset says that it is a bridge, has a driver, and moves nothing. A bridge counts
    /// only when it has the bus.
    fn idles(&self) -> Result<bool, String> {
        let failed = |error| format!("{}: {error}", self.folder.display());
        Ok(self.bridge && self.command().map_err(failed)? & MAY_WRITE == 0)
    }

    /// Takes the bus away. The read after it also waits for everything that the card had already sent.
    fn quiet(&self) -> io::Result<bool> {
        let command = self.command()? & !MAY_WRITE;
        let config = OpenOptions::new().write(true).open(self.folder.join("config"))?;
        config.write_all_at(&command.to_le_bytes(), COMMAND)?;
        Ok(self.command()? & MAY_WRITE == 0)
    }

    /// It forgets what it was asked for. The kernel keeps its place on the bus for it, and the bus stays taken away.
    fn reset(&self) -> io::Result<bool> {
        fs::write(self.folder.join("reset"), "1")?;
        Ok(self.command()? & MAY_WRITE == 0)
    }

    /// Whether `leave_off` was the last word on it. The kernel has that word for as long as it runs.
    fn kept_off(&self) -> bool {
        fs::read_to_string(self.folder.join("driver_override")).is_ok_and(|name| name.trim_end() == NOBODY)
    }

    /// No driver of this Linux gets it, so nobody gives it the bus back.
    fn leave_off(&self) -> io::Result<bool> {
        fs::write(self.folder.join("driver_override"), NOBODY)?;
        Ok(self.command()? & MAY_WRITE == 0)
    }
}

/// Every card that may write into memory now, by its address.
pub fn writers(pci: &Path) -> Result<Vec<Card>, String> {
    let mut cards = Vec::new();
    for card in all(pci)? {
        let failed = |error| format!("{}: {error}", card.folder.display());
        if card.command().map_err(failed)? & MAY_WRITE != 0 {
            cards.push(card);
        }
    }
    Ok(cards)
}

/// Before the crash: takes each card off the bus that no driver has. The firmware can leave some of them on it, with UEFI
/// more often, and where such a card writes nobody can say. Nothing in this Linux needs it there, and a driver that comes
/// later puts its card on the bus itself. Says what was done. `turn` writes into the kernel's own switch: it lets no driver
/// begin meanwhile, and switching off takes the bus away only from a card that was switched on here.
pub fn unused(pci: &Path, turn: impl Fn(&Path, &str) -> io::Result<()>) -> Result<Vec<String>, String> {
    let mut said = Vec::new();
    for card in writers(pci)?.iter().filter(|card| card.driver.is_none() && card.others.is_none()) {
        let Card { at, id, .. } = card;
        let switch = card.folder.join("enable");
        let off = turn(&switch, "1").and_then(|()| turn(&switch, "0")).and_then(|()| card.command());
        said.push(match off {
            Ok(command) if command & MAY_WRITE == 0 => {
                format!("card {at} ({id}) has no driver and was on the bus: off now")
            }
            Ok(_) => format!("card {at} ({id}) has no driver and does not leave the bus"),
            Err(error) => format!("card {at} ({id}) has no driver and cannot be taken off the bus: {error}"),
        });
    }
    Ok(said)
}

/// Which cards could write to all memory after a crash, for as long as nobody has taken the bus from them, in words for
/// a person. The table of an IOMMU can hold a card back, pass it through, or there is no IOMMU at all.
pub fn reach(pci: &Path) -> Result<Vec<String>, String> {
    const UNTIL: &str = "until the second Linux takes the bus from";
    let cards = all(pci)?;
    let without = !cards.iter().any(|card| card.folder.join("iommu_group").exists());
    let (held, loose): (Vec<_>, Vec<_>) = cards.iter().partition(|card| card.held);
    if without {
        return Ok(vec![format!("no IOMMU is in use: after a crash each card can write to all memory {UNTIL} it")]);
    }
    if held.is_empty() {
        return Ok(vec![format!(
            "the IOMMU holds no card back (iommu=pt): after a crash each can write to all memory {UNTIL} it"
        )]);
    }
    let mut lines = Vec::new();
    for card in loose {
        if !card.idles()? {
            let Card { at, id, driver, .. } = card;
            let driver = driver.as_deref().unwrap_or("no driver");
            lines
                .push(format!("card {at} ({id}, {driver}) goes past the IOMMU: it can write to all memory {UNTIL} it"));
        }
    }
    Ok(lines)
}

/// Every card but those that write nothing of their own.
fn all(pci: &Path) -> Result<Vec<Card>, String> {
    let failed = |what: &Path, error: io::Error| format!("{}: {error}", what.display());
    let mut cards = Vec::new();
    for entry in fs::read_dir(pci).map_err(|error| failed(pci, error))? {
        let folder = entry.map_err(|error| failed(pci, error))?.path();
        let hex = |name: &str| {
            let path = folder.join(name);
            let text = fs::read_to_string(&path).map_err(|error| failed(&path, error))?;
            u32::from_str_radix(text.trim().trim_start_matches("0x"), 16)
                .map_err(|error| format!("{}: {error}", path.display()))
        };
        let kind = hex("class")? >> 8;
        let driver = driver(&folder);
        let group = fs::read_to_string(folder.join("iommu_group/type"));
        let others = [("infiniband", "another computer"), ("vfio-dev", "a program"), ("uio", "a program")];
        let card = Card {
            at: folder.file_name().unwrap_or_default().to_string_lossy().into_owned(),
            id: format!("{:04x}:{:04x}", hex("vendor")?, hex("device")?),
            others: others.iter().find(|(kind, _)| folder.join(kind).exists()).map(|(_, who)| *who),
            built_in: driver.is_some() && !folder.join("driver/module/initstate").exists(),
            // The computer below writes for a virtio card, usually past these tables.
            held: group.is_ok_and(|kind| kind.starts_with("DMA")) && driver.as_deref() != Some("virtio-pci"),
            driver,
            picture: kind >> 8 == 0x03,
            bridge: kind >> 8 == 0x06,
            folder,
        };
        if !raise_dead::passes_on(kind) {
            cards.push(card);
        }
    }
    cards.sort_by(|one, other| one.at.cmp(&other.at));
    Ok(cards)
}

fn driver(card: &Path) -> Option<String> {
    let to = fs::read_link(card.join("driver")).ok()?;
    Some(to.file_name()?.to_string_lossy().into_owned())
}

/// The list that the loader puts beside the first program: a card per line, address, kind, driver and reach.
pub fn list(cards: &[Card]) -> String {
    cards.iter().map(Card::line).collect()
}

/// The lines of the list that this Linux itself was started with whose card is there and is not among `now`: the server's
/// own system, which is still to start, will give it its driver and the bus again. The loader before had looked at that
/// driver, and here none is there yet that could be looked at.
pub fn told_before(pci: &Path, list: &str, now: &[Card]) -> Result<String, String> {
    let there = all(pci)?;
    let same =
        |cards: &[Card], line: &str| cards.iter().any(|card| line.starts_with(&format!("{} {} ", card.at, card.id)));
    Ok(list.lines().filter(|line| same(&there, line) && !same(now, line)).map(|line| format!("{line}\n")).collect())
}

/// The list for the next second Linux: every card that can write now, and every one that this Linux keeps off the bus. That one
/// may still have what an earlier Linux had asked of it, so the next one has to keep it off as well, whatever is loaded in
/// between. `before` is the list that this Linux itself was started with, as long as the server's own system is still to start.
pub fn next_list(pci: &Path, before: Option<&str>, now: &[Card]) -> Result<String, String> {
    let mut lines = list(now);
    if let Some(before) = before {
        lines += &told_before(pci, before, now)?;
    }
    for card in all(pci)?.iter().filter(|card| card.kept_off()) {
        if !lines.lines().any(|line| line.starts_with(&format!("{} {} ", card.at, card.id))) {
            lines += &card.line();
        }
    }
    Ok(lines)
}

/// What was done about the cards, and every reason not to go on.
#[derive(Debug, Default)]
pub struct Quiet {
    pub said: Vec<String>,
    pub reasons: Vec<String>,
}

/// In the second Linux: after this no card of the dead one writes any more, as far as its own kernel can know. That a card
/// on the list with one of the two drivers that do not make sure of it has stopped is taken for granted.
pub fn quiet(pci: &Path, list: &str) -> Quiet {
    let mut done = Quiet::default();
    let mut expected: BTreeMap<&str, (&str, &str, &str)> = BTreeMap::new();
    for line in list.lines() {
        let words: Vec<&str> = line.split_whitespace().collect();
        match words[..] {
            [at, id, driver, reach @ (HELD | FREE)] => {
                let reach = match reach {
                    HELD => "until then the dead Linux' IOMMU tables held it",
                    _ => "until then it could write anywhere",
                };
                expected.insert(at, (id, driver, reach));
            }
            _ => done.reasons.push(format!("the list of cards has a line that is none: {line}")),
        }
    }
    let (cards, mut never) = match (writers(pci), all(pci)) {
        (Ok(cards), Ok(all)) => (cards, all),
        (Err(error), _) | (_, Err(error)) => {
            done.reasons.push(format!("the cards cannot be listed: {error}"));
            return done;
        }
    };
    // As the crash left them, before the first one is stopped. Such a card was asked for nothing, so nothing has to be
    // done about it later.
    never.retain(|card| !expected.contains_key(card.at.as_str()) && !cards.iter().any(|other| other.at == card.at));
    for card in &cards {
        let Card { at, id, .. } = card;
        let listed = expected.remove(at.as_str()).filter(|(before, ..)| before == id);
        let reach = listed.map_or("the loader did not see it", |(.., reach)| reach);
        let driver = card.driver.as_deref();
        // Then it is still, whoever used it before: one that was taken away from the dead Linux is not on the list.
        let still = driver.is_some_and(stops);
        if listed.is_none() && !still {
            done.reasons.push(format!("card {at} ({id}) may write into memory and is not on the list of the loader"));
        }
        if let Some(driver) = driver.filter(|driver| resets(driver)) {
            done.said.push(format!("{at} reset by {driver}, a part of this kernel, {reach}"));
            continue;
        }
        if let Some(driver) = driver {
            done.reasons.push(format!("card {at} ({id}) has {driver} already, and nothing says that this resets it"));
        }
        match card.quiet() {
            Ok(true) => done.said.push(format!("{at} off the bus, {reach}")),
            Ok(false) => done.reasons.push(format!("card {at} ({id}) does not leave the bus")),
            Err(error) => done.reasons.push(format!("card {at} ({id}) cannot be taken off the bus: {error}")),
        }
    }
    // Reset by a driver of this Linux that has not switched it on again, or not there any more.
    for (at, (id, driver, reach)) in expected {
        if pci.join(at).join("config").exists() {
            done.said.push(format!("{at} is off already, {reach}"));
        } else {
            done.reasons.push(format!("card {at} ({id}, {driver}) does not answer any more, so nobody can stop it"));
        }
    }
    done.said.extend(
        never
            .iter()
            .map(|card| format!("{} never had the bus: not when this was loaded, and not after the crash", card.at)),
    );
    done
}

/// In the second Linux, before any of the dead one's memory is given away: each card that no driver of this Linux has
/// taken still has the dead one's page tables, so the bus is taken from it, also when somebody has given it back.
pub fn without_driver(pci: &Path) -> Quiet {
    let mut done = Quiet::default();
    let cards = match writers(pci) {
        Ok(cards) => cards,
        Err(error) => {
            done.reasons.push(format!("the cards cannot be listed: {error}"));
            return done;
        }
    };
    for card in cards.iter().filter(|card| card.driver.is_none()) {
        let Card { at, id, .. } = card;
        match card.quiet() {
            Ok(true) => done.said.push(format!("card {at} ({id}) has no driver here and was on the bus: off now")),
            Ok(false) => done.reasons.push(format!("card {at} ({id}) has no driver here and does not leave the bus")),
            Err(error) => done.reasons.push(format!("card {at} ({id}) cannot be taken off the bus: {error}")),
        }
    }
    done
}

/// What `forget` needs of the kernel.
#[derive(Clone, Copy)]
pub struct Kernel<'a> {
    /// Has it load the driver for a card of this kind. That does nothing when the driver is there already.
    pub load: &'a dyn Fn(&str) -> Result<(), String>,
    /// Has it look for a driver for the card at this address, among those that are there.
    pub offer: &'a dyn Fn(&str) -> Result<(), String>,
    /// Its log, a record each.
    pub log: &'a dyn Fn() -> Result<Vec<String>, String>,
}

/// Why it is not known that a card with this driver let go of the dead Linux' memory, for a driver that `SAYS` it.
fn unsaid(card: &Card, driver: &str, kernel: Kernel) -> Option<String> {
    let (_, words) = SAYS.iter().find(|(name, _)| *name == driver)?;
    let line = format!("{driver} {}: {words}", card.at);
    let own = |record: &String| {
        // "priority,number,microseconds,flags;text", and what a program writes there has a priority of 8 or more.
        let (head, text) = record.split_once(';')?;
        let priority: u32 = head.split(',').next()?.parse().ok()?;
        (priority < 8 && text.lines().next() == Some(line.as_str())).then_some(())
    };
    let why = match (kernel.log)() {
        Ok(log) if log.iter().any(|record| own(record).is_some()) => return None,
        Ok(_) => String::new(),
        Err(error) => format!(": {error}"),
    };
    let Card { at, id, .. } = card;
    Some(format!("card {at} ({id}) has its driver, {driver}, and the kernel's log does not say of it \"{words}\"{why}"))
}

/// The same, and every card forgets what the dead Linux had asked of it: the driver that comes later may give it the bus
/// back before it resets it, and by then that memory belongs to somebody else. `list` is what the loader saw: a card that
/// is not on it, and not on the bus either, was asked for nothing.
pub fn forget(pci: &Path, list: &str, kernel: Kernel) -> Quiet {
    // What had the bus until now is not to be seen any more after that.
    let on_bus = writers(pci);
    let mut done = without_driver(pci);
    let (on_bus, cards) = match (on_bus, all(pci)) {
        (Ok(on_bus), Ok(cards)) => (on_bus, cards),
        (Err(error), _) | (_, Err(error)) => {
            done.reasons.push(format!("the cards cannot be listed: {error}"));
            return done;
        }
    };
    let had_orders = |card: &Card| {
        list.lines().any(|line| line.starts_with(&format!("{} {} ", card.at, card.id)))
            || on_bus.iter().any(|one| one.at == card.at)
    };
    for card in &cards {
        let name = format!("card {} ({})", card.at, card.id);
        if let Some(driver) = &card.driver {
            // It may have failed before this was asked, for example when this runs for the second time.
            done.reasons.extend(had_orders(card).then(|| unsaid(card, driver, kernel)).flatten());
            continue;
        }
        if !had_orders(card) {
            done.said
                .push(format!("{name} has no driver here and never had the bus in the dead Linux: nothing to forget"));
            continue;
        }
        let reset = card.folder.join("reset").exists().then(|| card.reset());
        let why = match &reset {
            None => "offers no reset".to_owned(),
            Some(Err(error)) => format!("cannot be reset: {error}"),
            Some(Ok(still_off)) => {
                if *still_off {
                    done.said.push(format!("{name} has no driver here: off the bus, reset, still off"));
                } else {
                    done.reasons.push(format!("{name} is on the bus again after its reset"));
                }
                continue;
            }
        };
        // Nothing says that the driver of one that shows a picture stops it before it gives it the bus.
        if card.picture {
            match card.leave_off() {
                Ok(true) => done.said.push(format!(
                    "{name} {why}: it only shows a picture, so it stays off the bus and without a driver until the \
                     server is restarted"
                )),
                Ok(false) => done.reasons.push(format!("{name} {why}, and is on the bus again")),
                Err(error) => done.reasons.push(format!("{name} {why}, and a driver can still take it: {error}")),
            }
            continue;
        }
        if reset.is_some() {
            done.reasons.push(format!("{name} {why}"));
            continue;
        }
        // Its driver resets it before it uses it, and now everything that it could still write to is the dead Linux'.
        let kind = fs::read_to_string(card.folder.join("modalias")).map_err(|error| error.to_string());
        let mut given = kind.and_then(|kind| (kernel.load)(kind.trim()));
        if driver(&card.folder).is_none() {
            // The first program has loaded some while none could have a card (main.rs, same_processor).
            given = given.and_then(|()| (kernel.offer)(&card.at));
        }
        if let Some(driver) = driver(&card.folder) {
            match unsaid(card, &driver, kernel) {
                None => done.said.push(format!("{name} offers no reset: it has its driver now, {driver}")),
                Some(why) => done.reasons.push(why),
            }
        } else {
            let why = given.err().map(|error| format!(": {error}")).unwrap_or_default();
            done.reasons
                .push(format!("{name} had the bus in the dead Linux, has no driver here and offers no reset{why}"));
        }
    }
    done
}

/// Which cards `forget` left without a driver, in words for a person.
pub fn left_off(pci: &Path) -> Vec<String> {
    let line = |Card { at, id, .. }: &Card| {
        format!(
            "this server has no picture of its own until it is restarted: card {at} ({id}) could not be reset after the \
             crash, so it is kept off the bus and gets no driver"
        )
    };
    all(pci).unwrap_or_default().iter().filter(|card| card.kept_off()).map(line).collect()
}

/// Before a Linux gets memory up to `end`: each card whose driver can name no memory there, in words for a person. What
/// lies above its reach has to be copied for it, or go through the tables of an IOMMU. A driver may have decided this
/// when it saw how little memory a second Linux has, so it is asked after that.
pub fn narrow(pci: &Path, end: u64) -> Result<Vec<String>, String> {
    let mut found = Vec::new();
    for card in all(pci)?.iter().filter(|card| !card.held) {
        let Some(driver) = &card.driver else { continue };
        if card.idles()? {
            continue;
        }
        let path = card.folder.join("dma_mask_bits");
        let text = fs::read_to_string(&path).map_err(|error| format!("{}: {error}", path.display()))?;
        let bits: u32 = text.trim().parse().map_err(|error| format!("{}: {error}", path.display()))?;
        if 1_u64.checked_shl(bits).is_some_and(|reach| reach < end) {
            let Card { at, id, .. } = card;
            found.push(format!("card {at} ({id}, {driver}) reaches only memory whose address has {bits} bits"));
        }
    }
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;
    use std::sync::atomic::{AtomicU32, Ordering};

    /// A folder that looks as the kernel shows its cards.
    struct Bus(PathBuf);

    impl Bus {
        fn new() -> Bus {
            static NEXT: AtomicU32 = AtomicU32::new(0);
            let name = format!("raise-bus-{}-{}", std::process::id(), NEXT.fetch_add(1, Ordering::Relaxed));
            let path = std::env::temp_dir().join(name).join("devices");
            fs::create_dir_all(&path).expect("a new folder");
            Bus(path)
        }

        fn card(&self, at: &str, class: &str, driver: Option<&str>, command: u8) -> PathBuf {
            let folder = self.0.join(at);
            fs::create_dir(&folder).expect("a new card");
            fs::write(folder.join("vendor"), "0x8086\n").expect("vendor");
            fs::write(folder.join("device"), "0x159b\n").expect("device");
            fs::write(folder.join("class"), class).expect("class");
            let mut config = [0u8; 64];
            config[4] = command;
            fs::write(folder.join("config"), config).expect("config");
            if let Some(driver) = driver {
                let from = self.0.with_file_name("drivers").join(driver);
                fs::create_dir_all(from.join("module")).expect("a driver");
                if !resets(driver) && driver != "ata_piix" {
                    fs::write(from.join("module/initstate"), "live\n").expect("a module");
                }
                symlink(&from, folder.join("driver")).expect("driver");
            }
            folder
        }
    }

    impl Drop for Bus {
        fn drop(&mut self) {
            drop(self.0.parent().map(fs::remove_dir_all));
        }
    }

    #[test]
    fn only_what_may_write_is_listed() {
        let bus = Bus::new();
        bus.card("0000:00:00.2", "0x080600", None, 6);
        bus.card("0000:00:02.1", "0x060400", Some("pcieport"), 7);
        bus.card("0000:00:14.3", "0x060100", None, 15);
        bus.card("0000:08:00.0", "0x130000", None, 2);
        bus.card("0000:03:00.0", "0x010802", Some("nvme"), 6);
        for (at, driver, kind) in [
            ("0000:01:00.0", "ice", "DMA-FQ\n"),
            ("0000:02:00.0", "ice", "identity\n"),
            ("0000:04:00.0", "virtio-pci", "DMA\n"),
        ] {
            let group = bus.card(at, "0x020000", Some(driver), 6).join("iommu_group");
            fs::create_dir(&group).expect("group");
            fs::write(group.join("type"), kind).expect("type");
        }
        let cards = writers(&bus.0).expect("a list");
        assert_eq!(
            list(&cards),
            "0000:01:00.0 8086:159b ice held\n0000:02:00.0 8086:159b ice free\n0000:03:00.0 8086:159b nvme free\n\
             0000:04:00.0 8086:159b virtio-pci free\n"
        );
        assert_eq!(cards.iter().find_map(Card::unknown), None);
    }

    #[test]
    fn only_a_bridge_that_passes_on_what_others_send_is_left_out() {
        let bus = Bus::new();
        for kind in 0..8 {
            bus.card(&format!("0000:00:0{kind}.0"), &format!("0x060{kind}00"), None, 7);
        }
        let named = || writers(&bus.0).expect("a list").iter().map(|card| card.at.clone()).collect::<Vec<_>>();
        assert_eq!(named(), [""; 0]);
        // Memory of another computer lies behind these two, and a switch between graphics cards has the last kind too.
        bus.card("0000:01:00.0", "0x060940", Some("ntb_hw_amd"), 7);
        let other = bus.card("0000:02:00.0", "0x068000", Some("ntb_hw_intel"), 7);
        bus.card("0000:03:00.0", "0x060a00", Some("mlx5_core"), 7);
        assert_eq!(named(), ["0000:01:00.0", "0000:02:00.0", "0000:03:00.0"]);
        fs::remove_file(other.join("driver")).expect("no driver");
        let why: Vec<_> = writers(&bus.0).expect("a list").iter().filter_map(Card::unknown).collect();
        assert_eq!(why, ["card 0000:02:00.0 (8086:159b) may write into memory and has no driver"]);
        let done = quiet(&bus.0, "0000:01:00.0 8086:159b ntb_hw_amd free\n0000:03:00.0 8086:159b mlx5_core free\n");
        assert!(done.reasons.iter().any(|why| why.starts_with("card 0000:02:00.0 ")), "{:?}", done.reasons);
        assert_eq!(fs::read(other.join("config")).expect("config")[4], 3);
    }

    #[test]
    fn the_power_management_of_an_old_chipset_is_no_reason() {
        let bus = Bus::new();
        // As QEMU's older chipset has it: the kind of another bridge, a driver, and it never asks for the bus.
        let power = bus.card("0000:00:01.3", "0x068000", Some("piix4_smbus"), 3);
        fs::write(power.join("dma_mask_bits"), "32\n").expect("bits");
        assert_eq!(writers(&bus.0), Ok(vec![]));
        assert_eq!(narrow(&bus.0, 1 << 40), Ok(vec![]));
        assert_eq!(quiet(&bus.0, "").reasons, [""; 0]);
        // Beside a card that a table holds back, it is not said of it that it can write to all memory.
        let held = bus.card("0000:01:00.0", "0x020000", Some("ice"), 7);
        fs::write(held.join("dma_mask_bits"), "64\n").expect("bits");
        fs::create_dir(held.join("iommu_group")).expect("group");
        fs::write(held.join("iommu_group/type"), "DMA-FQ\n").expect("type");
        assert_eq!(reach(&bus.0), Ok(vec![]));
        // One of that kind that has the bus moves something of its own.
        fs::write(power.join("config"), [0, 0, 0, 0, 7, 0]).expect("config");
        assert_eq!(narrow(&bus.0, 1 << 40).map(|named| named.len()), Ok(1));
        assert_eq!(reach(&bus.0).map(|told| told.len()), Ok(1));
    }

    #[test]
    fn a_card_that_does_not_reach_new_memory_is_named() {
        let bus = Bus::new();
        for (at, driver, bits) in [
            ("0000:01:00.0", Some("e1000"), "32\n"),
            ("0000:02:00.0", Some("nvme"), "64\n"),
            ("0000:03:00.0", None, "32\n"),
            ("0000:04:00.0", Some("virtio-pci"), "44\n"),
        ] {
            // Also one that does not write now.
            fs::write(bus.card(at, "0x020000", driver, 3).join("dma_mask_bits"), bits).expect("bits");
        }
        // A bridge moves nothing of its own.
        bus.card("0000:00:02.1", "0x060400", Some("pcieport"), 7);
        let named = |end| narrow(&bus.0, end).expect("cards");
        assert_eq!(named(1 << 32), [""; 0]);
        let e1000 = "card 0000:01:00.0 (8086:159b, e1000) reaches only memory whose address has 32 bits";
        assert_eq!(named((1 << 32) + 1), [e1000]);
        assert_eq!(named((1 << 44) + 1).len(), 2);
        let group = bus.0.join("0000:01:00.0/iommu_group");
        fs::create_dir(&group).expect("group");
        fs::write(group.join("type"), "DMA-FQ\n").expect("type");
        assert_eq!(named((1 << 32) + 1), [""; 0]);
        fs::remove_file(bus.0.join("0000:02:00.0/dma_mask_bits")).expect("gone");
        assert!(narrow(&bus.0, 1).is_err());
    }

    #[test]
    fn a_person_is_told_what_no_table_holds_back() {
        let bus = Bus::new();
        bus.card("0000:00:02.1", "0x060400", Some("pcieport"), 7);
        let cards = [("0000:01:00.0", "0x020000", Some("ice"), 7), ("0000:02:00.0", "0x030000", None, 3)];
        let cards = cards.map(|(at, class, driver, command)| bus.card(at, class, driver, command));
        let told = || reach(&bus.0).expect("lines");
        assert_eq!(told().len(), 1);
        assert!(told()[0].starts_with("no IOMMU is in use"));
        let tables = |kinds: [&str; 2]| {
            for (card, kind) in cards.iter().zip(kinds) {
                fs::create_dir_all(card.join("iommu_group")).expect("group");
                fs::write(card.join("iommu_group/type"), kind).expect("type");
            }
        };
        tables(["identity\n", "identity\n"]);
        assert_eq!(told().len(), 1);
        assert!(told()[0].contains("(iommu=pt)"));
        // Also one that does not write now: its bus may come back.
        tables(["DMA-FQ\n", "identity\n"]);
        assert_eq!(told().len(), 1);
        assert!(told()[0].starts_with("card 0000:02:00.0 (8086:159b, no driver) goes past the IOMMU"));
        tables(["DMA-FQ\n", "DMA\n"]);
        assert_eq!(told(), Vec::<String>::new());
    }

    #[test]
    fn nobody_knows_where_these_write() {
        let bus = Bus::new();
        fs::create_dir(bus.card("0000:01:00.0", "0x020000", Some("vfio-pci"), 6).join("vfio-dev")).expect("vfio");
        bus.card("0000:02:00.0", "0x020000", None, 6);
        fs::create_dir(bus.card("0000:03:00.0", "0x020000", Some("mlx5_core"), 6).join("infiniband")).expect("rdma");
        fs::create_dir(bus.card("0000:04:00.0", "0x020000", Some("igb_uio"), 6).join("uio")).expect("uio");
        bus.card("0000:05:00.0", "0x010180", Some("ata_piix"), 6);
        let whole = bus.card("0000:08:00.0", "0x020000", Some("igb"), 6);
        symlink(&whole, bus.card("0000:08:10.0", "0x020000", Some("igbvf"), 6).join("physfn")).expect("its card");
        // These two are as they have to be, and so is the card that the virtual function is of.
        bus.card("0000:06:00.0", "0x020000", Some("r8169"), 6);
        bus.card("0000:07:00.0", "0x0c0330", Some("xhci_hcd"), 6);
        let why: Vec<_> = writers(&bus.0).expect("a list").iter().filter_map(Card::unknown).collect();
        assert_eq!(
            why,
            [
                "card 0000:01:00.0 (8086:159b) writes where a program says",
                "card 0000:02:00.0 (8086:159b) may write into memory and has no driver",
                "card 0000:03:00.0 (8086:159b) writes where another computer says",
                "card 0000:04:00.0 (8086:159b) writes where a program says",
                "card 0000:05:00.0 (8086:159b) has ata_piix, a part of the kernel, and nothing says that this resets it",
                "card 0000:08:10.0 (8086:159b) is a virtual function of a card of this server, and Linux switches those \
                 off while it looks for its cards, so after a crash it would not answer any more",
            ]
        );
    }

    #[test]
    fn the_second_linux_stops_them_all() {
        let bus = Bus::new();
        let nvme = bus.card("0000:03:00.0", "0x010802", None, 7);
        bus.card("0000:04:00.0", "0x020000", Some("virtio-pci"), 7);
        bus.card("0000:05:00.0", "0x020000", None, 3);
        let list = "0000:03:00.0 8086:159b nvme held\n0000:04:00.0 8086:159b virtio-pci free\n0000:05:00.0 8086:159b igb free\n";
        let done = quiet(&bus.0, list);
        assert_eq!(done.reasons, Vec::<String>::new());
        assert_eq!(
            done.said,
            [
                "0000:03:00.0 off the bus, until then the dead Linux' IOMMU tables held it",
                "0000:04:00.0 reset by virtio-pci, a part of this kernel, until then it could write anywhere",
                "0000:05:00.0 is off already, until then it could write anywhere"
            ]
        );
        // Only the one bit is taken away.
        assert_eq!(fs::read(nvme.join("config")).expect("config")[4], 3);
    }

    #[test]
    fn a_driver_that_has_a_card_already_has_to_reset_it() {
        let bus = Bus::new();
        bus.card("0000:00:1d.0", "0x0c0330", Some("xhci_hcd"), 7);
        let disk = bus.card("0000:00:1f.2", "0x010180", Some("ata_piix"), 7);
        let list = "0000:00:1d.0 8086:159b xhci_hcd held\n0000:00:1f.2 8086:159b ata_piix free\n";
        let done = quiet(&bus.0, list);
        assert_eq!(
            done.reasons,
            ["card 0000:00:1f.2 (8086:159b) has ata_piix already, and nothing says that this resets it"]
        );
        assert_eq!(
            done.said[0],
            "0000:00:1d.0 reset by xhci_hcd, a part of this kernel, until then the dead Linux' IOMMU tables held it"
        );
        // It is taken off the bus all the same.
        assert_eq!(fs::read(disk.join("config")).expect("config")[4], 3);
    }

    #[test]
    fn a_card_that_no_driver_has_is_not_left_on_the_bus() {
        let bus = Bus::new();
        let left = bus.card("0000:01:00.0", "0x020000", None, 7);
        let stays = bus.card("0000:02:00.0", "0x020000", None, 7);
        bus.card("0000:03:00.0", "0x020000", None, 7);
        let taken = bus.card("0000:04:00.0", "0x020000", Some("ice"), 7);
        let given = bus.card("0000:05:00.0", "0x020000", None, 7);
        fs::create_dir(given.join("uio")).expect("uio");
        let bridge = bus.card("0000:00:02.1", "0x060400", None, 7);
        let command = |card: &Path| fs::read(card.join("config")).expect("config")[4];
        // As the kernel does it (enable_store in drivers/pci/pci-sysfs.c): only what was switched on is switched off.
        let turn = |switch: &Path, to: &str| {
            let card = switch.parent().expect("a card");
            if card.ends_with("0000:03:00.0") {
                return Err(io::Error::other("a driver has begun"));
            }
            if to == "0" && fs::read_to_string(switch)? == "1" && card != stays {
                let mut config = fs::read(card.join("config"))?;
                config[4] &= 3;
                fs::write(card.join("config"), config)?;
            }
            fs::write(switch, to)
        };
        assert_eq!(
            unused(&bus.0, turn).expect("a list"),
            [
                "card 0000:01:00.0 (8086:159b) has no driver and was on the bus: off now",
                "card 0000:02:00.0 (8086:159b) has no driver and does not leave the bus",
                "card 0000:03:00.0 (8086:159b) has no driver and cannot be taken off the bus: a driver has begun",
            ]
        );
        assert_eq!([&left, &taken, &given, &bridge].map(|card| command(card)), [3, 7, 7, 7]);
        assert_eq!(unused(&bus.0, turn).expect("a list").len(), 2);
    }

    #[test]
    fn a_card_that_gets_its_driver_only_later_is_on_the_next_list_too() {
        let bus = Bus::new();
        bus.card("0000:00:1f.2", "0x010601", None, 3);
        let drive = bus.card("0000:03:00.0", "0x010802", Some("nvme"), 7);
        let list = "0000:00:1f.2 8086:159b ahci free\n0000:03:00.0 8086:159b nvme held\n0000:07:00.0 8086:159b igb free\n\
                    0000:00:1f.2 8086:1111 ahci free\n";
        // Not the one that is among them already, not one that is gone, and not another card in its place.
        let now = writers(&bus.0).expect("cards");
        assert_eq!(told_before(&bus.0, list, &now).as_deref(), Ok("0000:00:1f.2 8086:159b ahci free\n"));
        fs::write(drive.join("device"), "0x2222\n").expect("another card");
        assert_eq!(told_before(&bus.0, list, &[]).as_deref(), Ok("0000:00:1f.2 8086:159b ahci free\n"));
        assert!(told_before(&bus.0.join("none"), list, &now).is_err());
    }

    /// A real server had it so on 27 December 2026: its network's list was new some seconds after the comeback, so the second
    /// Linux loaded the next one a second time, and that one gave the driver a card that nobody had reset.
    #[test]
    fn a_card_that_is_kept_off_is_on_the_list_of_every_load() {
        let bus = Bus::new();
        let picture = bus.card("0000:07:00.0", "0x030000", None, 3);
        bus.card("0000:03:00.0", "0x010802", Some("nvme"), 7);
        // It never had the bus, and one that was reset. Neither has anything to forget in the next Linux.
        bus.card("0000:00:14.0", "0x0c0500", None, 3);
        fs::write(bus.card("0000:06:00.0", "0x010601", None, 3).join("reset"), "").expect("reset");
        let mut told =
            "0000:03:00.0 8086:159b nvme held\n0000:06:00.0 8086:159b ahci held\n0000:07:00.0 8086:159b amdgpu free\n"
                .to_owned();
        // Each second Linux begins without the word that keeps a card from its driver.
        for number in 1..4 {
            fs::write(picture.join("driver_override"), "(null)\n").expect("the kernel's file for it");
            let done = forget(&bus.0, &told, NONE);
            assert_eq!(done.reasons, [""; 0]);
            assert_eq!(left_off(&bus.0).len(), 1, "second Linux {number}: {:?}", done.said);
            let now = writers(&bus.0).expect("cards");
            let early = next_list(&bus.0, Some(&told), &now).expect("a list");
            let names = |list: &str| {
                let mut names: Vec<_> =
                    list.lines().filter_map(|line| line.split(' ').next().map(str::to_owned)).collect();
                names.sort_unstable();
                names
            };
            assert_eq!(names(&early), names(&told), "each card of the list before, once");
            // The server's own system has started, and something has changed.
            let later = next_list(&bus.0, None, &now).expect("a list");
            assert_eq!(
                later, "0000:03:00.0 8086:159b nvme free\n0000:07:00.0 8086:159b - free\n",
                "second Linux {number}"
            );
            told = later;
        }
    }

    #[test]
    fn a_card_that_is_kept_off_and_cannot_be_asked_is_an_error() {
        let bus = Bus::new();
        assert!(next_list(&bus.0.join("none"), None, &[]).is_err());
    }

    #[test]
    fn a_card_without_a_driver_loses_the_bus_again() {
        let bus = Bus::new();
        let port = bus.card("0000:01:00.1", "0x020000", None, 7);
        let taken = bus.card("0000:01:00.0", "0x020000", Some("ice"), 7);
        let done = without_driver(&bus.0);
        assert_eq!(done.reasons, Vec::<String>::new());
        assert_eq!(done.said, ["card 0000:01:00.1 (8086:159b) has no driver here and was on the bus: off now"]);
        let command = |card: &Path| fs::read(card.join("config")).expect("config")[4];
        assert_eq!((command(&port), command(&taken)), (3, 7));
        assert_eq!(without_driver(&bus.0).said, Vec::<String>::new());
        assert_eq!(without_driver(&bus.0.join("none")).reasons.len(), 1);
    }

    const NONE: Kernel = Kernel {
        load: &|kind| panic!("nothing needs a driver for {kind}"),
        offer: &|at| panic!("nothing asks for a driver for {at}"),
        log: &|| panic!("nothing asks the kernel's log"),
    };

    #[test]
    fn a_card_is_off_the_bus_then_reset_then_looked_at_again() {
        let bus = Bus::new();
        let card = bus.card("0000:01:00.1", "0x020000", None, 7);
        let config = card.join("config");
        let command = || fs::read(&config).expect("config")[4];
        // The kernel's file for it. Whoever writes there waits until this end is open.
        let reset = card.join("reset");
        let made = std::process::Command::new("mkfifo").arg(&reset).status().expect("mkfifo");
        assert!(made.success());
        let forgotten = |back: bool| {
            std::thread::scope(|scope| {
                let done = scope.spawn(|| forget(&bus.0, "0000:01:00.1 8086:159b ice held\n", NONE));
                let mut asked = File::open(&reset).expect("somebody asks for a reset");
                let before = command();
                // This one takes the bus by itself when it is reset.
                if back {
                    let file = OpenOptions::new().write(true).open(&config).expect("config");
                    file.write_all_at(&[7], COMMAND).expect("write");
                }
                assert_eq!((io::read_to_string(&mut asked).expect("a word"), before), ("1".into(), 3));
                done.join().expect("no panic")
            })
        };
        let done = forgotten(false);
        assert_eq!(done.reasons, [""; 0]);
        assert_eq!(done.said[1..], ["card 0000:01:00.1 (8086:159b) has no driver here: off the bus, reset, still off"]);
        // It may have looked again before this card took the bus. Then once more.
        let found = (0..1000).map(|_| forgotten(true).reasons).find(|reasons| !reasons.is_empty());
        let found = found.expect("it looks again after a reset");
        assert_eq!(found, ["card 0000:01:00.1 (8086:159b) is on the bus again after its reset"]);
    }

    #[test]
    fn only_a_card_that_had_orders_and_has_no_driver_is_reset() {
        let bus = Bus::new();
        let cards = [
            // On the loader's list, and off the bus since the second Linux began.
            bus.card("0000:01:00.0", "0x020000", None, 3),
            // It never had the bus: a bus for sensors, for example.
            bus.card("0000:00:1f.3", "0x0c0500", None, 3),
            // Another card in the place of one on the list.
            bus.card("0000:02:00.0", "0x020000", None, 3),
            // Its driver has reset it.
            bus.card("0000:03:00.0", "0x010802", Some("nvme"), 7),
        ];
        cards.iter().for_each(|card| fs::write(card.join("reset"), "").expect("reset"));
        let list =
            "0000:01:00.0 8086:159b ice held\n0000:02:00.0 8086:1111 ice held\n0000:03:00.0 8086:159b nvme held\n";
        let never = "0000:00:1f.3 never had the bus: not when this was loaded, and not after the crash";
        assert_eq!(quiet(&bus.0, list).said.last().map(String::as_str), Some(never));
        let done = forget(&bus.0, list, NONE);
        assert_eq!(done.reasons, [""; 0]);
        assert!(done.said[0].starts_with("card 0000:00:1f.3 (8086:159b) has no driver here and never had the bus"));
        let asked = cards.map(|card| fs::read_to_string(card.join("reset")).expect("reset"));
        assert_eq!(asked, ["1", "", "", ""]);
    }

    #[test]
    fn a_card_without_a_reset_gets_its_driver_first_or_is_named() {
        let bus = Bus::new();
        let disk = bus.card("0000:00:1f.2", "0x010601", None, 3);
        fs::write(disk.join("modalias"), "pci:v00008086d0000159B\n").expect("modalias");
        let list = "0000:00:1f.2 8086:159b ahci held\n";
        let offered = std::cell::Cell::new(0);
        let offer = |at: &str| {
            assert_eq!(at, "0000:00:1f.2");
            offered.set(offered.get() + 1);
            Ok(())
        };
        let why = |load: fn(&str) -> Result<(), String>| {
            forget(&bus.0, list, Kernel { load: &load, offer: &offer, ..NONE }).reasons
        };
        let words =
            "card 0000:00:1f.2 (8086:159b) had the bus in the dead Linux, has no driver here and offers no reset";
        assert_eq!(why(|_| Ok(())), [words]);
        assert_eq!(why(|_| Err("no such module".into())), [format!("{words}: no such module")]);
        assert_eq!(offered.get(), 1, "a card is offered only when its driver could be loaded");
        let refused = Kernel { load: &|_| Ok(()), offer: &|_| Err("drivers_probe: no".into()), ..NONE };
        assert_eq!(forget(&bus.0, list, refused).reasons, [format!("{words}: drivers_probe: no")]);
        let driver = |kind: &str| {
            assert_eq!(kind, "pci:v00008086d0000159B");
            let from = bus.0.with_file_name("drivers/ahci/module");
            fs::create_dir_all(&from).expect("a driver");
            fs::write(from.join("initstate"), "live\n").expect("a module");
            symlink(from.parent().expect("a driver"), disk.join("driver")).map_err(|error| error.to_string())
        };
        let done = forget(&bus.0, list, Kernel { load: &driver, ..NONE });
        assert_eq!(done.reasons, [""; 0]);
        assert_eq!(done.said, ["card 0000:00:1f.2 (8086:159b) offers no reset: it has its driver now, ahci"]);
    }

    /// A card without a reset, with the driver's folder as it is when the module is there and has no card.
    fn waiting(bus: &Bus, at: &str, driver: &str) -> (PathBuf, PathBuf) {
        let card = bus.card(at, "0x108000", None, 3);
        fs::write(card.join("modalias"), "pci:v00001022d00001649\n").expect("modalias");
        let from = bus.0.with_file_name("drivers").join(driver);
        fs::create_dir_all(from.join("module")).expect("a driver");
        fs::write(from.join("module/initstate"), "live\n").expect("a module");
        (card.join("driver"), from)
    }

    /// The first program loads KVM while no driver may have a card, and KVM for AMD brings the driver of the security
    /// processor along. Loading it again then does nothing: the kernel has to be asked to look for a driver once more.
    #[test]
    fn a_driver_that_was_loaded_while_none_could_have_a_card_is_offered_its_card() {
        let bus = Bus::new();
        let (link, from) = waiting(&bus, "0000:00:1f.2", "ahci");
        let list = "0000:00:1f.2 8086:159b ahci held\n";
        let offer = |at: &str| {
            assert_eq!(at, "0000:00:1f.2");
            symlink(&from, &link).map_err(|error| error.to_string())
        };
        let done = forget(&bus.0, list, Kernel { load: &|_| Ok(()), offer: &offer, ..NONE });
        assert_eq!(done.reasons, [""; 0]);
        assert_eq!(done.said, ["card 0000:00:1f.2 (8086:159b) offers no reset: it has its driver now, ahci"]);
    }

    /// The driver of the security processor keeps its card also when that did not let go of the dead Linux' ring. Then only
    /// the kernel's log says that it did.
    #[test]
    fn a_driver_that_keeps_its_card_after_a_failure_proves_nothing() {
        let good = "5,812,1234567,-;ccp 0000:07:00.2: tee enabled\n SUBSYSTEM=pci\n DEVICE=+pci:0000:07:00.2\n";
        let busy = "6,811,1234560,-;ccp 0000:07:00.2: tee: ring init command failed with busy status, retrying\n";
        let why = "card 0000:07:00.2 (8086:159b) has its driver, ccp, and the kernel's log does not say of it \"tee enabled\"";
        let cases: [(&[&str], bool); 7] = [
            (&[good], true),
            (&[busy, good], true),
            (&[], false),
            (&[busy, "5,813,1234568,-;ccp 0000:07:00.2: tee initialization failed\n"], false),
            // Another card, a line that only names it, and one that a program wrote.
            (&["5,812,1234567,-;ccp 0000:08:00.2: tee enabled\n"], false),
            (&["5,812,1234567,-;somebody says: ccp 0000:07:00.2: tee enabled\n"], false),
            (&["13,812,1234567,-;ccp 0000:07:00.2: tee enabled\n"], false),
        ];
        for (records, fine) in cases {
            let bus = Bus::new();
            let (link, from) = waiting(&bus, "0000:07:00.2", "ccp");
            let list = "0000:07:00.2 8086:159b ccp held\n";
            let log = || Ok(records.iter().map(|record| (*record).to_owned()).collect());
            let offer = |_: &str| symlink(&from, &link).map_err(|error| error.to_string());
            let kernel = Kernel { load: &|_| Ok(()), offer: &offer, log: &log };
            // The second time the card has its driver from the start, and that proves no more than before.
            for time in ["the first time", "once more"] {
                let done = forget(&bus.0, list, kernel);
                let want: &[&str] = if fine { &[] } else { &[why] };
                assert_eq!(done.reasons, want, "{records:?}, {time}");
                assert_eq!(done.said.len(), usize::from(fine && time == "the first time"), "{:?}", done.said);
            }
            let unread = forget(&bus.0, list, Kernel { log: &|| Err("/dev/kmsg: no".into()), ..kernel });
            assert_eq!(unread.reasons, [format!("{why}: /dev/kmsg: no")]);
        }
    }

    #[test]
    fn a_card_that_was_asked_for_nothing_needs_no_word_of_its_driver() {
        let bus = Bus::new();
        bus.card("0000:07:00.2", "0x108000", Some("ccp"), 3);
        assert_eq!(forget(&bus.0, "", NONE).reasons, [""; 0]);
    }

    /// The graphics of a processor share their place on the bus with other parts of it. The kernel offers a reset for them,
    /// since it saw them before the others, and then refuses it (drivers/pci/pci.c, pci_parent_bus_reset).
    #[test]
    fn a_picture_that_cannot_be_reset_stays_without_a_driver() {
        for (reset, why) in
            [(true, "cannot be reset: No space left on device (os error 28)"), (false, "offers no reset")]
        {
            let bus = Bus::new();
            let picture = bus.card("0000:07:00.0", "0x030000", None, 3);
            fs::write(picture.join("driver_override"), "(null)\n").expect("the kernel's file for it");
            if reset {
                symlink("/dev/full", picture.join("reset")).expect("a reset that fails");
            }
            let list = "0000:07:00.0 8086:159b amdgpu free\n";
            assert_eq!(left_off(&bus.0), [""; 0]);
            let done = forget(&bus.0, list, NONE);
            assert_eq!(done.reasons, [""; 0]);
            let says = format!(
                "card 0000:07:00.0 (8086:159b) {why}: it only shows a picture, so it stays off the bus and without a \
                 driver until the server is restarted"
            );
            assert_eq!(done.said, [says]);
            // As the kernel gives it back.
            assert_eq!(fs::read_to_string(picture.join("driver_override")).expect("a name"), NOBODY);
            fs::write(picture.join("driver_override"), format!("{NOBODY}\n")).expect("the kernel's file for it");
            let words = left_off(&bus.0);
            assert!(
                matches!(&words[..], [one] if one.contains("no picture") && one.contains("0000:07:00.0")),
                "{words:?}"
            );
            // One that a driver could still take, or that is on the bus, is no such card.
            fs::remove_file(picture.join("driver_override")).expect("away");
            fs::create_dir(picture.join("driver_override")).expect("nothing to write into");
            let kept = forget(&bus.0, list, NONE).reasons;
            assert!(
                matches!(&kept[..], [one] if one.starts_with(&format!("card 0000:07:00.0 (8086:159b) {why}, and a driver"))),
                "{kept:?}"
            );
        }
    }

    #[test]
    fn a_card_whose_reset_fails_is_named() {
        let bus = Bus::new();
        let card = bus.card("0000:01:00.0", "0x020000", None, 3);
        symlink("/dev/full", card.join("reset")).expect("a reset that fails");
        let reasons = forget(&bus.0, "0000:01:00.0 8086:159b ice free\n", NONE).reasons;
        assert_eq!(reasons, ["card 0000:01:00.0 (8086:159b) cannot be reset: No space left on device (os error 28)"]);
    }

    #[test]
    fn what_is_not_on_the_list_is_a_reason() {
        let bus = Bus::new();
        bus.card("0000:03:00.0", "0x010802", None, 7);
        for list in ["", "0000:03:00.0 1af4:1041 virtio-pci free\n"] {
            let done = quiet(&bus.0, list);
            assert_eq!(done.reasons.len(), 1, "{done:?}");
            assert!(done.reasons[0].contains("0000:03:00.0 (8086:159b) may write into memory and is not on the list"));
            // It was taken off the bus all the same, so it has to be put back for the next pass.
            let config = OpenOptions::new().write(true).open(bus.0.join("0000:03:00.0/config")).expect("config");
            config.write_all_at(&[7], 4).expect("write");
        }
        let done = quiet(&bus.0, "0000:03:00.0 8086:159b nvme free\n0000:09:00.0 8086:10fb ixgbe held\n");
        assert_eq!(done.reasons.len(), 1);
        assert!(done.reasons[0].contains("0000:09:00.0 (8086:10fb, ixgbe) does not answer any more"));
        assert_eq!(quiet(&bus.0, "nonsense\n").reasons.len(), 1);
        assert!(quiet(&bus.0, "0000:03:00.0 8086:159b nvme\n").reasons[0].contains("a line that is none"));
        assert_eq!(quiet(&bus.0.join("none"), "").reasons.len(), 1);
    }

    #[test]
    fn a_card_that_is_not_on_the_list_goes_on_only_when_its_driver_shows_that_it_stopped() {
        // It was taken away before the list was made, or something else stood at its address then.
        for list in ["", "0000:00:14.0 8086:a36d ice free\n"] {
            for (driver, shows) in
                [("ehci-pci", true), ("ohci-pci", true), ("uhci_hcd", false), ("virtio-pci", false), ("xhci_hcd", true)]
            {
                let bus = Bus::new();
                bus.card("0000:00:14.0", "0x0c0330", Some(driver), 7);
                let done = quiet(&bus.0, list);
                let not_listed =
                    "card 0000:00:14.0 (8086:159b) may write into memory and is not on the list of the loader";
                assert_eq!(done.reasons, if shows { vec![] } else { vec![not_listed] }, "{driver}, {list}");
                let said = format!("0000:00:14.0 reset by {driver}, a part of this kernel, the loader did not see it");
                assert_eq!(done.said, [said], "{list}");
            }
            // Any other driver proves nothing.
            let bus = Bus::new();
            bus.card("0000:00:14.0", "0x010180", Some("ata_piix"), 7);
            let done = quiet(&bus.0, list);
            assert_eq!(done.reasons.len(), 2, "{done:?}");
            assert!(done.reasons[0].ends_with("is not on the list of the loader"), "{done:?}");
        }
    }
}
