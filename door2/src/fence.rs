// SPDX-License-Identifier: Apache-2.0
use crate::{
    card::Card,
    image::Image,
    receiver::{Inner, Pool},
    recover::{keep, recover},
    save::Agreed,
    vote::{Grant, Head, Owner, Receiver, Refused, Source},
};
use Refused::CannotSay;

/// The caller controls ingress and card grants. Fail closed on a missing reply.
/// Attach removes only reset rules through this owner's number.
pub trait Host {
    fn hush(&mut self, owner: Owner) -> Result<(), Refused>;
    fn drain(&mut self, owner: Owner) -> Result<(), Refused>;
    /// The state from which a machine starts the first time, or a stopped copy that this server has.
    fn read(&mut self, source: Source, head: Head) -> Result<Image, Refused>;
    /// Asks the cluster's record whether it names the owner's server as the one that has the machine's disks open.
    /// A storage server puts a disk to a save for no other server.
    fn named(&mut self, owner: Owner) -> Result<(), Refused>;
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
    saves: [&'a mut dyn Card; 2],
    generation: u64,
    hush: Option<Owner>,
    receipt: Option<Receipt>,
    chosen: Option<(Agreed, Image)>,
    opened: bool,
}
impl<'a> Door<'a> {
    /// `saves` are the two memories that hold the saves of the machine's group `generation`.
    pub fn new(
        pool: &'a Pool,
        host: &'a mut dyn Host,
        saves: [&'a mut dyn Card; 2],
        generation: u64,
    ) -> Self {
        Self {
            pool,
            host,
            saves,
            generation,
            hush: None,
            receipt: None,
            chosen: None,
            opened: false,
        }
    }
    pub fn receipt(&self) -> Option<Receipt> {
        self.receipt
    }
    pub fn image(&self) -> Option<&Image> {
        self.chosen.as_ref().filter(|_| self.opened).map(|(_, i)| i)
    }
    fn chosen(&self, h: Head) -> Result<&(Agreed, Image), Refused> {
        let chosen = self.chosen.as_ref();
        chosen.filter(|(a, _)| a.head() == h).ok_or(CannotSay)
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
/// Whether `o` can still become the owner: no other server has its number or a higher one, and it has not started yet.
fn ahead(inner: &Inner, o: Owner) -> Result<(), Refused> {
    let Some(f) = inner.floors.get(&o.machine) else {
        return Ok(());
    };
    if f.owner.epoch > o.epoch || (f.owner.epoch == o.epoch && f.owner != o) {
        return Err(Refused::Lost(f.owner.epoch));
    }
    if f.owner == o && f.open.is_some() {
        return Err(CannotSay);
    }
    Ok(())
}
impl Receiver for Door<'_> {
    // Hush. A later owner takes back the reset rules through its own number when it starts, and only then. Under this
    // lock it has either not passed its fence yet, or this rule is never made.
    fn hush(&mut self, g: &Grant) -> Result<(), Refused> {
        let o = g.owner();
        if g.prepared.count_ones() != 2 || self.hush.is_some() {
            return Err(CannotSay);
        }
        let inner = self.pool.lock().map_err(|_| CannotSay)?;
        ahead(&inner, o)?;
        self.host.hush(o)?;
        self.hush = Some(o);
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
            ahead(&inner, o)?;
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
        let o = g.owner();
        if self.receipt.map(Receipt::owner) != Some(o) || self.chosen.is_some() {
            return Err(CannotSay);
        }
        let saved = self.saved(g)?;
        if saved.is_some_and(|s| (h.save, h.sent) < (s.save, s.sent)) {
            return Err(Refused::NoManifest);
        }
        let read = if saved.is_none() || source != Source::Save {
            Some(self.host.read(source, h)?)
        } else {
            None
        };
        // The lock keeps a later owner's fence outside until nothing of this writer is under way to the memories.
        let inner = self.pool.lock().map_err(|_| CannotSay)?;
        self.check(&inner, o)?;
        let (place, image) = match read {
            None => recover(&inner, o, h, &mut self.saves)?,
            Some(image) => {
                let last = inner.agreed.get(&o.machine).copied();
                let place = Agreed::beside(last, o.machine, h, self.generation, &image);
                if image.held().iter().any(|f| f.held.made > h.owner)
                    || image.head(o.machine, h.owner, h.save, h.sent) != h
                {
                    return Err(CannotSay);
                }
                (place.ok_or(CannotSay)?, image)
            }
        };
        // Once two memories have accepted a state no other one can take its place, so this comes before the vote.
        let goes_on = image.lacks(inner.end(o.machine)).is_some();
        if !goes_on || inner.validate(o.machine, image.rows()).is_err() {
            return Err(Refused::OtherDisk);
        }
        keep(place, o.lane, &image, &mut self.saves)?;
        self.chosen = Some((place, image));
        Ok(())
    }
    // PutDisk, one batch in a step
    fn put_disk(&mut self, g: &Grant, h: Head) -> Result<bool, Refused> {
        let o = g.owner();
        if g.accepted.count_ones() != 2 {
            return Err(CannotSay);
        }
        self.host.named(o)?;
        let mut inner = self.pool.lock().map_err(|_| CannotSay)?;
        self.check(&inner, o)?;
        let (_, image) = self.chosen(h)?;
        let end = inner.end(o.machine);
        let Some(rows) = image.lacks(end).ok_or(Refused::OtherDisk)?.first() else {
            return Ok(true);
        };
        inner.add(o.machine, end, rows).map_err(|_| CannotSay)?;
        Ok(false)
    }
    // Start, Open. No floor or segment can change before attachment finishes.
    fn start(&mut self, g: &Grant, h: Head) -> Result<(), Refused> {
        let o = g.owner();
        if g.accepted.count_ones() != 2 {
            return Err(CannotSay);
        }
        let mut inner = self.pool.lock().map_err(|_| CannotSay)?;
        self.check(&inner, o)?;
        let (place, image) = self.chosen(h)?;
        let place = *place;
        if inner.end(o.machine) != image.end() {
            return Err(CannotSay);
        }
        inner
            .validate(o.machine, image.rows())
            .map_err(|_| CannotSay)?;
        // Keep the durable fence closed until the host confirms attachment.
        self.host.attach(o)?;
        inner.open(o, place).map_err(|_| CannotSay)?;
        self.opened = true;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        card::{Lane, Local, Region, Slot},
        image::{End, Tail},
        receiver::{Row, Segment},
        save::{Saver, Written, space},
    };

    struct FailingOnce(bool);
    impl Host for FailingOnce {
        fn hush(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn drain(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
            Ok(image())
        }
        fn named(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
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
        while !d.put_disk(g, h).unwrap() {}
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
    const DISK: Segment = Segment {
        machine: 1,
        volume: 1,
        index: 0,
        generation: 1,
    };

    fn pool(test: &str) -> (std::path::PathBuf, Pool) {
        let dir = std::env::temp_dir().join(format!("fence-{test}-{}", std::process::id()));
        let pool = Pool::create(&dir, 4096, 1).unwrap();
        pool.assign(DISK).unwrap();
        (dir, pool)
    }
    fn image() -> Image {
        let row = Row {
            segment: DISK,
            offset: 0,
            bytes: vec![5],
        };
        let disk = Tail {
            after: End::default(),
            batches: vec![vec![row]],
        };
        Image::new(vec![1], &disk, &[], 4096).unwrap()
    }
    fn head() -> Head {
        image().head(1, 1, 4, 0)
    }
    fn memories() -> [Local; 2] {
        let lanes = [(1, 7), (2, 8)].map(|(writer, boot)| Lane { writer, boot });
        [0, 1].map(|_| Local::new(1, 1, lanes, &[], &[], space(4096).unwrap()).unwrap())
    }
    fn cards(m: &mut [Local; 2]) -> [&mut dyn Card; 2] {
        m.each_mut().map(|m| m as &mut dyn Card)
    }

    #[test]
    fn no_step_comes_before_the_one_that_it_needs() {
        let (dir, pool) = pool("order");
        let (mut host, mut saves) = (FailingOnce(false), memories());
        let mut d = Door::new(&pool, &mut host, cards(&mut saves), 1);
        let h = head();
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
        assert_eq!(d.put_disk(&GRANT, h), Err(CannotSay), "no state yet");
        d.restore(&GRANT, Source::Save, h).unwrap();
        assert_eq!(d.start(&GRANT, h), Err(CannotSay), "disk not put back");
        assert_eq!(d.put_disk(&one, h), Err(CannotSay), "put on one acceptance");
        assert_eq!(pool.read(DISK, 0, 1).unwrap(), [0]);
        while !d.put_disk(&GRANT, h).unwrap() {}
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
        let (mut host, mut saves) = (FailingOnce(false), memories());
        let mut d = Door::new(&pool, &mut host, cards(&mut saves), 1);
        let h = head();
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
            let (mut host, mut saves) = (FailingOnce(false), memories());
            let mut again = Door::new(&pool, &mut host, cards(&mut saves), 1);
            assert_eq!(again.hush(g), Err(why));
        }
        assert!(
            pool.session(&twin).is_err(),
            "a session for the wrong server"
        );
        pool.session(&GRANT).unwrap();
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_state_older_than_the_agreed_save_is_not_put_into_the_memories() {
        let (dir, pool) = pool("older");
        let (mut host, mut saves) = (FailingOnce(false), memories());
        {
            let mut d = Door::new(&pool, &mut host, cards(&mut saves), 1);
            prepare(&mut d, &GRANT, head());
            d.start(&GRANT, head()).unwrap();
        }
        Saver::new(&pool, &GRANT)
            .unwrap()
            .publish(&pool, cards(&mut saves), 5, &image(), Written::All)
            .unwrap();
        // The vote has taken the newest agreed save before it asks for this. Here it is asked for an older one.
        for (epoch, save, end) in [(3, 4, Err(Refused::NoManifest)), (4, 6, Ok(()))] {
            let (mut host, mut theirs) = (FailingOnce(false), memories());
            let mut d = Door::new(&pool, &mut host, cards(&mut theirs), 1);
            let next = Grant {
                owner: Owner {
                    epoch,
                    lane: Lane { writer: 2, boot: 8 },
                    ..GRANT.owner
                },
                ..GRANT
            };
            d.hush(&next).unwrap();
            d.fence(&next).unwrap();
            let h = image().head(1, 2, save, 0);
            assert_eq!(d.restore(&next, Source::Own(h), h), end, "save {save}");
        }
        std::fs::remove_dir_all(dir).unwrap();
    }

    /// The numbers whose resets the caller's node drops.
    #[derive(Clone, Default)]
    struct Rules(std::rc::Rc<std::cell::RefCell<Vec<u64>>>);
    impl Host for Rules {
        fn hush(&mut self, o: Owner) -> Result<(), Refused> {
            self.0.borrow_mut().push(o.epoch);
            Ok(())
        }
        fn drain(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
            Ok(image())
        }
        fn named(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn attach(&mut self, o: Owner) -> Result<(), Refused> {
            self.0.borrow_mut().retain(|rule| *rule > o.epoch);
            Ok(())
        }
    }

    #[test]
    fn a_loser_leaves_no_reset_rule_beside_the_running_owner() {
        let next = Grant {
            owner: Owner {
                epoch: 3,
                lane: Lane { writer: 2, boot: 8 },
                ..GRANT.owner
            },
            ..GRANT
        };
        for hushed_before in [false, true] {
            let (dir, pool) = pool(&format!("loser-{hushed_before}"));
            let rules = Rules::default();
            let (mut early, mut late) = (rules.clone(), rules.clone());
            let (mut ours, mut theirs) = (memories(), memories());
            let mut loser = Door::new(&pool, &mut early, cards(&mut ours), 1);
            let mut winner = Door::new(&pool, &mut late, cards(&mut theirs), 1);
            if hushed_before {
                loser.hush(&GRANT).unwrap();
            }
            prepare(&mut winner, &next, head());
            winner.start(&next, head()).unwrap();
            let end = if hushed_before {
                loser.fence(&GRANT)
            } else {
                loser.hush(&GRANT)
            };
            assert_eq!(end, Err(Refused::Lost(3)));
            assert_eq!(*rules.0.borrow(), [0; 0], "a reset rule stayed");
            std::fs::remove_dir_all(dir).unwrap();
        }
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
        let h = head();
        for retry_first in [true, false] {
            let (dir, pool) = pool(&format!("attach-{retry_first}"));
            {
                let pool = pool;
                let (mut fail, mut saves) = (FailingOnce(true), memories());
                let mut d = Door::new(&pool, &mut fail, cards(&mut saves), 1);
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
            // Both servers reach the same two memories. Both doors are open at once here, so each has a copy.
            let (mut ours, mut theirs) = (memories(), memories());
            let mut retry = Door::new(&pool, &mut host, cards(&mut ours), 1);
            prepare(&mut retry, &current, h);
            if retry_first {
                retry.start(&current, h).unwrap();
                pool.session(&current).unwrap();
                let r = Region {
                    machine: 1,
                    generation: 1,
                    slot: Slot::Saves,
                };
                let all = space(4096).unwrap();
                for (n, m) in theirs.iter_mut().enumerate() {
                    let lane = current.owner.lane;
                    let there = retry.saves[n].read(r, lane, 0, all).unwrap();
                    m.write(r, lane, 0, &there).unwrap();
                }
            }
            let mut other = FailingOnce(false);
            let mut higher = Door::new(&pool, &mut other, cards(&mut theirs), 1);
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
