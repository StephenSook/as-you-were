// SPDX-License-Identifier: Apache-2.0
use crate::{
    receiver::{Inner, Pool, Row},
    vote::{Grant, Head, Held, Owner, Receiver, Refused, Source, Won},
    wire::{Error, SendFrame},
};
use Refused::CannotSay;
use sha2::{Digest, Sha256};

pub struct Frame {
    pub held: Held,
    pub queue: u16,
    pub place: u64,
    pub bytes: Vec<u8>,
}

/// A machine image and the rows needed to put its disk back.
pub struct Image {
    pub state: Vec<u8>,
    pub disk: Vec<Row>,
    pub held: Vec<Frame>,
}
impl Image {
    // Release. Only answers in this exact agreed copy may leave.
    pub fn release(&self, won: Won, sender: &mut impl SendFrame) -> Result<usize, Error> {
        let o = won.grant.owner();
        let h = won.from;
        if self.head(o.machine, h.owner, h.save, h.sent) != h {
            return Err(Error::Invalid);
        }
        let mut offered = 0;
        for f in &self.held {
            if f.held.may_release(o.epoch, h.owner) {
                sender.send(o.epoch, f.queue, f.place, &f.bytes)?;
                offered += 1;
            }
        }
        Ok(offered)
    }
    // The same immutable bytes can be carried under a newer owner number.
    pub fn head(&self, machine: u64, owner: u64, save: u64, sent: u64) -> Head {
        let mut h = Sha256::new();
        for n in [machine, save, sent, self.state.len() as u64] {
            h.update(n.to_le_bytes())
        }
        h.update(&self.state);
        h.update((self.held.len() as u64).to_le_bytes());
        for f in &self.held {
            for n in [
                f.held.made,
                u64::from(f.held.identifiable),
                u64::from(f.queue),
                f.place,
                f.bytes.len() as u64,
            ] {
                h.update(n.to_le_bytes());
            }
            h.update(&f.bytes);
        }
        h.update((self.disk.len() as u64).to_le_bytes());
        for r in &self.disk {
            let s = r.segment;
            for n in [
                s.machine,
                s.volume,
                s.index,
                s.generation,
                r.offset,
                r.bytes.len() as u64,
            ] {
                h.update(n.to_le_bytes())
            }
            h.update(&r.bytes);
        }
        Head {
            owner,
            save,
            sent,
            digest: h.finalize().into(),
        }
    }
}

/// The caller controls ingress and card grants. Fail closed on a missing reply.
/// Attach removes only reset rules through this owner's number.
pub trait Host {
    fn hush(&mut self, owner: Owner) -> Result<(), Refused>;
    fn drain(&mut self, owner: Owner) -> Result<(), Refused>;
    fn read(&mut self, source: Source, head: Head) -> Result<Image, Refused>;
    fn attach(&mut self, owner: Owner) -> Result<(), Refused>;
}
#[derive(Clone, Copy, Debug)]
pub struct Receipt(Owner);
impl Receipt {
    pub fn owner(self) -> Owner {
        self.0
    }
}

pub struct Door<'a> {
    pool: &'a Pool,
    host: &'a mut dyn Host,
    hush: Option<Owner>,
    receipt: Option<Receipt>,
    chosen: Option<(Head, Image)>,
    put: bool,
    opened: bool,
}
impl<'a> Door<'a> {
    pub fn new(pool: &'a Pool, host: &'a mut dyn Host) -> Self {
        Self {
            pool,
            host,
            hush: None,
            receipt: None,
            chosen: None,
            put: false,
            opened: false,
        }
    }
    pub fn receipt(&self) -> Option<Receipt> {
        self.receipt
    }
    pub fn image(&self) -> Option<&Image> {
        self.chosen.as_ref().filter(|_| self.opened).map(|(_, i)| i)
    }
    fn check(&self, inner: &Inner, o: Owner) -> Result<(), Refused> {
        let current = inner.floors.get(&o.machine).ok_or(CannotSay)?;
        if current.owner != o {
            return Err(Refused::Lost(current.owner.epoch));
        }
        if current.open.is_some() || self.receipt.map(Receipt::owner) != Some(o) {
            return Err(CannotSay);
        }
        Ok(())
    }
}
impl Receiver for Door<'_> {
    // Hush
    fn hush(&mut self, g: &Grant) -> Result<(), Refused> {
        if g.prepared.count_ones() != 2 || self.hush.is_some() {
            return Err(CannotSay);
        }
        self.host.hush(g.owner())?;
        self.hush = Some(g.owner());
        Ok(())
    }
    // Fence. All earlier effects have left the lock. Closing and recording
    // the floor precede the external drain and its receipt.
    fn fence(&mut self, g: &Grant) -> Result<(), Refused> {
        let o = g.owner();
        if self.hush != Some(o) {
            return Err(CannotSay);
        }
        {
            let mut inner = self.pool.lock().map_err(|_| CannotSay)?;
            if let Some(f) = inner.floors.get(&o.machine) {
                if f.owner.epoch > o.epoch || (f.owner.epoch == o.epoch && f.owner != o) {
                    return Err(Refused::Lost(f.owner.epoch));
                }
                if f.owner == o && f.open.is_some() {
                    return Err(CannotSay);
                }
            }
            inner.disk.sync_all().map_err(|_| CannotSay)?;
            inner.record(o, None).map_err(|_| CannotSay)?;
        }
        self.host.drain(o)?;
        self.receipt = Some(Receipt(o));
        Ok(())
    }
    // Restore
    fn restore(&mut self, g: &Grant, source: Source, h: Head) -> Result<(), Refused> {
        if self.receipt.map(Receipt::owner) != Some(g.owner()) || self.chosen.is_some() {
            return Err(CannotSay);
        }
        let image = self.host.read(source, h)?;
        if image.state.is_empty()
            || image
                .held
                .iter()
                .any(|f| f.held.made == 0 || f.held.made > h.owner || f.bytes.is_empty())
            || image.head(g.owner().machine, h.owner, h.save, h.sent) != h
        {
            return Err(CannotSay);
        }
        self.chosen = Some((h, image));
        Ok(())
    }
    // PutDisk, including refused rows from the stopped copy.
    fn put_disk(&mut self, g: &Grant, h: Head) -> Result<(), Refused> {
        let inner = self.pool.lock().map_err(|_| CannotSay)?;
        self.check(&inner, g.owner())?;
        let (_, img) = self
            .chosen
            .as_ref()
            .filter(|(head, _)| *head == h)
            .ok_or(CannotSay)?;
        inner
            .rows(g.owner().machine, &img.disk)
            .map_err(|_| CannotSay)?;
        inner.disk.sync_all().map_err(|_| CannotSay)?;
        self.put = true;
        Ok(())
    }
    // Start, Open. No floor or segment can change before attachment finishes.
    fn start(&mut self, g: &Grant, h: Head) -> Result<(), Refused> {
        let o = g.owner();
        if g.accepted.count_ones() != 2 || !self.put {
            return Err(CannotSay);
        }
        let (_, img) = self
            .chosen
            .as_ref()
            .filter(|(head, _)| *head == h)
            .ok_or(CannotSay)?;
        let mut inner = self.pool.lock().map_err(|_| CannotSay)?;
        self.check(&inner, o)?;
        inner
            .validate(o.machine, &img.disk)
            .map_err(|_| CannotSay)?;
        inner.record(o, Some(h.save)).map_err(|_| CannotSay)?;
        self.host.attach(o)?;
        self.opened = true;
        Ok(())
    }
}
