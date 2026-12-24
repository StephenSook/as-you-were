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
    saves: Option<[&'a mut dyn crate::card::Card; 2]>,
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
            saves: None,
            host,
            hush: None,
            receipt: None,
            chosen: None,
            put: false,
            opened: false,
        }
    }
    pub fn with_saves(mut self, mem: [&'a mut dyn crate::card::Card; 2]) -> Self {
        self.saves = Some(mem);
        self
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
    fn saved(&self, g: &Grant) -> Result<Option<Head>, Refused> {
        let inner = self.pool.lock().map_err(|_| CannotSay)?;
        self.check(&inner, g.owner())?;
        Ok(inner.agreed.get(&g.owner().machine).map(|a| a.head()))
    }
    // Restore
    fn restore(&mut self, g: &Grant, source: Source, h: Head) -> Result<(), Refused> {
        if self.receipt.map(Receipt::owner) != Some(g.owner()) || self.chosen.is_some() {
            return Err(CannotSay);
        }
        if let Some(saved) = self.saved(g)? {
            if h.save < saved.save {
                return Err(Refused::NoManifest);
            }
            if source == Source::Save {
                let mem = self.saves.take().ok_or(Refused::NoManifest)?;
                let state =
                    crate::recover::recover(self.pool, g, self.receipt.ok_or(CannotSay)?, h, mem)?;
                self.chosen = Some((
                    h,
                    Image {
                        state,
                        disk: vec![],
                        held: vec![],
                    },
                ));
                return Ok(());
            }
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
        // Keep the durable fence closed until the host confirms attachment.
        self.host.attach(o)?;
        inner.record(o, Some(h.save)).map_err(|_| CannotSay)?;
        self.opened = true;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::card::Lane;

    struct FailingOnce(bool);
    impl Host for FailingOnce {
        fn hush(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn drain(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
            Ok(Image {
                state: vec![1],
                disk: vec![],
                held: vec![],
            })
        }
        fn attach(&mut self, _: Owner) -> Result<(), Refused> {
            if std::mem::take(&mut self.0) {
                Err(CannotSay)
            } else {
                Ok(())
            }
        }
    }

    fn prepare(d: &mut Door<'_>, g: &Grant, h: Head) {
        d.hush(g).unwrap();
        d.fence(g).unwrap();
        d.restore(g, Source::Save, h).unwrap();
        d.put_disk(g, h).unwrap();
    }

    const GRANT: Grant = Grant {
        owner: Owner {
            machine: 1,
            epoch: 2,
            lane: Lane { writer: 1, boot: 7 },
        },
        prepared: 3,
        accepted: 3,
    };

    fn pool(test: &str) -> (std::path::PathBuf, Pool) {
        let dir = std::env::temp_dir().join(format!("fence-{test}-{}", std::process::id()));
        let pool = Pool::create(&dir, 4096, 1).unwrap();
        (dir, pool)
    }
    fn image() -> Head {
        let any = Head {
            owner: 1,
            save: 4,
            sent: 0,
            digest: [0; 32],
        };
        let read = FailingOnce(false).read(Source::Save, any).unwrap();
        read.head(1, 1, 4, 0)
    }

    #[test]
    fn no_step_comes_before_the_one_that_it_needs() {
        let (dir, pool) = pool("order");
        let mut host = FailingOnce(false);
        let mut d = Door::new(&pool, &mut host);
        let h = image();
        let one = Grant {
            prepared: 1,
            accepted: 1,
            ..GRANT
        };
        assert_eq!(d.hush(&one), Err(CannotSay), "one promise");
        assert_eq!(d.fence(&GRANT), Err(CannotSay), "resets not dropped yet");
        assert!(pool.floor(1).is_err());
        d.hush(&GRANT).unwrap();
        d.fence(&GRANT).unwrap();
        d.restore(&GRANT, Source::Save, h).unwrap();
        assert_eq!(d.start(&GRANT, h), Err(CannotSay), "disk not put back");
        d.put_disk(&GRANT, h).unwrap();
        assert_eq!(d.start(&one, h), Err(CannotSay), "one acceptance");
        assert!(pool.session(&GRANT).is_err());
        d.start(&GRANT, h).unwrap();
        assert!(pool.session(&one).is_err(), "one acceptance");
        pool.session(&GRANT).unwrap();
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn one_number_never_has_two_owners() {
        let (dir, pool) = pool("twice");
        let mut host = FailingOnce(false);
        let mut d = Door::new(&pool, &mut host);
        let h = image();
        prepare(&mut d, &GRANT, h);
        d.start(&GRANT, h).unwrap();
        let twin = Grant {
            owner: Owner {
                lane: Lane { writer: 2, boot: 8 },
                ..GRANT.owner
            },
            ..GRANT
        };
        // The owner's own program can start again, and does not know that it has opened.
        for (g, why) in [(&twin, Refused::Lost(2)), (&GRANT, CannotSay)] {
            let mut host = FailingOnce(false);
            let mut again = Door::new(&pool, &mut host);
            again.hush(g).unwrap();
            assert_eq!(again.fence(g), Err(why));
        }
        assert!(
            pool.session(&twin).is_err(),
            "a session for the wrong server"
        );
        pool.session(&GRANT).unwrap();
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn failed_attach_stays_closed_across_restart_and_either_retry_order() {
        let mut host = FailingOnce(false);
        let current = GRANT;
        let next = Grant {
            owner: Owner {
                epoch: 3,
                lane: Lane { writer: 2, boot: 8 },
                ..current.owner
            },
            ..current
        };
        let h = image();
        for retry_first in [true, false] {
            let dir =
                std::env::temp_dir().join(format!("attach-{}-{retry_first}", std::process::id()));
            {
                let pool = Pool::create(&dir, 4096, 1).unwrap();
                let mut fail = FailingOnce(true);
                let mut d = Door::new(&pool, &mut fail);
                prepare(&mut d, &current, h);
                assert_eq!(d.start(&current, h), Err(CannotSay));
                assert!(d.image().is_none());
            }
            let pool = Pool::open(&dir).unwrap();
            assert_eq!(pool.floor(1).unwrap(), 2);
            assert!(
                pool.session(&current).is_err(),
                "failed attach reopened the pool"
            );
            let mut retry = Door::new(&pool, &mut host);
            prepare(&mut retry, &current, h);
            if retry_first {
                retry.start(&current, h).unwrap();
                pool.session(&current).unwrap();
            }
            let mut other = FailingOnce(false);
            let mut higher = Door::new(&pool, &mut other);
            prepare(&mut higher, &next, h);
            higher.start(&next, h).unwrap();
            assert_eq!(retry.start(&current, h), Err(Refused::Lost(3)));
            assert!(pool.session(&current).is_err());
            pool.session(&next).unwrap();
            drop(pool);
            std::fs::remove_dir_all(dir).unwrap();
        }
    }
}
