// SPDX-License-Identifier: Apache-2.0
//! The chosen state, out of two memories and whole in both again. A lost region takes a fresh replacement.
use crate::{
    card::{Card, Lane},
    image::Image,
    receiver::{Inner, Pool},
    save::{Agreed, PAGE, hashes},
    vote::{Head, Owner, Refused, Won},
};
use Refused::{CannotSay, MissingPage, NoManifest, Repair};

/// Finds the state that the vote chose. It is the newest agreed save, or what a writer before this one put beside it
/// and did not come to open.
pub(crate) fn recover(
    inner: &Inner,
    o: Owner,
    h: Head,
    mem: &mut [&mut dyn Card; 2],
) -> Result<(Agreed, Image), Refused> {
    let last = *inner.agreed.get(&o.machine).ok_or(NoManifest)?;
    for place in last.places(h) {
        let mut table = None;
        let whole = [0, 1].map(|n| {
            let found = place.table(mem[n], n, o.lane).ok();
            let has = found.is_some();
            table = table.take().or(found);
            has
        });
        let Some(table) = table else { continue };
        let mut bytes = Vec::with_capacity(place.pages() * PAGE);
        for (i, hash) in table.as_chunks::<32>().0.iter().enumerate() {
            let page = (0..2)
                .filter(|&n| whole[n])
                .find_map(|n| place.page(mem[n], o.lane, i, hash).ok());
            bytes.extend(page.ok_or(MissingPage(i))?);
        }
        let image = Image::from_bytes(bytes).map_err(|_| CannotSay)?;
        return Ok((place.ends(&image), image));
    }
    Err(NoManifest)
}

/// Makes both copies whole. What is there already is used, so a writer that repeats this loses nothing.
pub(crate) fn keep(
    a: Agreed,
    lane: Lane,
    image: &Image,
    mem: &mut [&mut dyn Card; 2],
) -> Result<(), Refused> {
    let bytes = image.bytes();
    let table = hashes(bytes);
    for (n, c) in mem.iter_mut().enumerate() {
        // Never withdraw a valid manifest while it may describe the only good instance of another page.
        let written = if a.table(*c, n, lane).is_ok() {
            let mut pages = table.as_chunks::<32>().0.iter().zip(bytes.chunks(PAGE));
            pages
                .by_ref()
                .enumerate()
                .try_for_each(|(i, (hash, page))| {
                    if a.page(*c, lane, i, hash).is_ok() {
                        return Ok(());
                    }
                    c.write(a.region(), lane, a.offset() + 8 + i * PAGE, page)
                })
        } else {
            a.write(*c, n, lane, bytes, &table, &vec![true; a.pages()])
        };
        written.map_err(|_| Repair(n))?;
    }
    for (n, c) in mem.iter_mut().enumerate() {
        a.check(*c, n, lane, bytes).map_err(|_| Repair(n))?;
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NotStarted {
    NoVote,
    ChangedImage,
}
impl std::fmt::Display for NotStarted {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::NoVote => "not started: this server does not hold the vote for the machine",
            Self::ChangedImage => "not started: the image is not the one that the vote chose",
        })
    }
}

/// A recovered image that was the agreed one when it was hashed. It becomes a
/// machine only through `start`, which decides on the owner.
pub struct Checked<'a> {
    agreed: Agreed,
    image: &'a Image,
}
impl<'a> Checked<'a> {
    // Hashing the memory of a machine takes long, so the pool is not locked.
    pub fn new(pool: &Pool, won: &Won, image: &'a Image) -> Result<Self, NotStarted> {
        let agreed = pool.agreed(won.grant.owner().machine).ok().flatten();
        agreed
            .filter(|a| a.digest() == won.from.digest && a.holds(image.bytes()))
            .map(|agreed| Self { agreed, image })
            .ok_or(NotStarted::ChangedImage)
    }

    /// Runs `start` for the machine on the server `here`. One lock of the pool
    /// covers the check of the owner and the whole start: the fence of another
    /// claimant comes before the check, which then refuses, or after the start,
    /// whose machine that claimant drains. So `start` must have started the
    /// machine when it returns, must not use the pool, and keeps the pool's
    /// other machines waiting. The pool also knows the grant of the source, so
    /// a grant that is current must be this server's own as well.
    pub fn start<T>(
        self,
        pool: &Pool,
        won: &Won,
        here: Lane,
        start: impl FnOnce(&Image) -> T,
    ) -> Result<T, NotStarted> {
        let owner = won.grant.owner();
        let inner = pool.lock().map_err(|_| NotStarted::NoVote)?;
        if owner.lane != here || inner.holds(&won.grant).is_err() {
            return Err(NotStarted::NoVote);
        }
        if inner.agreed.get(&owner.machine) != Some(&self.agreed) {
            return Err(NotStarted::ChangedImage);
        }
        Ok(start(self.image))
    }
}
