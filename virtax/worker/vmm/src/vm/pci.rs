use std::sync::{Arc, Mutex};

use super::bus::{Device, Shared, lock, read_le, write_le};
use super::virtio::{Ending, Label, Rejoin};
use crate::keep::KeptWord;
use crate::keep::access::Answers;
use crate::proto::{kept, saved};

pub const CONFIG_SIZE: usize = 4096;
pub const SLOTS: usize = 32;
pub const COMMAND: usize = 0x04;
pub const COMMAND_MEMORY: u16 = 1 << 1;
pub const STATUS_CAPABILITIES: u16 = 1 << 4;
pub const BAR0: usize = 0x10;
pub const CAPABILITIES: usize = 0x34;
pub const INTERRUPT_LINE: usize = 0x3c;
pub const CAPABILITY_MSIX: u8 = 0x11;
pub const CAPABILITY_EXPRESS: u8 = 0x10;
pub const CAPABILITY_VENDOR: u8 = 0x09;

pub trait Function: Send {
    fn label(&self) -> &Label;
    fn stale(&self) -> bool {
        false
    }
    fn config_read(&mut self, offset: usize, data: &mut [u8]);
    fn config_write(&mut self, offset: usize, data: &[u8]);
    fn bar(&self) -> Option<(u64, u64)>;
    fn bar_read(&mut self, offset: u64, data: &mut [u8]);
    fn bar_write(&mut self, offset: u64, data: &[u8]);
    /// What a write to the function left to end once the PCI root's lock is
    /// let go: the threads of a device it reset, joined.
    fn ending(&mut self) -> Ending {
        Ending::default()
    }
    fn quiesce(&mut self) -> anyhow::Result<()>;
    fn thaw(&mut self);
    fn save(&mut self) -> anyhow::Result<saved::Device>;
    /// What [`Function::save`] gives, of a function that goes on: with no
    /// queue's position. `None` when it cannot be told so.
    fn describe(&self) -> Option<saved::Device> {
        None
    }
    /// The function is kept, on the file system `beside`. What its driver
    /// starts from now on waits for [`Function::start_due`], so that it is
    /// written down before anything serves it.
    fn keep(&mut self, _beside: u64) {}
    /// The function will be kept, on the file system `beside`, from before the
    /// machine runs on; until then nothing of it is written down. What it goes
    /// on from is chosen for that already now, as a state starts its queues.
    fn will_keep(&mut self, _beside: u64) {}
    /// Has what serves the function take what it goes on from, if it runs as
    /// soon as it is set as `was`. This is before any function goes on from a
    /// state.
    fn hand_over(&mut self, _was: &saved::Device) -> anyhow::Result<()> {
        Ok(())
    }
    /// What is kept of a disk beside [`Function::describe`].
    fn disk(&self) -> Option<kept::Disk> {
        None
    }
    /// The function comes back as `was`: what serves it may come later.
    fn recall(&mut self, _was: &saved::Device, _disk: &kept::Disk) -> anyhow::Result<()> {
        Ok(())
    }
    /// Whether what serves the function was not there yet since it came back.
    fn away(&self) -> bool {
        false
    }
    /// Why what serves the function says that it must not be used here any
    /// more, if it does.
    fn refused(&self) -> Option<String> {
        None
    }
    fn rejoiner(&self) -> Option<Rejoin> {
        None
    }
    /// Learns what is to be written down before what the driver started is
    /// started: where a disk's requests in flight will stand. Whether there
    /// is something to start.
    fn before_start(&mut self) -> bool {
        false
    }
    /// The same for what the driver started while nothing served it, before
    /// it is repaired or thawed.
    fn before_repair(&mut self) -> bool {
        false
    }
    /// What the function says of itself is written down.
    fn written(&mut self) {}
    /// Whether the function did not start because it would go on from
    /// something that is not written down yet.
    fn unwritten(&self) -> bool {
        false
    }
    /// Starts what the driver started since.
    fn start_due(&mut self) {}
    /// What the driver started was put off too often: it is not started, and
    /// the driver is told so.
    fn give_up(&mut self) {}
    fn restore(&mut self, device: &saved::Device) -> anyhow::Result<()>;
    /// The state that comes finds the function at work, perhaps: it stands
    /// still in it until it is thawed.
    fn stand(&mut self) {}
    /// The function is put in `slot`, which may not be the one it was made
    /// in: what it is known by there (its messages' device) follows it.
    fn relocate(&mut self, _slot: usize) {}
    fn config_changed(&mut self) {}
    /// Joins what was made without its backend to that backend.
    fn join(&mut self) -> anyhow::Result<()> {
        Ok(())
    }
    /// How many queues the function has.
    fn queues(&self) -> usize {
        0
    }
    /// Whether what serves the function was lost and could not be had back.
    fn lost(&self) -> bool {
        false
    }
    /// What serves the function is lost until it can be had back.
    fn lose(&mut self) {}
    /// What the function is, by its kind and name, when the machine left it
    /// needing a reset: it cannot run until the machine resets it.
    fn reset(&self) -> Option<String> {
        None
    }
    /// Sets the function going again after the link to what serves it broke.
    fn repair(&mut self) {}
    /// Tells the driver once of what the function's queues hold.
    fn announce(&self) {}
}

pub struct Config {
    bytes: Box<[u8; CONFIG_SIZE]>,
    writable: Box<[u8; CONFIG_SIZE]>,
    next: usize,
    last: Option<usize>,
}

pub struct Identity {
    pub vendor: u16,
    pub device: u16,
    pub revision: u8,
    pub class: u32,
    pub subsystem_vendor: u16,
    pub subsystem: u16,
}

impl Config {
    pub fn new(identity: &Identity) -> Self {
        let mut config = Self {
            bytes: Box::new([0; CONFIG_SIZE]),
            writable: Box::new([0; CONFIG_SIZE]),
            next: 0x40,
            last: None,
        };
        config.set16(0x00, identity.vendor);
        config.set16(0x02, identity.device);
        config.set32(0x08, (identity.class << 8) | u32::from(identity.revision));
        config.set16(0x2c, identity.subsystem_vendor);
        config.set16(0x2e, identity.subsystem);
        config.set16(0x06, STATUS_CAPABILITIES);
        config.writable(COMMAND, &0x0406u16.to_le_bytes());
        config.writable(INTERRUPT_LINE, &[0xff]);
        config
    }

    pub fn set8(&mut self, offset: usize, value: u8) {
        self.bytes[offset] = value;
    }

    pub fn set16(&mut self, offset: usize, value: u16) {
        self.bytes[offset..offset + 2].copy_from_slice(&value.to_le_bytes());
    }

    pub fn set32(&mut self, offset: usize, value: u32) {
        self.bytes[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
    }

    pub fn get16(&self, offset: usize) -> u16 {
        u16::from_le_bytes([self.bytes[offset], self.bytes[offset + 1]])
    }

    pub fn get32(&self, offset: usize) -> u32 {
        let mut bytes = [0; 4];
        bytes.copy_from_slice(&self.bytes[offset..offset + 4]);
        u32::from_le_bytes(bytes)
    }

    pub fn writable(&mut self, offset: usize, mask: &[u8]) {
        self.writable[offset..offset + mask.len()].copy_from_slice(mask);
    }

    pub fn capability(&mut self, id: u8, body: &[u8]) -> usize {
        let at = self.next;
        self.bytes[at] = id;
        self.bytes[at + 2..at + 2 + body.len()].copy_from_slice(body);
        match self.last {
            Some(last) => self.bytes[last + 1] = at as u8,
            None => self.bytes[CAPABILITIES] = at as u8,
        }
        self.last = Some(at);
        self.next = (at + 2 + body.len()).next_multiple_of(4);
        at
    }

    pub fn bytes(&self) -> &[u8] {
        &self.bytes[..]
    }

    pub fn restore(&mut self, bytes: &[u8]) -> anyhow::Result<()> {
        anyhow::ensure!(
            bytes.len() == CONFIG_SIZE,
            "a saved PCI configuration has {} bytes, not {CONFIG_SIZE}",
            bytes.len()
        );
        self.bytes.copy_from_slice(bytes);
        Ok(())
    }

    pub fn read(&self, offset: usize, data: &mut [u8]) {
        match self.bytes.get(offset..offset + data.len()) {
            Some(bytes) => data.copy_from_slice(bytes),
            None => data.fill(0xff),
        }
    }

    pub fn write(&mut self, offset: usize, data: &[u8]) {
        for (index, byte) in data.iter().enumerate() {
            let at = offset + index;
            if at < CONFIG_SIZE {
                let mask = self.writable[at];
                self.bytes[at] = (self.bytes[at] & !mask) | (byte & mask);
            }
        }
    }
}

/// The bit of `slot` in a word of one bit per slot.
pub fn slot_bit(slot: usize) -> u32 {
    u32::try_from(slot)
        .ok()
        .and_then(|slot| 1u32.checked_shl(slot))
        .unwrap_or(0)
}

pub struct Root {
    functions: Vec<Option<Box<dyn Function>>>,
    host: Option<Config>,
    address: u32,
    /// The slots whose device was taken away before the machine let go of
    /// it, one bit each: its driver may still reach the slot's window, and
    /// its eject comes late. No device goes there until it does, and that
    /// eject takes nothing away.
    owed: u32,
    kept: Option<Mirror>,
}

/// What is written of the functions, and the record it is written to.
struct Mirror {
    answers: Answers,
    address: KeptWord,
    /// The file system it is written to.
    beside: u64,
    state: kept::Devices,
}

impl Mirror {
    fn write(&mut self) {
        self.answers.changed(&self.state, None);
    }
}

impl Default for Root {
    fn default() -> Self {
        Self::new()
    }
}

impl Root {
    pub fn new() -> Self {
        Self {
            functions: (0..SLOTS).map(|_| None).collect(),
            host: None,
            address: 0,
            owed: 0,
            kept: None,
        }
    }

    /// Before a state is set in a machine that is to be kept `beside`.
    pub fn will_keep(&mut self, beside: u64) {
        self.functions()
            .for_each(|function| function.will_keep(beside));
    }

    /// Writes what the functions are to `answers`, and each change of them
    /// from now on before the machine sees it; the names of the functions
    /// that cannot be told so.
    pub fn keep(&mut self, answers: Answers, address: KeptWord, beside: u64) -> Vec<String> {
        address.set(self.address);
        let mut untold = Vec::new();
        for function in self.functions() {
            function.keep(beside);
            if function.describe().is_none() {
                untold.push(function.label().shown());
            }
        }
        self.kept = Some(Mirror {
            answers,
            address,
            beside,
            state: kept::Devices {
                owed: self.owed(),
                ..Default::default()
            },
        });
        for slot in 1..SLOTS {
            self.describe(slot);
        }
        if let Some(kept) = &mut self.kept {
            kept.write();
        }
        for function in self.functions() {
            function.written();
        }
        untold
    }

    pub fn is_kept(&self) -> bool {
        self.kept.is_some()
    }

    /// The slots whose function no driver has taken yet.
    pub fn unseen(&self) -> Vec<usize> {
        (1..SLOTS)
            .filter(|slot| {
                self.functions[*slot]
                    .as_ref()
                    .and_then(|function| function.describe())
                    .is_some_and(|device| {
                        device
                            .transport
                            .is_none_or(|transport| transport.status == 0)
                    })
            })
            .collect()
    }

    /// Takes the function in `slot` as it is now into what is written;
    /// whether that changed.
    fn describe(&mut self, slot: usize) -> bool {
        let Some(kept) = &mut self.kept else {
            return false;
        };
        let function = self.functions[slot].as_ref();
        let disk = function
            .and_then(|function| function.disk())
            .map(|disk| kept::Disk {
                slot: slot as u32,
                ..disk
            });
        let disks = &mut kept.state.disks;
        let at = disks.iter().position(|disk| disk.slot as usize == slot);
        let disk_changed = at.map(|at| &disks[at]) != disk.as_ref();
        if disk_changed {
            at.map(|at| disks.remove(at));
            disks.extend(disk);
            let whole = disks.iter().all(|disk| disk.lack.is_empty());
            crate::keep::since(whole, &mut kept.state.since);
        }
        let now = function
            .and_then(|function| function.describe())
            .map(|device| saved::Device {
                slot: slot as u32,
                ..device
            });
        let devices = &mut kept.state.devices;
        let at = devices.partition_point(|device| (device.slot as usize) < slot);
        let known = devices
            .get(at)
            .is_some_and(|device| device.slot as usize == slot);
        match (known, now) {
            (true, Some(now)) if devices[at] == now => return disk_changed,
            (true, Some(now)) => devices[at] = now,
            (true, None) => drop(devices.remove(at)),
            (false, Some(now)) => devices.insert(at, now),
            (false, None) => return disk_changed,
        }
        true
    }

    /// The functions come back as `kept` says: what serves a disk may come
    /// later.
    pub fn recall(&mut self, kept: &kept::Devices) -> anyhow::Result<()> {
        for was in &kept.devices {
            let disk = kept.disks.iter().find(|disk| disk.slot == was.slot);
            if let Some(disk) = disk
                && let Some(slot) = self.slot_of(was.kind(), &was.name)
                && let Some(Some(function)) = self.functions.get_mut(slot)
            {
                function.recall(was, disk)?;
            }
        }
        Ok(())
    }

    /// Why one of the functions must not be used here any more, if one is
    /// so.
    pub fn refused(&self) -> Option<String> {
        self.functions
            .iter()
            .flatten()
            .find_map(|function| function.refused())
    }

    /// Lets nothing more of the machine out: its nets and its vsock stop,
    /// for good.
    pub fn cut_off(&mut self) {
        let outside = [saved::Kind::Net, saved::Kind::Vsock];
        for function in self.functions() {
            if outside.contains(&function.label().kind)
                && let Err(error) = function.quiesce()
            {
                tracing::error!(error = format!("{error:#}"), device = %function.label().name, "a device cannot be stopped before its machine ends");
            }
        }
    }

    /// The functions that came back and whose server is not there yet, each
    /// with what joins it.
    pub fn away(&mut self) -> Vec<(Label, Option<Rejoin>)> {
        self.functions()
            .filter(|function| function.away())
            .map(|function| (function.label().clone(), function.rejoiner()))
            .collect()
    }

    pub fn away_at(&self, slot: usize) -> bool {
        matches!(self.functions.get(slot), Some(Some(function)) if function.away())
    }

    /// Writes the function in `slot` down, if it changed.
    fn mirror(&mut self, slot: usize) {
        let changed = self.describe(slot);
        let Some(kept) = &mut self.kept else {
            return;
        };
        if changed {
            kept.write();
        }
        if let Some(Some(function)) = self.functions.get_mut(slot) {
            function.written();
        }
    }

    /// Has the function in `slot` start what stands still. When it is not
    /// started because what it would go on from is new, it is tried again
    /// with that written down. It can be new twice: that a disk has no table
    /// of its requests, as its storage server gave none, and then the next
    /// one's.
    fn start_again(&mut self, slot: usize, start: fn(&mut dyn Function)) {
        for _ in 0..3 {
            let Some(Some(function)) = self.functions.get_mut(slot) else {
                return;
            };
            start(&mut **function);
            let unwritten = function.unwritten();
            self.mirror(slot);
            if !unwritten {
                return;
            }
        }
        if let Some(Some(function)) = self.functions.get_mut(slot) {
            function.give_up();
        }
        self.mirror(slot);
    }

    /// Writes the function in `slot` down after the machine wrote to it, and
    /// starts it then, if the machine started it.
    fn written(&mut self, slot: usize) {
        if self.kept.is_none() {
            return;
        }
        self.mirror(slot);
        let due = |function: &mut Box<dyn Function>| function.before_start();
        if self.functions[slot].as_mut().is_some_and(due) {
            self.mirror(slot);
            self.start_again(slot, |function| function.start_due());
        }
    }

    /// Writes down which slots the machine owes an eject, with what else
    /// changed.
    fn mirror_owed(&mut self, slot: usize) {
        self.describe(slot);
        let owed = self.owed();
        if let Some(kept) = &mut self.kept {
            kept.state.owed = owed;
            kept.write();
        }
    }

    pub fn with_host_bridge(identity: &Identity) -> Self {
        let mut host = Config::new(identity);
        host.set16(0x06, 0);
        Self {
            host: Some(host),
            ..Self::new()
        }
    }

    pub fn free(&self) -> Option<usize> {
        (1..SLOTS).find(|slot| self.open(*slot))
    }

    pub fn free_but(&self, not: usize) -> Option<usize> {
        (1..SLOTS).find(|slot| *slot != not && self.open(*slot))
    }

    fn open(&self, slot: usize) -> bool {
        self.functions[slot].is_none() && self.owed & slot_bit(slot) == 0
    }

    /// Takes away the device in `slot` though the machine has not let go of
    /// it: the slot stays empty until the machine ejects it.
    pub fn take_away(&mut self, slot: usize) -> Option<Box<dyn Function>> {
        self.owed |= slot_bit(slot);
        tracing::warn!(
            slot,
            owed = self.owed.count_ones(),
            "a device is taken away before the machine let go of it: its slot takes no device until the machine ejects it"
        );
        let taken = self.functions.get_mut(slot).and_then(Option::take);
        self.mirror_owed(slot);
        taken
    }

    /// The slots whose eject the machine owes, for its saved state.
    pub fn owed(&self) -> Vec<u32> {
        (0..SLOTS)
            .filter(|slot| self.owed & slot_bit(*slot) != 0)
            .filter_map(|slot| u32::try_from(slot).ok())
            .collect()
    }

    /// Why no device can be put in the machine: no slot is free, some of
    /// them waiting for the machine to let go.
    pub fn no_free_slot(&self) -> String {
        match self.owed.count_ones() {
            0 => String::from("the machine has no free PCI slot"),
            1 => String::from(
                "the machine has no free PCI slot: 1 slot waits for the machine to let go of a device",
            ),
            owed => format!(
                "the machine has no free PCI slot: {owed} slots wait for the machine to let go of devices"
            ),
        }
    }

    /// The machine ejected the device in `slot`: it is taken away, unless it
    /// was taken away already, when only the slot is free again.
    pub fn ejected(&mut self, slot: usize) -> Option<Box<dyn Function>> {
        match self.owed & slot_bit(slot) {
            0 => self.remove(slot),
            _ => {
                self.owed &= !slot_bit(slot);
                self.mirror_owed(slot);
                tracing::info!(
                    slot,
                    "the machine let go late of a device taken away: its slot is free again"
                );
                None
            }
        }
    }

    pub fn place(&mut self, slot: usize, function: Box<dyn Function>) -> bool {
        match self.functions.get_mut(slot) {
            Some(place @ None) if slot > 0 => {
                let function = place.insert(function);
                if let Some(kept) = &self.kept {
                    function.keep(kept.beside);
                    self.mirror(slot);
                }
                true
            }
            _ => false,
        }
    }

    pub fn remove(&mut self, slot: usize) -> Option<Box<dyn Function>> {
        let removed = self.functions.get_mut(slot).and_then(Option::take);
        if removed.is_some() {
            self.mirror(slot);
        }
        removed
    }

    pub fn slot_of(&self, kind: saved::Kind, name: &str) -> Option<usize> {
        self.functions.iter().position(|function| {
            function.as_ref().is_some_and(|function| {
                function.label().kind == kind && function.label().name == name
            })
        })
    }

    pub fn stale(&self) -> Vec<(usize, Label)> {
        self.functions
            .iter()
            .enumerate()
            .filter_map(|(slot, function)| {
                let function = function.as_ref()?;
                function.stale().then(|| (slot, function.label().clone()))
            })
            .collect()
    }

    pub fn config_changed(&mut self, slot: usize) {
        if let Some(Some(function)) = self.functions.get_mut(slot) {
            function.config_changed();
            self.mirror(slot);
        }
    }

    /// What writes to the functions left to end once this root's lock is
    /// let go.
    pub fn ending(&mut self) -> Ending {
        self.functions()
            .fold(Ending::default(), |ending, function| {
                ending.and(function.ending())
            })
    }

    pub fn functions(&mut self) -> impl Iterator<Item = &mut Box<dyn Function>> {
        self.functions.iter_mut().flatten()
    }

    pub fn address(&self) -> u32 {
        self.address
    }

    pub fn set_address(&mut self, address: u32) {
        self.address = address;
    }

    /// Joins every function made without its backend to that backend, all
    /// of them at once.
    pub fn join(&mut self) -> anyhow::Result<()> {
        let functions: Vec<&mut Box<dyn Function>> = self.functions().collect();
        std::thread::scope(|scope| {
            let joining: Vec<_> = functions
                .into_iter()
                .map(|function| scope.spawn(move || function.join()))
                .collect();
            joining.into_iter().try_for_each(|joined| {
                joined
                    .join()
                    .map_err(|_| anyhow::anyhow!("joining a device panicked"))?
            })
        })
    }

    /// The names of the functions whose backends were lost and could not be
    /// had back.
    pub fn lost(&self) -> Vec<String> {
        self.functions
            .iter()
            .flatten()
            .filter(|function| function.lost())
            .map(|function| function.label().name.clone())
            .collect()
    }

    /// The functions the machine left needing a reset, each by its kind and
    /// name.
    pub fn reset(&self) -> Vec<String> {
        self.functions
            .iter()
            .flatten()
            .filter_map(|function| function.reset())
            .collect()
    }

    /// Has every driver read its function's configuration again: the vmm
    /// before may have changed one, and ended before it said so.
    pub fn configured_again(&mut self) {
        for function in self.functions() {
            function.config_changed();
        }
    }

    /// Tells every function's driver once of what its queues hold.
    pub fn announce(&self) {
        for function in self.functions.iter().flatten() {
            function.announce();
        }
    }

    /// Tries again each function whose backend was lost.
    pub fn repair_lost(&mut self) {
        self.before_repairs();
        for slot in 1..SLOTS {
            if self.lost_at(slot) {
                self.start_again(slot, |function| function.repair());
            }
        }
        self.mirror_all();
    }

    fn before_repairs(&mut self) {
        for slot in 1..SLOTS {
            self.before_repair(slot);
        }
    }

    fn before_repair(&mut self, slot: usize) {
        if let Some(Some(function)) = self.functions.get_mut(slot)
            && function.before_repair()
        {
            self.mirror(slot);
        }
    }

    /// Writes every function down that changed.
    fn mirror_all(&mut self) {
        for slot in 1..SLOTS {
            self.mirror(slot);
        }
    }

    /// What serves the function in `slot` is lost until it can be had back:
    /// a resume meanwhile tries it and, failing, refuses.
    pub fn lose(&mut self, slot: usize) {
        if let Some(Some(function)) = self.functions.get_mut(slot) {
            function.lose();
        }
    }

    /// Whether what serves the function in `slot` is lost.
    pub fn lost_at(&self, slot: usize) -> bool {
        matches!(self.functions.get(slot), Some(Some(function)) if function.lost())
    }

    /// Sets the function in `slot` going again after its link broke, and
    /// answers whether it is lost still.
    pub fn repair(&mut self, slot: usize) -> bool {
        self.before_repair(slot);
        self.start_again(slot, |function| function.repair());
        self.lost_at(slot)
    }

    /// The name and queue count of each function of `kind`.
    pub fn queues_of(&self, kind: saved::Kind) -> Vec<(String, usize)> {
        let mut found: Vec<(String, usize)> = self
            .functions
            .iter()
            .flatten()
            .filter(|function| function.label().kind == kind)
            .map(|function| (function.label().name.clone(), function.queues()))
            .collect();
        found.sort();
        found
    }

    pub fn quiesce(&mut self) -> anyhow::Result<()> {
        self.functions().try_for_each(|function| function.quiesce())
    }

    /// See [`Function::stand`].
    pub fn stand(&mut self) {
        self.functions().for_each(|function| function.stand());
    }

    pub fn thaw(&mut self) {
        self.before_repairs();
        for slot in 1..SLOTS {
            self.start_again(slot, |function| function.thaw());
        }
    }

    pub fn save(&mut self) -> anyhow::Result<Vec<saved::Device>> {
        self.save_timed(&mut Vec::new())
    }

    /// Saves every device, quieting it first, and adds what each took to
    /// `steps`, under the device's name.
    pub fn save_timed(
        &mut self,
        steps: &mut Vec<(String, u128)>,
    ) -> anyhow::Result<Vec<saved::Device>> {
        let started = std::time::Instant::now();
        let quiesced: Vec<(String, anyhow::Result<()>, u128)> = std::thread::scope(|scope| {
            let quiescing: Vec<_> = self
                .functions()
                .map(|function| {
                    scope.spawn(move || {
                        let started = std::time::Instant::now();
                        let quiet = function.quiesce();
                        (
                            function.label().name.clone(),
                            quiet,
                            started.elapsed().as_micros(),
                        )
                    })
                })
                .collect();
            quiescing
                .into_iter()
                .map(|quiescing| {
                    quiescing.join().unwrap_or_else(|_| {
                        (
                            String::from("device"),
                            Err(anyhow::anyhow!("quieting a device panicked")),
                            0,
                        )
                    })
                })
                .collect()
        });
        for (name, quiet, us) in quiesced {
            quiet.map_err(|error| error.context(format!("device {name} cannot be quieted")))?;
            steps.push((name, us));
        }
        steps.push((String::from("quiesce"), started.elapsed().as_micros()));
        let started = std::time::Instant::now();
        let saved = self
            .functions
            .iter_mut()
            .enumerate()
            .filter_map(|(slot, function)| Some((slot, function.as_mut()?)))
            .map(|(slot, function)| {
                let mut saved = function.save()?;
                saved.slot = u32::try_from(slot)?;
                Ok(saved)
            })
            .collect::<anyhow::Result<Vec<_>>>()?;
        steps.push((String::from("save"), started.elapsed().as_micros()));
        Ok(saved)
    }

    /// Restores the devices of a saved state, and the slots whose eject the
    /// machine owes in it, where no device of it may be.
    pub fn restore_owing(&mut self, devices: &[saved::Device], owed: &[u32]) -> anyhow::Result<()> {
        let mut bits = 0;
        for slot in owed {
            let slot = usize::try_from(*slot)?;
            anyhow::ensure!(
                (1..SLOTS).contains(&slot),
                "the state owes slot {slot}, which is out of range"
            );
            bits |= slot_bit(slot);
        }
        if let Some(device) = devices
            .iter()
            .find(|device| bits & slot_bit(device.slot as usize) != 0 && device.slot != 0)
        {
            anyhow::bail!(
                "the state puts {} in slot {}, whose eject the machine owes",
                device.name,
                device.slot
            );
        }
        self.restore(devices)?;
        self.owed = bits;
        Ok(())
    }

    pub fn restore(&mut self, devices: &[saved::Device]) -> anyhow::Result<()> {
        let count = self.functions().count();
        anyhow::ensure!(
            devices.len() == count,
            "the state has {} devices where the machine has {count}",
            devices.len()
        );
        // A queue that runs carries out what the machine left in it, and that
        // is not taken back when the next device cannot go on.
        for function in self.functions() {
            let label = function.label();
            let is =
                |device: &&saved::Device| device.kind() == label.kind && device.name == label.name;
            if let Some(device) = devices.iter().find(is) {
                function.hand_over(device)?;
            }
        }
        if devices.iter().all(|device| device.slot == 0) {
            return self
                .functions()
                .zip(devices)
                .try_for_each(|(function, device)| function.restore(device));
        }
        let mut taken: Vec<Box<dyn Function>> =
            self.functions.iter_mut().filter_map(Option::take).collect();
        for device in devices {
            let name = &device.name;
            let at = taken
                .iter()
                .position(|function| {
                    function.label().kind == device.kind() && &function.label().name == name
                })
                .ok_or_else(|| {
                    anyhow::anyhow!("the state has the device {name}, which the machine lacks")
                })?;
            let mut function = taken.swap_remove(at);
            let slot = usize::try_from(device.slot)?;
            function.relocate(slot);
            function.restore(device)?;
            anyhow::ensure!(
                self.place(slot, function),
                "the state puts {name} in slot {slot}, which is taken or out of range"
            );
        }
        Ok(())
    }

    fn function(&mut self, bus: u64, slot: u64, number: u64) -> Option<&mut Box<dyn Function>> {
        if bus != 0 || number != 0 {
            return None;
        }
        self.functions
            .get_mut(usize::try_from(slot).ok()?)
            .and_then(Option::as_mut)
    }

    fn config_read(&mut self, bus: u64, slot: u64, number: u64, offset: usize, data: &mut [u8]) {
        if let (0, 0, 0, Some(host)) = (bus, slot, number, &self.host) {
            return host.read(offset, data);
        }
        match self.function(bus, slot, number) {
            Some(function) => function.config_read(offset, data),
            None => data.fill(0xff),
        }
    }

    fn config_write(&mut self, bus: u64, slot: u64, number: u64, offset: usize, data: &[u8]) {
        if let (0, 0, 0, Some(host)) = (bus, slot, number, &mut self.host) {
            return host.write(offset, data);
        }
        if let Some(function) = self.function(bus, slot, number) {
            function.config_write(offset, data);
            self.written(slot as usize);
        }
    }

    fn at(&mut self, address: u64) -> Option<(usize, &mut Box<dyn Function>, u64)> {
        self.functions
            .iter_mut()
            .enumerate()
            .find_map(|(slot, function)| {
                let function = function.as_mut()?;
                let (base, size) = function.bar()?;
                let offset = address.checked_sub(base)?;
                (offset < size).then_some((slot, function, offset))
            })
    }
}

pub struct Ecam(pub Arc<Mutex<Root>>);

impl Device for Ecam {
    fn read(&mut self, offset: u64, data: &mut [u8]) {
        let (bus, slot, number, register) = ecam(offset);
        lock(&self.0).config_read(bus, slot, number, register, data);
    }

    fn write(&mut self, offset: u64, data: &[u8]) {
        let (bus, slot, number, register) = ecam(offset);
        let ending = {
            let mut root = lock(&self.0);
            root.config_write(bus, slot, number, register, data);
            root.ending()
        };
        ending.end();
    }
}

fn ecam(offset: u64) -> (u64, u64, u64, usize) {
    (
        offset >> 20,
        (offset >> 15) & 0x1f,
        (offset >> 12) & 0x7,
        usize::try_from(offset & 0xfff).unwrap_or(0),
    )
}

pub struct Ports(pub Arc<Mutex<Root>>);

impl Ports {
    fn target(address: u32, offset: u64) -> Option<(u64, u64, u64, usize)> {
        (address & (1 << 31) != 0 && offset >= 4).then(|| {
            let address = u64::from(address);
            (
                (address >> 16) & 0xff,
                (address >> 11) & 0x1f,
                (address >> 8) & 0x7,
                usize::try_from((address & 0xfc) + (offset - 4)).unwrap_or(0),
            )
        })
    }
}

impl Device for Ports {
    fn read(&mut self, offset: u64, data: &mut [u8]) {
        let mut root = lock(&self.0);
        if offset < 4 {
            let address = root.address.to_le_bytes();
            let start = usize::try_from(offset).unwrap_or(0);
            for (index, byte) in data.iter_mut().enumerate() {
                *byte = address.get(start + index).copied().unwrap_or(0xff);
            }
            return;
        }
        match Self::target(root.address, offset) {
            Some((bus, slot, number, register)) => {
                root.config_read(bus, slot, number, register, data);
            }
            None => data.fill(0xff),
        }
    }

    fn write(&mut self, offset: u64, data: &[u8]) {
        let ending = {
            let mut root = lock(&self.0);
            if offset < 4 {
                if offset == 0 && data.len() == 4 {
                    root.address = read_le(data) as u32;
                    if let Some(kept) = &root.kept {
                        kept.address.set(root.address);
                    }
                }
                return;
            }
            if let Some((bus, slot, number, register)) = Self::target(root.address, offset) {
                root.config_write(bus, slot, number, register, data);
            }
            root.ending()
        };
        ending.end();
    }
}

pub struct Window {
    pub root: Arc<Mutex<Root>>,
    pub base: u64,
}

impl Device for Window {
    fn read(&mut self, offset: u64, data: &mut [u8]) {
        let mut root = lock(&self.root);
        match root.at(self.base + offset) {
            Some((_, function, offset)) => function.bar_read(offset, data),
            None => write_le(data, u64::MAX),
        }
    }

    fn write(&mut self, offset: u64, data: &[u8]) {
        let ending = {
            let mut root = lock(&self.root);
            match root.at(self.base + offset) {
                Some((slot, function, offset)) => {
                    function.bar_write(offset, data);
                    let ending = function.ending();
                    root.written(slot);
                    ending
                }
                None => Ending::default(),
            }
        };
        ending.end();
    }
}

pub fn devices(root: &Arc<Mutex<Root>>) -> (Shared, Shared) {
    (
        Arc::new(Mutex::new(Ecam(root.clone()))),
        Arc::new(Mutex::new(Ports(root.clone()))),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capabilities_are_chained_from_the_pointer() {
        let mut config = Config::new(&Identity {
            vendor: 0x1af4,
            device: 0x1042,
            revision: 1,
            class: 0x018000,
            subsystem_vendor: 0x1af4,
            subsystem: 0x40,
        });
        let first = config.capability(CAPABILITY_MSIX, &[0; 10]);
        let second = config.capability(CAPABILITY_VENDOR, &[0; 14]);
        let mut byte = [0];
        config.read(CAPABILITIES, &mut byte);
        assert_eq!(usize::from(byte[0]), first);
        config.read(first + 1, &mut byte);
        assert_eq!(usize::from(byte[0]), second);
        config.read(second + 1, &mut byte);
        assert_eq!(byte[0], 0);
    }

    struct Fake {
        label: Label,
        restored: Option<u32>,
    }

    impl Fake {
        fn boxed(kind: saved::Kind, name: &str) -> Box<dyn Function> {
            Box::new(Self {
                label: Label {
                    kind,
                    name: name.to_owned(),
                },
                restored: None,
            })
        }
    }

    impl Function for Fake {
        fn label(&self) -> &Label {
            &self.label
        }
        fn config_read(&mut self, _offset: usize, data: &mut [u8]) {
            let slot = self.restored.unwrap_or(u32::MAX).to_le_bytes();
            for (byte, value) in data.iter_mut().zip(slot) {
                *byte = value;
            }
        }
        fn config_write(&mut self, _offset: usize, _data: &[u8]) {}
        fn bar(&self) -> Option<(u64, u64)> {
            None
        }
        fn bar_read(&mut self, _offset: u64, _data: &mut [u8]) {}
        fn bar_write(&mut self, _offset: u64, _data: &[u8]) {}
        fn quiesce(&mut self) -> anyhow::Result<()> {
            Ok(())
        }
        fn thaw(&mut self) {}
        fn save(&mut self) -> anyhow::Result<saved::Device> {
            Ok(saved::Device {
                kind: self.label.kind.into(),
                name: self.label.name.clone(),
                ..Default::default()
            })
        }
        fn restore(&mut self, device: &saved::Device) -> anyhow::Result<()> {
            self.restored = Some(device.slot);
            Ok(())
        }
    }

    /// A slot owed by the machine, through a save, the bytes a state is kept
    /// as, and a restore into a machine whose devices were put elsewhere: it
    /// takes no device there either, and the machine's late eject of it
    /// takes nothing away. A state without it owes nothing.
    #[test]
    fn a_slot_the_machine_owes_stays_owed_through_a_saved_state() {
        let mut root = Root::new();
        assert!(root.place(1, Fake::boxed(saved::Kind::Block, "data")));
        assert!(root.place(2, Fake::boxed(saved::Kind::Block, "root")));
        assert!(root.take_away(1).is_some());
        let state = saved::State {
            devices: root.save().unwrap(),
            owed: root.owed(),
            ..Default::default()
        };
        let state = crate::saved::decode(&crate::saved::encode(&state)).unwrap();
        assert_eq!(state.owed, [1]);

        let mut there = Root::new();
        assert!(there.place(5, Fake::boxed(saved::Kind::Block, "root")));
        there.restore_owing(&state.devices, &state.owed).unwrap();
        assert_eq!(there.slot_of(saved::Kind::Block, "root"), Some(2));
        let free = there.free().unwrap();
        assert_ne!(
            free, 1,
            "a new device goes where the machine still owes an eject"
        );
        assert!(there.place(free, Fake::boxed(saved::Kind::Block, "data")));
        assert!(there.ejected(1).is_none());
        assert_eq!(
            there.slot_of(saved::Kind::Block, "data"),
            Some(free),
            "the late eject of the old device takes the new one away"
        );
        assert_eq!(there.free(), Some(1), "the slot is free once ejected");

        let mut before = Root::new();
        assert!(before.place(5, Fake::boxed(saved::Kind::Block, "root")));
        before.restore_owing(&state.devices, &[]).unwrap();
        assert!(before.owed().is_empty());
        assert_eq!(before.free(), Some(1));
    }

    #[test]
    fn a_state_that_puts_a_device_where_it_owes_an_eject_is_refused() {
        let mut root = Root::new();
        assert!(root.place(5, Fake::boxed(saved::Kind::Block, "root")));
        let devices = [saved::Device {
            kind: saved::Kind::Block.into(),
            name: "root".into(),
            slot: 2,
            ..Default::default()
        }];
        let refused = root.restore_owing(&devices, &[2]).unwrap_err();
        assert!(refused.to_string().contains("owes"), "{refused:#}");
    }

    #[test]
    fn a_machine_with_no_free_slot_says_how_many_wait_for_it_to_let_go() {
        let mut root = Root::new();
        for slot in 1..SLOTS {
            assert!(root.place(slot, Fake::boxed(saved::Kind::Block, &format!("d{slot}"))));
        }
        assert_eq!(root.no_free_slot(), "the machine has no free PCI slot");
        root.take_away(3);
        root.take_away(4);
        assert_eq!(root.free(), None);
        assert_eq!(
            root.no_free_slot(),
            "the machine has no free PCI slot: 2 slots wait for the machine to let go of devices"
        );
    }

    fn slot_seen(root: &mut Root, slot: u64) -> u32 {
        let mut data = [0; 4];
        root.config_read(0, slot, 0, 0, &mut data);
        u32::from_le_bytes(data)
    }

    #[test]
    fn a_device_is_found_removed_and_its_slot_given_again() {
        let mut root = Root::new();
        assert!(root.place(1, Fake::boxed(saved::Kind::Block, "boot")));
        assert!(root.place(2, Fake::boxed(saved::Kind::Net, "eth0")));
        assert!(!root.place(2, Fake::boxed(saved::Kind::Net, "eth1")));
        assert!(!root.place(0, Fake::boxed(saved::Kind::Net, "eth1")));
        assert_eq!(root.slot_of(saved::Kind::Net, "eth0"), Some(2));
        assert_eq!(root.slot_of(saved::Kind::Block, "eth0"), None);
        assert!(root.remove(2).is_some());
        assert_eq!(root.slot_of(saved::Kind::Net, "eth0"), None);
        assert_eq!(root.free(), Some(2));
        assert_eq!(root.free_but(2), Some(3));
    }

    #[test]
    fn a_saved_device_goes_back_to_its_slot() {
        let mut root = Root::new();
        assert!(root.place(1, Fake::boxed(saved::Kind::Block, "boot")));
        assert!(root.place(3, Fake::boxed(saved::Kind::Net, "eth0")));
        let saved = root.save().unwrap();
        assert_eq!(
            saved.iter().map(|device| device.slot).collect::<Vec<_>>(),
            [1, 3]
        );

        let mut fresh = Root::new();
        assert!(fresh.place(1, Fake::boxed(saved::Kind::Block, "boot")));
        assert!(fresh.place(2, Fake::boxed(saved::Kind::Net, "eth0")));
        fresh.restore(&saved).unwrap();
        assert_eq!(fresh.slot_of(saved::Kind::Net, "eth0"), Some(3));
        assert_eq!(slot_seen(&mut fresh, 3), 3);
        assert_eq!(slot_seen(&mut fresh, 2), u32::MAX);
    }

    #[test]
    fn a_state_without_slots_is_restored_in_order() {
        let mut root = Root::new();
        assert!(root.place(1, Fake::boxed(saved::Kind::Block, "boot")));
        assert!(root.place(2, Fake::boxed(saved::Kind::Net, "eth0")));
        let mut saved = root.save().unwrap();
        for device in &mut saved {
            device.slot = 0;
        }
        root.restore(&saved).unwrap();
        assert_eq!(root.slot_of(saved::Kind::Net, "eth0"), Some(2));
    }

    #[test]
    fn a_host_bridge_answers_in_slot_0_and_takes_no_slot() {
        let mut root = Root::with_host_bridge(&Identity {
            vendor: 0x8086,
            device: 0x0d57,
            revision: 0,
            class: 0x06_0000,
            subsystem_vendor: 0,
            subsystem: 0,
        });
        assert_eq!(slot_seen(&mut root, 0), 0x0d57_8086);
        let mut class = [0; 4];
        root.config_read(0, 0, 0, 0x08, &mut class);
        assert_eq!(u32::from_le_bytes(class) >> 8, 0x06_0000);
        assert_eq!(root.free(), Some(1));
        assert!(root.save().unwrap().is_empty());
        assert_eq!(slot_seen(&mut Root::new(), 0), u32::MAX);
    }

    #[test]
    fn only_writable_bits_change() {
        let mut config = Config::new(&Identity {
            vendor: 1,
            device: 2,
            revision: 0,
            class: 0,
            subsystem_vendor: 0,
            subsystem: 0,
        });
        config.write(0, &[0xff; 4]);
        assert_eq!(config.get16(0), 1);
        config.write(COMMAND, &0xffffu16.to_le_bytes());
        assert_eq!(config.get16(COMMAND), 0x0406);
    }

    /// A function behind a BAR at `base`: a write to it leaves an ending
    /// that waits until it is let end, saying that it began; a read answers
    /// its tag.
    struct Resets {
        label: Label,
        base: u64,
        tag: u8,
        gate: Arc<(Mutex<bool>, std::sync::Condvar)>,
        began: Arc<std::sync::atomic::AtomicBool>,
        left: Option<Ending>,
    }

    impl Function for Resets {
        fn label(&self) -> &Label {
            &self.label
        }
        fn config_read(&mut self, _offset: usize, data: &mut [u8]) {
            data.fill(0);
        }
        fn config_write(&mut self, _offset: usize, _data: &[u8]) {}
        fn bar(&self) -> Option<(u64, u64)> {
            Some((self.base, 0x1000))
        }
        fn bar_read(&mut self, _offset: u64, data: &mut [u8]) {
            data.fill(self.tag);
        }
        fn bar_write(&mut self, _offset: u64, _data: &[u8]) {
            let (gate, began) = (self.gate.clone(), self.began.clone());
            let mut ending = Ending::default();
            ending.then(move || {
                began.store(true, std::sync::atomic::Ordering::SeqCst);
                let (open, told) = &*gate;
                let mut open = open.lock().unwrap();
                while !*open {
                    open = told.wait(open).unwrap();
                }
            });
            self.left = Some(ending);
        }
        fn ending(&mut self) -> Ending {
            self.left.take().unwrap_or_default()
        }
        fn quiesce(&mut self) -> anyhow::Result<()> {
            Ok(())
        }
        fn thaw(&mut self) {}
        fn save(&mut self) -> anyhow::Result<saved::Device> {
            Ok(saved::Device::default())
        }
        fn restore(&mut self, _device: &saved::Device) -> anyhow::Result<()> {
            Ok(())
        }
    }

    /// A write that resets a device ends what the reset left once the root's
    /// lock is let go, and before the write returns: meanwhile another
    /// function's BAR is read, and the write is not done until its device
    /// has ended.
    #[test]
    fn a_write_that_resets_a_device_ends_it_with_the_root_free_before_it_returns() {
        use std::sync::atomic::{AtomicBool, Ordering};
        let gate: Arc<(Mutex<bool>, std::sync::Condvar)> = Arc::default();
        let began = Arc::new(AtomicBool::new(false));
        let resets = |name: &str, base, tag| -> Box<dyn Function> {
            Box::new(Resets {
                label: Label {
                    kind: saved::Kind::Block,
                    name: name.to_owned(),
                },
                base,
                tag,
                gate: gate.clone(),
                began: began.clone(),
                left: None,
            })
        };
        let root = Arc::new(Mutex::new(Root::new()));
        assert!(lock(&root).place(1, resets("reset", 0x1000, 1)));
        assert!(lock(&root).place(2, resets("other", 0x2000, 2)));
        let writing = std::thread::spawn({
            let root = root.clone();
            move || Window { root, base: 0 }.write(0x1000, &[0])
        });
        let asked = std::time::Instant::now();
        while !began.load(Ordering::SeqCst) {
            assert!(
                asked.elapsed() < std::time::Duration::from_secs(5),
                "the reset ends"
            );
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
        let mut read = [0u8; 4];
        let reading = std::thread::spawn({
            let root = root.clone();
            move || {
                Window { root, base: 0 }.read(0x2000, &mut read);
                read
            }
        });
        let asked = std::time::Instant::now();
        while !reading.is_finished() && asked.elapsed() < std::time::Duration::from_secs(2) {
            std::thread::sleep(std::time::Duration::from_millis(1));
        }
        let read_meanwhile = reading.is_finished();
        let written_meanwhile = writing.is_finished();
        *gate.0.lock().unwrap() = true;
        gate.1.notify_all();
        writing.join().unwrap();
        assert!(
            read_meanwhile,
            "another function's BAR is read while a device ends"
        );
        assert_eq!(reading.join().unwrap(), [2; 4]);
        assert!(
            !written_meanwhile,
            "the write returns only once its device has ended"
        );
    }
}
