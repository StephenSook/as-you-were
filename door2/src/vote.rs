// SPDX-License-Identifier: Apache-2.0
//! One ballot for both strict doors. The caller supplies the agreed reservation.
use crate::card::{Card, Gone, Lane, Region, Slot};
use sha2::{Digest, Sha256};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Held {
    pub made: u64,
    pub identifiable: bool,
}
impl Held {
    // Release: a raw answer can follow its maker through one change of owner.
    pub fn may_release(self, owner: u64, previous: u64) -> bool {
        self.made != 0 && (self.identifiable || self.made == owner || self.made == previous)
    }
}

/// The digest names an immutable copy, including the held queue and disk ends.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Head {
    pub owner: u64,
    pub save: u64,
    pub sent: u64,
    pub digest: [u8; 32],
}
impl Head {
    // Newer
    fn rank(self) -> (u64, u64, u64) {
        (self.owner, self.save, self.sent)
    }
    fn valid(self) -> bool {
        self.owner != 0 && self.digest != [0; 32]
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Source {
    Save,
    Exact(Head),
    Own(Head),
}

#[derive(Clone, Copy, Debug)]
pub struct Request {
    pub machine: u64,
    pub expected_epoch: u64,
    pub destination: u64,
    pub boot: u64,
    /// Index of this writer in the agreed directory.
    pub slot: usize,
    pub copy: Source,
    /// Boot with empty memory at this index. It is never a vote in this group.
    pub empty: Option<usize>,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Owner {
    pub machine: u64,
    pub epoch: u64,
    pub lane: Lane,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Grant {
    pub(crate) owner: Owner,
    pub(crate) prepared: u8,
    pub(crate) accepted: u8,
}
impl Grant {
    pub fn owner(&self) -> Owner {
        self.owner
    }
    pub fn votes(&self) -> (u8, u8) {
        (self.prepared, self.accepted)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Won {
    pub grant: Grant,
    pub from: Head,
    pub source: Source,
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Refused {
    Lost(u64),
    CannotSay,
    SlotsExhausted(usize),
    NoManifest,
    MissingPage(usize),
    Repair(usize),
    OtherDisk,
    NotNamed,
}
impl std::fmt::Display for Refused {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Lost(n) => write!(f, "lost to owner {n}"),
            Self::CannotSay => f.write_str("cannot determine the owner"),
            Self::NoManifest => f.write_str("no matching agreed save manifest"),
            Self::MissingPage(i) => write!(f, "no matching copy of page {i}"),
            Self::Repair(n) => write!(f, "cannot rebuild memory {n}"),
            Self::OtherDisk => f.write_str("the state does not go on from the disk in the pool"),
            Self::NotNamed => f.write_str(
                "the cluster's record does not name this server as the one that has the disk open",
            ),
            Self::SlotsExhausted(n) => write!(
                f,
                "none of the {n} places of this group is for this start of Linux and this owner number. Stop and agree a new generation before retrying"
            ),
        }
    }
}
pub type Outcome = Result<Won, Refused>;

/// Success acknowledges the completed effect. In particular start must check
/// the floor while opening, never just before calling the opener.
pub trait Receiver {
    fn hush(&mut self, grant: &Grant) -> Result<(), Refused>;
    fn fence(&mut self, grant: &Grant) -> Result<(), Refused>;
    fn saved(&self, _grant: &Grant) -> Result<Option<Head>, Refused> {
        Ok(None)
    }
    /// The state is whole in two memories when this returns, with the disk's batches that the pool lacks. So who
    /// comes after this writer finds what the acceptance names.
    fn restore(&mut self, grant: &Grant, source: Source, head: Head) -> Result<(), Refused>;
    /// Adds one batch to the pool. Says whether the disk is the chosen one now.
    fn put_disk(&mut self, grant: &Grant, head: Head) -> Result<bool, Refused>;
    fn start(&mut self, grant: &Grant, head: Head) -> Result<(), Refused>;
}

// Reconnect, Land: immutable fields per attempt. No late write can clear a
// higher promise or replace an accepted head. Zero means a never-used field.
const FIELD: usize = 96;
const MOST: usize = (65536 / FIELD - 1) / 2;
// Another claimant writes two fields of a memory for one owner number, so of five readings one lies beside the writes of two
// other claimants. A memory that is still not at rest after them gives no vote.
const READINGS: usize = 5;

/// The memory of one group of voters. It has a place for each owner number that each writer can claim: the numbers
/// after the initial one, `attempts` of them. A claim that failed or was cut off keeps its place, and the same writer
/// goes on under the next number.
pub struct Book {
    region: Region,
    writers: Vec<Lane>,
    attempts: usize,
    identity: [u8; 32],
    initial: Head,
}

fn stamp(id: &[u8; 32], voter: usize, index: usize, field: &mut [u8]) {
    let mut hash = Sha256::new();
    hash.update(id);
    hash.update((voter as u64).to_le_bytes());
    hash.update((index as u64).to_le_bytes());
    hash.update(&field[..64]);
    field[64..].copy_from_slice(&hash.finalize());
}

fn number(b: &[u8]) -> u64 {
    u64::from_le_bytes(b[..8].try_into().unwrap())
}
struct Reading {
    high: Head,
    other: u64,
    mine: [u64; 2],
}

impl Book {
    pub fn new(
        machine: u64,
        generation: u64,
        writers: Vec<Lane>,
        attempts: usize,
        initial: Head,
    ) -> Result<Self, Gone> {
        let places = writers.len().checked_mul(attempts);
        if machine == 0
            || generation == 0
            || !initial.valid()
            || !places.is_some_and(|n| (1..=MOST).contains(&n))
            || initial.owner.checked_add(attempts as u64).is_none()
            || writers
                .iter()
                .enumerate()
                .any(|(i, l)| l.writer == 0 || l.boot == 0 || writers[..i].contains(l))
        {
            return Err(Gone::Configuration);
        }
        let mut hash = Sha256::new();
        for n in [
            machine,
            generation,
            initial.owner,
            initial.save,
            initial.sent,
            attempts as u64,
        ] {
            hash.update(n.to_le_bytes());
        }
        hash.update(initial.digest);
        for l in &writers {
            hash.update(l.writer.to_le_bytes());
            hash.update(l.boot.to_le_bytes());
        }
        Ok(Self {
            region: Region {
                machine,
                generation,
                slot: Slot::Votes,
            },
            writers,
            attempts,
            identity: hash.finalize().into(),
            initial,
        })
    }
    pub fn bytes(&self) -> usize {
        (1 + 2 * self.places()) * FIELD
    }
    fn places(&self) -> usize {
        self.writers.len() * self.attempts
    }
    fn place(&self, writer: usize, epoch: u64) -> Option<usize> {
        let nth = usize::try_from(epoch.checked_sub(self.initial.owner + 1)?).ok()?;
        (writer < self.writers.len() && nth < self.attempts).then(|| writer * self.attempts + nth)
    }
    fn field(&self, voter: usize, index: usize, epoch: u64, head: Option<Head>) -> [u8; FIELD] {
        let mut b = [0; FIELD];
        b[..8].copy_from_slice(&epoch.to_le_bytes());
        if let Some(h) = head {
            b[8..16].copy_from_slice(&h.save.to_le_bytes());
            b[16..24].copy_from_slice(&h.sent.to_le_bytes());
            b[24..56].copy_from_slice(&h.digest);
        }
        stamp(&self.identity, voter, index, &mut b);
        b
    }
    // Init only, while provisioning a fresh group. Never call on restart.
    pub fn initialize(&self, voter: usize, card: &mut dyn Card, lane: Lane) -> Result<(), Gone> {
        if voter >= 3 || card.read(self.region, lane, 0, self.bytes())? != vec![0; self.bytes()] {
            return Err(Gone::Configuration);
        }
        let h = self.field(voter, 0, self.initial.owner, Some(self.initial));
        card.write(self.region, lane, 0, &h)?;
        card.check_page(self.region, lane, 0, &h)
    }
    fn write(
        &self,
        voter: usize,
        card: &mut dyn Card,
        a: &Attempt,
        accept: bool,
    ) -> Result<(), Gone> {
        let o = a.grant.owner;
        let index = 1 + 2 * a.place + usize::from(accept);
        let off = index * FIELD;
        let b = self.field(voter, index, o.epoch, accept.then_some(a.high));
        if card.read(self.region, o.lane, off, FIELD)? != [0; FIELD] {
            return Err(Gone::Changed);
        }
        card.write(self.region, o.lane, off, &b)
    }
    fn scan(&self, voter: usize, card: &mut dyn Card, a: &Attempt) -> Result<Reading, Gone> {
        let mut seen = Err(Gone::Changed);
        for _ in 0..READINGS {
            seen = self.reading(voter, card, a);
            if !matches!(seen, Err(Gone::Changed)) {
                break;
            }
        }
        seen
    }
    // LookPrep, LookAcc: one stable scan including our own lane. A zero
    // header, a different directory or any damaged field spoils this vote.
    fn reading(&self, voter: usize, card: &mut dyn Card, a: &Attempt) -> Result<Reading, Gone> {
        let lane = a.grant.owner.lane;
        let bytes = card.read(self.region, lane, 0, self.bytes())?;
        if bytes.len() != self.bytes() {
            return Err(Gone::Changed);
        }
        card.check_page(self.region, lane, 0, &bytes)?;
        if bytes[..FIELD] != self.field(voter, 0, self.initial.owner, Some(self.initial)) {
            return Err(Gone::Stale);
        }
        let mut r = Reading {
            high: self.initial,
            other: 0,
            mine: [0; 2],
        };
        for (i, pair) in bytes[FIELD..]
            .as_chunks::<{ 2 * FIELD }>()
            .0
            .iter()
            .enumerate()
        {
            let epoch = self.initial.owner + 1 + (i % self.attempts) as u64;
            let mut fields = [0; 2];
            for (j, part) in pair.as_chunks::<FIELD>().0.iter().enumerate() {
                if *part == [0; FIELD] {
                    continue;
                }
                let head = (j == 1).then(|| Head {
                    owner: epoch,
                    save: number(&part[8..]),
                    sent: number(&part[16..]),
                    digest: part[24..56].try_into().unwrap(),
                });
                if self.field(voter, 1 + 2 * i + j, epoch, head) != *part {
                    return Err(Gone::Changed);
                }
                fields[j] = epoch;
                if let Some(h) = head {
                    if !h.valid() || (h.rank() == r.high.rank() && h != r.high) {
                        return Err(Gone::Changed);
                    }
                    if h.rank() > r.high.rank() {
                        r.high = h;
                    }
                }
            }
            if i == a.place {
                r.mine = fields;
                if fields[1] != 0
                    && bytes[(2 + 2 * i) * FIELD..(3 + 2 * i) * FIELD]
                        != self.field(voter, 2 + 2 * i, a.grant.owner.epoch, Some(a.high))
                {
                    return Err(Gone::Changed);
                }
            } else {
                r.other = r.other.max(fields[0]).max(fields[1]);
            }
        }
        Ok(r)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Hear,
    WritePrep,
    LookPrep,
    Hush,
    Fence,
    Restore,
    WriteAcc,
    LookAcc,
    PutDisk,
    Start,
    Done,
}

pub struct Attempt<'a> {
    book: &'a Book,
    req: Request,
    place: usize,
    grant: Grant,
    high: Head,
    source: Source,
    action: Action,
    next: usize,
    order: [usize; 3],
    heard: u8,
    result: Option<Outcome>,
}
impl<'a> Attempt<'a> {
    // Claim, including Back: a new reservation always has a higher number.
    pub fn new(book: &'a Book, req: Request, order: [usize; 3]) -> Result<Self, Refused> {
        let lane = Lane {
            writer: req.destination,
            boot: req.boot,
        };
        let epoch = req
            .expected_epoch
            .checked_add(1)
            .ok_or(Refused::CannotSay)?;
        let mut sorted = order;
        sorted.sort_unstable();
        if sorted != [0, 1, 2]
            || req.machine != book.region.machine
            || req.expected_epoch < book.initial.owner
            || req.empty.is_some_and(|n| n >= 3)
            || book.writers.get(req.slot).is_some_and(|w| *w != lane)
        {
            return Err(Refused::CannotSay);
        }
        let place = book
            .place(req.slot, epoch)
            .ok_or(Refused::SlotsExhausted(book.places()))?;
        let owner = Owner {
            machine: req.machine,
            epoch,
            lane,
        };
        Ok(Self {
            book,
            req,
            place,
            grant: Grant {
                owner,
                prepared: 0,
                accepted: 0,
            },
            high: book.initial,
            source: Source::Save,
            action: if req.empty.is_some() {
                Action::Hear
            } else {
                Action::WritePrep
            },
            next: 0,
            order,
            heard: 0,
            result: None,
        })
    }
    pub fn action(&self) -> Action {
        self.action
    }
    pub fn voter(&self) -> Option<usize> {
        self.order.get(self.next).copied()
    }
    pub fn step(
        &mut self,
        mem: &mut [Option<&mut dyn Card>; 3],
        gate: &mut dyn Receiver,
    ) -> Option<Outcome> {
        if self.result.is_none() {
            match self.advance(self.book, mem, gate) {
                Err(e) => self.result = Some(Err(e)),
                Ok(Action::Done) => {
                    self.result = Some(Ok(Won {
                        grant: self.grant,
                        from: self.high,
                        source: self.source,
                    }))
                }
                Ok(a) => self.action = a,
            }
            if self.result.is_some() {
                self.action = Action::Done
            }
        }
        self.result
    }
    fn advance(
        &mut self,
        book: &Book,
        mem: &mut [Option<&mut dyn Card>; 3],
        gate: &mut dyn Receiver,
    ) -> Result<Action, Refused> {
        use Action::*;
        let epoch = self.grant.owner.epoch;
        let unknown = Refused::CannotSay;
        let a = self.action;
        Ok(match a {
            // OneWay2 Boot, Hear. Doors LoseMem still excludes the empty
            // memory. Both peers must be readable before the writer acts.
            Hear => {
                let n = self.voter().ok_or(unknown)?;
                self.next += 1;
                if Some(n) != self.req.empty {
                    book.scan(n, mem[n].as_deref_mut().ok_or(unknown)?, self)
                        .map_err(|_| unknown)?;
                    self.heard += 1;
                }
                if self.heard == 2 {
                    self.next = 0;
                    WritePrep
                } else {
                    Hear
                }
            }
            WritePrep | WriteAcc => {
                let n = self.voter().ok_or(unknown)?;
                let acc = a == WriteAcc;
                if Some(n) != self.req.empty
                    && mem[n]
                        .as_deref_mut()
                        .is_some_and(|c| book.write(n, c, self, acc).is_ok())
                {
                    if acc { LookAcc } else { LookPrep }
                } else {
                    self.next += 1;
                    a
                }
            }
            LookPrep | LookAcc => {
                let n = self.voter().ok_or(unknown)?;
                self.next += 1;
                let acc = a == LookAcc;
                let retry = if acc { WriteAcc } else { WritePrep };
                let Some(r) = mem[n]
                    .as_deref_mut()
                    .and_then(|c| book.scan(n, c, self).ok())
                else {
                    return Ok(retry);
                };
                if r.other > epoch || (!acc && r.other == epoch) {
                    return Err(Refused::Lost(r.other));
                }
                if r.mine[usize::from(acc)] != epoch || (acc && r.mine[0] != epoch) {
                    return Ok(retry);
                }
                if !acc {
                    if r.high.rank() == self.high.rank() && r.high != self.high {
                        return Err(unknown);
                    }
                    if r.high.rank() > self.high.rank() {
                        self.high = r.high;
                    }
                }
                let votes = if acc {
                    &mut self.grant.accepted
                } else {
                    &mut self.grant.prepared
                };
                *votes |= 1 << n;
                if votes.count_ones() < 2 {
                    retry
                } else if acc {
                    // Before two memories have the state, what goes to the pool could belong to no chosen one.
                    PutDisk
                } else {
                    Hush
                }
            }
            Hush => {
                gate.hush(&self.grant)?;
                Fence
            }
            Fence => {
                gate.fence(&self.grant)?;
                // The owner could publish until the fence, even after preparation.
                if let Some(h) = gate.saved(&self.grant)? {
                    if !h.valid()
                        || h.owner >= epoch
                        || (h.rank() == self.high.rank() && h != self.high)
                    {
                        return Err(unknown);
                    }
                    if h.rank() > self.high.rank() {
                        self.high = h;
                    }
                }
                Restore
            }
            Restore => {
                // CanOwn and CanExact compare the stopped copy's original
                // number, never the number of the unfinished reservation.
                if let Source::Own(h) | Source::Exact(h) = self.req.copy {
                    if !h.valid() || h.owner >= epoch {
                        return Err(unknown);
                    }
                    if h.owner >= self.high.owner {
                        if h.rank() < self.high.rank() {
                            return Err(unknown);
                        }
                        self.high = h;
                        self.source = self.req.copy;
                    }
                }
                gate.restore(&self.grant, self.source, self.high)?;
                self.next = 0;
                WriteAcc
            }
            PutDisk => {
                if gate.put_disk(&self.grant, self.high)? {
                    Start
                } else {
                    PutDisk
                }
            }
            Start => {
                gate.start(&self.grant, self.high)?;
                Done
            }
            Done => return Err(unknown),
        })
    }
}

/// A lost or uncertain claim gives no authority to run.
pub fn claim(
    book: &Book,
    request: Request,
    mem: &mut [Option<&mut dyn Card>; 3],
    receiver: &mut dyn Receiver,
) -> Outcome {
    let mut attempt = Attempt::new(book, request, [0, 1, 2])?;
    loop {
        if let Some(result) = attempt.step(mem, receiver) {
            return result;
        }
    }
}
