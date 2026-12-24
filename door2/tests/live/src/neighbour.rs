// SPDX-License-Identifier: Apache-2.0
//! Runs on the neighbour. It keeps the saves of the source's machine in its own memory and in that of the third
//! server, which it reaches through the rig's SSH streams. When it is told that the source is gone it asks for the
//! vote, and with the vote it starts the machine and goes on saving it under the new owner number.
use crate::machine::{Cutter, Failed, Image, Machine};
use door2::{
    card::{Card, Gone, Lane, Local, Region, Slot},
    receiver::{Door, Host, Image as Agreed, Pool, Tail},
    recover::Checked,
    save::{PAGE, Saver, Written, space},
    vote::*,
};
use std::io::{self, Read, Write};
use std::path::Path;
use tokio::{runtime::Handle, task::block_in_place};

const POOL: &str = "/run/door2-pool";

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

// The rig itself looks at the fence whether the source stands still or is off.
struct Rig {
    initial: Option<Agreed>,
}
impl Host for Rig {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn drain(&mut self, o: Owner) -> Result<(), Refused> {
        send(b'F', &[o.epoch], &[]);
        if read::<1>() != [1] {
            return Err(Refused::CannotSay);
        }
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Agreed, Refused> {
        self.initial.take().ok_or(Refused::CannotSay)
    }
    // No cluster runs in this trial, and the machine's disk is not in the pool.
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
}

/// The machine's bytes as the saves hold them. It has no batches, and what waits to leave is in its bytes.
fn sealed(bytes: Vec<u8>) -> Agreed {
    let len = bytes.len().next_multiple_of(PAGE) + PAGE;
    Agreed::new(bytes, &Tail::default(), &[], len).unwrap()
}

/// Says whether the save holds what the rig heard.
fn is_in(save: &[u8]) -> io::Result<()> {
    let mut heard = vec![0; number() as usize];
    io::stdin().read_exact(&mut heard)?;
    let found = save.windows(heard.len()).any(|part| part == heard);
    send(b'H', &[found.into()], &[]);
    Ok(())
}

/// What this trial is to show.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    TakeOver,
    /// The third server does not answer: this one has its own voice alone.
    Alone,
    /// One bit of the memory changes between the recovery and the start.
    Changed,
}

pub async fn run(programs: &Path, kind: Kind) -> Result<(), Failed> {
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
    io::stdin().read_exact(&mut bytes)?;
    let initial = sealed(bytes.clone());
    let book = Book::new(
        id,
        1,
        lanes.to_vec(),
        lanes.len(),
        initial.head(id, 1, 0, 0),
    )
    .unwrap();
    let size = space(initial.bytes().len()).unwrap();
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
    let pool = Pool::create(Path::new(POOL), 4096, 1).unwrap();
    let mut rig = Rig {
        initial: Some(initial),
    };
    let old = claim(
        &book,
        request(0),
        &mut [None, Some(&mut votes), Some(&mut other)],
        &mut Door::new(&pool, &mut rig, [&mut local, &mut remote], 1),
    )
    .unwrap();
    let mut saver = Saver::new(&pool, &old.grant).unwrap();
    let word = |b: &[u8]| u64::from_le_bytes(b[..8].try_into().unwrap());
    let last = loop {
        let (owner, instant) = (word(&bytes), word(&bytes[8..]));
        assert_eq!(old.grant.owner().epoch, owner);
        let mem: [&mut dyn Card; 2] = [&mut local, &mut remote];
        let image = sealed(bytes);
        let a = saver
            .publish(&pool, mem, instant, &image, Written::All)
            .unwrap();
        assert_eq!(pool.agreed(id).unwrap(), Some(a));
        bytes = image.into_bytes();
        bytes.truncate(len);
        send(b'O', &[owner, a.number()], &a.digest());
        match read::<1>() {
            [b'T'] => break a,
            [b'S'] => io::stdin().read_exact(&mut bytes)?,
            _ => panic!("missing next action"),
        }
    };
    // Open the record of the vote anew. What was sent last is not used for the recovery.
    drop(pool);
    remote.snapshot = None;
    let pool = Pool::open(Path::new(POOL)).unwrap();
    let refused = |why: String| send(b'X', &[why.len() as u64], why.as_bytes());
    if kind == Kind::Alone {
        // The image is whole, and the vote is all that is missing.
        let image = sealed(bytes);
        assert!(last.check(&mut local, 0, lanes[1], image.bytes()).is_ok());
        let lost = claim(
            &book,
            request(1),
            &mut [None, Some(&mut votes), None],
            &mut Door::new(&pool, &mut rig, [&mut local, &mut remote], 1),
        );
        let why = lost.expect_err("one voice of three won the vote");
        // The source still holds its vote, and this server has only the image.
        let mut sources = old;
        sources.from.digest = last.digest();
        let start = Checked::new(&pool, &sources, &image)
            .and_then(|image| image.start(&pool, &sources, lanes[1], |_| ()));
        refused(match start {
            Ok(()) => return Err("a start without this server's vote was let through".into()),
            Err(start) => format!("the vote: {why}, the start: {start}"),
        });
        return Ok(());
    }
    drop(bytes);
    let (won, mut recovered) = {
        let mut door = Door::new(&pool, &mut rig, [&mut local, &mut remote], 1);
        let mem: &mut [Option<&mut dyn Card>; 3] = &mut [None, Some(&mut votes), Some(&mut other)];
        let won = claim(&book, request(1), mem, &mut door).unwrap();
        (won, door.image().unwrap().bytes().to_vec())
    };
    assert_eq!(
        (won.from.digest, won.from.save),
        (last.digest(), last.number())
    );
    assert!(pool.session(&old.grant).is_err());
    if kind == Kind::Changed {
        let middle = recovered.len() / 2;
        recovered[middle] ^= 1;
    }
    let recovered = Agreed::from_bytes(recovered).unwrap();
    let owner = won.grant.owner().epoch;
    let began = std::time::Instant::now();
    // The pool stays locked until the machine runs and the network knows where.
    let started = Checked::new(&pool, &won, &recovered).and_then(|image| {
        image.start(&pool, &won, lanes[1], |saved| {
            if kind != Kind::TakeOver {
                return Err("a changed image was let through".into());
            }
            let image = Image::from_bytes(saved.state())?;
            assert_eq!(
                (image.owner, image.instant),
                (won.from.owner, won.from.save)
            );
            let (name, take) = (owner.to_string(), image.take.clone());
            let start = Machine::start(programs, &name, take, Some(&image));
            let machine = block_in_place(|| Handle::current().block_on(start))?;
            crate::network::announce(&image.take)?;
            Ok::<_, Failed>((machine, image.take))
        })
    });
    let (mut machine, take) = match started {
        Ok(started) => started?,
        Err(why) => {
            refused(why.to_string());
            return Ok(());
        }
    };
    eprintln!(
        "the machine runs here {} ms after the vote",
        began.elapsed().as_millis()
    );
    send(b'T', &[owner, won.from.save], &won.from.digest);

    // From here on this server is the source, with one neighbour left.
    let mut cutter = Cutter::new(owner, take)?;
    let mut saver = Saver::new(&pool, &won.grant).unwrap();
    // The last save whose gate was opened. Nothing has left this server before the first.
    let mut opened = Vec::new();
    loop {
        machine.runs()?;
        match read::<1>() {
            [b'L'] => send(b'L', &[cutter.look().await?.waiting()], &[]),
            [b'S'] => {
                let image = cutter.cut().await?;
                let instant = image.instant;
                let image = sealed(image.to_bytes()?);
                let mem: [&mut dyn Card; 2] = [&mut local, &mut remote];
                let a = saver
                    .publish(&pool, mem, instant, &image, Written::All)
                    .map_err(|why| format!("the save was not agreed: {why:?}"))?;
                send(b'O', &[owner, a.number()], &a.digest());
                // The rig looks first whether something of the machine came out too early.
                loop {
                    match read::<1>() {
                        [1] => break,
                        [b'H'] => is_in(&opened)?,
                        _ => return Err("the rig ends the trial".into()),
                    }
                }
                cutter.leave(a.number()).await?;
                opened = image.into_bytes();
                send(b'o', &[], &[]);
            }
            [b'H'] => is_in(&opened)?,
            [b'E'] => return Ok(()),
            _ => return Err("an unknown order".into()),
        }
    }
}
