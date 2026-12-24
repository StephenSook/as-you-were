// SPDX-License-Identifier: Apache-2.0
//! Runs in the neighbour. Its peer serves RAM over the rig's SSH streams.
use door2::{
    card::{Card, Gone, Lane, Local, Region, Slot},
    receiver::{Door, Host, Image, Pool},
    save::{Saver, Written, space},
    vote::*,
};
use std::io::{self, Read, Write};

fn send(tag: u8, nums: &[u64], payload: &[u8]) {
    let mut out = io::stdout().lock();
    out.write_all(&[tag]).unwrap();
    for n in nums {
        out.write_all(&n.to_le_bytes()).unwrap()
    }
    out.write_all(payload).unwrap();
    out.flush().unwrap();
}
fn read<const N: usize>() -> [u8; N] {
    let mut b = [0; N];
    io::stdin().read_exact(&mut b).unwrap();
    b
}
fn number() -> u64 {
    u64::from_le_bytes(read())
}

// Only this one connection writes the remote memory. Read a sealed slot
// twice over SSH. Discard the view before takeover and on every write.
struct Peer {
    size: usize,
    snapshot: Option<(usize, Vec<u8>)>,
}
impl Peer {
    fn fetch(&self, slot: Slot, at: usize, len: usize) -> Vec<u8> {
        send(b'R', &[slot as u64, at as u64, len as u64], &[]);
        let mut b = vec![0; len];
        io::stdin().read_exact(&mut b).unwrap();
        b
    }
}
impl Card for Peer {
    fn write(&mut self, r: Region, _: Lane, at: usize, b: &[u8]) -> Result<(), Gone> {
        self.snapshot = None;
        send(b'W', &[r.slot as u64, at as u64, b.len() as u64], b);
        Ok(())
    }
    fn read(&mut self, r: Region, _: Lane, at: usize, len: usize) -> Result<Vec<u8>, Gone> {
        if r.slot == Slot::Votes {
            return Ok(self.fetch(r.slot, at, len));
        }
        let base = at / self.size * self.size;
        if self.snapshot.as_ref().is_none_or(|(off, _)| *off != base) {
            let b = self.fetch(r.slot, base, self.size);
            if self.fetch(r.slot, base, self.size) != b {
                return Err(Gone::Changed);
            }
            self.snapshot = Some((base, b));
        }
        let data = &self.snapshot.as_ref().unwrap().1;
        Ok(data[at - base..at - base + len].to_vec())
    }
    fn close(&mut self, _: u64, _: u64) -> Result<(), Gone> {
        Err(Gone::Refused)
    }
}

// The trial only issues UDP replies. The coordinator checks the source
// server's actual run state at the fence. There is no TCP route handoff.
struct Caller {
    initial: Option<Image>,
    allowed: Option<Owner>,
}
impl Host for Caller {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        self.allowed = None;
        Ok(())
    }
    fn drain(&mut self, o: Owner) -> Result<(), Refused> {
        send(b'F', &[o.epoch], &[]);
        if read::<1>() != [1] {
            return Err(Refused::CannotSay);
        }
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        self.initial.take().ok_or(Refused::CannotSay)
    }
    fn attach(&mut self, o: Owner) -> Result<(), Refused> {
        self.allowed = Some(o);
        Ok(())
    }
}

fn main() {
    let id = number();
    let lanes = [1, 2].map(|writer| Lane {
        writer,
        boot: number(),
    });
    let request = |slot: usize| Request {
        machine: id,
        expected_epoch: 1 + slot as u64,
        destination: lanes[slot].writer,
        boot: lanes[slot].boot,
        slot,
        copy: Source::Save,
        empty: None,
    };
    let len = number() as usize;
    assert!((1..=1 << 30).contains(&len));
    let mut bytes = vec![0; len];
    io::stdin().read_exact(&mut bytes).unwrap();
    let initial = Image {
        state: bytes.clone(),
        disk: vec![],
        held: vec![],
    };
    let book = Book::new(id, 1, lanes.to_vec(), initial.head(id, 1, 0, 0)).unwrap();
    let size = space(len).unwrap();
    send(b'N', &[book.bytes() as u64, size as u64], &[]);
    let peer = |size| Peer {
        size,
        snapshot: None,
    };
    let mut other = peer(book.bytes());
    let mut remote = peer(size / 2);
    let mut local = Local::new(id, 1, lanes, &[], &[], size).unwrap();
    let mut votes = Local::new(id, 1, lanes, &[], &[], book.bytes()).unwrap();
    book.initialize(1, &mut votes, lanes[0]).unwrap();
    book.initialize(2, &mut other, lanes[0]).unwrap();
    let pool = Pool::create(std::path::Path::new("/run/door2-pool"), 4096, 1).unwrap();
    let mut caller = Caller {
        initial: Some(initial),
        allowed: None,
    };
    let old = claim(
        &book,
        request(0),
        &mut [None, Some(&mut votes), Some(&mut other)],
        &mut Door::new(&pool, &mut caller),
    )
    .unwrap();
    let mut saver = Saver::new(&pool, &old.grant, 1, len).unwrap();
    let word = |b: &[u8]| u64::from_le_bytes(b[..8].try_into().unwrap());
    let last = loop {
        let owner = word(&bytes);
        let instant = word(&bytes[8..]);
        assert_eq!(caller.allowed, Some(old.grant.owner()));
        assert_eq!(old.grant.owner().epoch, owner);
        let a = saver
            .publish(
                &pool,
                [&mut local, &mut remote],
                instant,
                &bytes,
                Written::All,
            )
            .unwrap();
        assert_eq!(pool.agreed(id).unwrap(), Some(a));
        send(b'O', &[owner, a.number()], &a.digest());
        match read::<1>() {
            [b'T'] => break a,
            [b'S'] => io::stdin().read_exact(&mut bytes).unwrap(),
            _ => panic!("missing next action"),
        }
    };
    // Reopen the recorded vote. Do not use the captured bytes for recovery.
    drop(bytes);
    drop(pool);
    remote.snapshot = None;
    let pool = Pool::open(std::path::Path::new("/run/door2-pool")).unwrap();
    let mut new = Door::new(&pool, &mut caller).with_saves([&mut local, &mut remote]);
    let won = claim(
        &book,
        request(1),
        &mut [None, Some(&mut votes), Some(&mut other)],
        &mut new,
    )
    .unwrap();
    let recovered = &new.image().unwrap().state;
    assert_eq!(won.from.digest, last.digest());
    assert_eq!(won.from.save, word(&recovered[8..]));
    assert_eq!(won.from.owner, word(recovered));
    assert!(pool.session(&old.grant).is_err());
    pool.session(&won.grant).unwrap();
    // The worker has no order to install this image on the neighbour yet.
    send(
        b'T',
        &[won.grant.owner().epoch, won.from.save],
        &won.from.digest,
    );
}
