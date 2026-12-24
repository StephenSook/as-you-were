// SPDX-License-Identifier: Apache-2.0
//! Recovery of an agreed byte image. A lost region takes a fresh replacement.
use crate::{
    card::{Card, Lane},
    fence::Receipt,
    receiver::Pool,
    save::{Agreed, PAGE},
    vote::{Grant, Head, Refused, Won},
};
use Refused::{CannotSay, MissingPage, NoManifest, Repair};

impl Agreed {
    pub(crate) fn head(self) -> Head {
        Head {
            owner: self.owner.epoch,
            save: self.number,
            sent: 0,
            digest: self.digest,
        }
    }
}

/// The preparation quorum chose this claimant. No acceptance or open
/// until both copies have been checked under its drained floor.
pub fn recover(
    pool: &Pool,
    g: &Grant,
    receipt: Receipt,
    h: Head,
    mut mem: [&mut dyn Card; 2],
) -> Result<Vec<u8>, Refused> {
    let o = g.owner();
    let inner = pool.lock().map_err(|_| CannotSay)?;
    let f = inner.floors.get(&o.machine).ok_or(CannotSay)?;
    if g.votes().0.count_ones() != 2 || receipt.owner() != o || f.owner != o || f.open.is_some() {
        return Err(CannotSay);
    }
    let a = *inner.agreed.get(&o.machine).ok_or(NoManifest)?;
    // An intervening takeover can have carried the same image forward.
    if h.owner < a.owner.epoch
        || h.owner >= o.epoch
        || (Head {
            owner: h.owner,
            ..a.head()
        }) != h
    {
        return Err(NoManifest);
    }
    let lane = o.lane;
    let tables = mem
        .each_mut()
        .into_iter()
        .enumerate()
        .map(|(n, c)| a.table(*c, n, lane).ok())
        .collect::<Vec<_>>();
    let table = tables.iter().flatten().next().ok_or(NoManifest)?;
    let mut bytes = Vec::with_capacity(a.len);
    let mut missing = [Vec::new(), Vec::new()];
    for (i, hash) in table.as_chunks::<32>().0.iter().enumerate() {
        let mut page = None;
        for (n, c) in mem.iter_mut().enumerate() {
            if tables[n].is_some()
                && let Ok(b) = a.page(*c, lane, i, hash)
            {
                page = Some(b);
            } else {
                missing[n].push(i);
            }
        }
        bytes.extend_from_slice(&page.ok_or(MissingPage(i))?);
    }
    // Never withdraw a valid manifest while it may describe the only
    // good instance of another page. Repair damaged pages in place.
    for (n, c) in mem.iter_mut().enumerate() {
        if tables[n].is_none() {
            a.write(
                *c,
                n,
                lane,
                &bytes,
                table,
                &vec![true; a.len.div_ceil(PAGE)],
            )
            .map_err(|_| Repair(n))?;
        } else {
            for &i in &missing[n] {
                let at = i * PAGE;
                c.write(
                    a.region(),
                    lane,
                    a.offset() + 8 + at,
                    &bytes[at..(at + PAGE).min(a.len)],
                )
                .map_err(|_| Repair(n))?;
            }
        }
    }
    for (n, c) in mem.into_iter().enumerate() {
        a.check(c, n, lane, &bytes).map_err(|_| Repair(n))?;
    }
    Ok(bytes)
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
    bytes: &'a [u8],
}
impl<'a> Checked<'a> {
    // Hashing the memory of a machine takes long, so the pool is not locked.
    pub fn new(pool: &Pool, won: &Won, bytes: &'a [u8]) -> Result<Self, NotStarted> {
        let agreed = pool.agreed(won.grant.owner().machine).ok().flatten();
        agreed
            .filter(|a| a.digest() == won.from.digest && a.holds(bytes))
            .map(|agreed| Self { agreed, bytes })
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
        start: impl FnOnce(&[u8]) -> T,
    ) -> Result<T, NotStarted> {
        let owner = won.grant.owner();
        let inner = pool.lock().map_err(|_| NotStarted::NoVote)?;
        if owner.lane != here || inner.holds(&won.grant).is_err() {
            return Err(NotStarted::NoVote);
        }
        if inner.agreed.get(&owner.machine) != Some(&self.agreed) {
            return Err(NotStarted::ChangedImage);
        }
        Ok(start(self.bytes))
    }
}
