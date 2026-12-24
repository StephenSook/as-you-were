// SPDX-License-Identifier: Apache-2.0
use door2::{
    card::{Card, Gone, Lane, Local, Region, Slot},
    receiver::{Door, Host, Image, Name, Pool, Tail},
    recover::{Checked, NotStarted},
    save::{Agreed, Failure, PAGE, Saver, Written, space},
    vote::*,
    wire::{Client, SendFrame},
};
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
    sync::mpsc::{RecvTimeoutError, Sender, channel},
    time::Duration,
};

/// One number per directory this test process makes, so two threads never pick the same name.
static NEXT_DIR: AtomicU64 = AtomicU64::new(0);

const LANES: [Lane; 3] = [
    Lane {
        writer: 1,
        boot: 10,
    },
    Lane {
        writer: 2,
        boot: 11,
    },
    Lane {
        writer: 3,
        boot: 12,
    },
];
/// The state of a machine without a disk, and the image that holds it.
const STATE: usize = 3 * PAGE + 5;
const SIZE: usize = STATE + REST;
const REST: usize = 72;
const SAVES: Region = Region {
    machine: 1,
    generation: 9,
    slot: Slot::Saves,
};

struct Start(usize);
impl Host for Start {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn drain(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        Ok(initial(self.0))
    }
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
}
fn initial(len: usize) -> Image {
    Image::new(vec![1], &Tail::default(), &[], len).unwrap()
}
fn image(state: &[u8]) -> Image {
    Image::new(state.to_vec(), &Tail::default(), &[], state.len() + REST).unwrap()
}
fn request(slot: usize) -> Request {
    Request {
        machine: 1,
        expected_epoch: slot as u64 + 1,
        slot,
        destination: LANES[slot].writer,
        boot: LANES[slot].boot,
        copy: Source::Save,
        empty: None,
    }
}
struct Memory {
    inner: Local,
    writes: Vec<(usize, usize)>,
    die: Option<usize>,
    flip: Option<usize>,
}
impl Memory {
    fn new(len: usize) -> Self {
        let inner = Local::new(1, 9, LANES, &[], &[], space(len).unwrap()).unwrap();
        Self {
            inner,
            writes: vec![],
            die: None,
            flip: None,
        }
    }
    fn damage(&mut self, at: usize) {
        let mut b = self.inner.read(SAVES, LANES[0], at, 1).unwrap();
        b[0] ^= 1;
        self.inner.write(SAVES, LANES[0], at, &b).unwrap();
    }
}
impl Card for Memory {
    fn read(&mut self, r: Region, l: Lane, off: usize, len: usize) -> Result<Vec<u8>, Gone> {
        self.inner.read(r, l, off, len)
    }
    fn write(&mut self, r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        if self.die == Some(self.writes.len()) {
            return Err(Gone::Reset);
        }
        self.writes.push((off, b.len()));
        self.inner.write(r, l, off, b)?;
        if b.len() == 8
            && b != [0; 8]
            && let Some(at) = self.flip.take()
        {
            self.damage(at);
        }
        Ok(())
    }
    fn close(&mut self, w: u64, b: u64) -> Result<(), Gone> {
        self.inner.close(w, b)
    }
}
struct Dir(PathBuf);
impl Drop for Dir {
    fn drop(&mut self) {
        // A directory that is already gone is no reason to abort the test process in a destructor.
        if let Err(error) = fs::remove_dir_all(&self.0) {
            assert_eq!(error.kind(), std::io::ErrorKind::NotFound, "{error}");
        }
    }
}
struct Rig {
    pool: Pool,
    dir: Dir,
    book: Book,
    votes: [Local; 3],
    mem: [Memory; 2],
    won: Won,
    saver: Saver,
}
fn pair(m: &mut [Memory; 2]) -> [&mut dyn Card; 2] {
    m.each_mut().map(|v| v as &mut dyn Card)
}
impl Rig {
    fn new(len: usize) -> Self {
        let dir = Dir(std::env::temp_dir().join(format!(
            "door-save-{}-{}",
            std::process::id(),
            NEXT_DIR.fetch_add(1, Ordering::Relaxed)
        )));
        let pool = Pool::create(&dir.0, 4096, 1).unwrap();
        let start = initial(len).head(1, 1, 0, 0);
        let book = Book::new(1, 9, LANES.to_vec(), LANES.len(), start).unwrap();
        let mut votes = std::array::from_fn(|i| {
            let mut v = Local::new(1, 9, LANES, &[], &[], book.bytes()).unwrap();
            book.initialize(i, &mut v, LANES[0]).unwrap();
            v
        });
        let mut mem = std::array::from_fn(|_| Memory::new(len));
        let won = claim(
            &book,
            request(0),
            &mut votes.each_mut().map(|m| Some(m as &mut dyn Card)),
            &mut Door::new(&pool, &mut Start(len), pair(&mut mem), 9),
        )
        .unwrap();
        let saver = Saver::new(&pool, &won.grant).unwrap();
        Self {
            pool,
            dir,
            book,
            votes,
            mem,
            won,
            saver,
        }
    }
    fn publish(&mut self, save: u64, state: &[u8], pages: &[usize]) -> Result<Agreed, Failure> {
        self.saver.publish(
            &self.pool,
            pair(&mut self.mem),
            save,
            &image(state),
            Written::Pages(pages),
        )
    }
    fn check(&mut self, a: Agreed, state: &[u8]) {
        let bytes = image(state).into_bytes();
        assert_eq!(self.pool.agreed(1).unwrap(), Some(a));
        for (n, m) in self.mem.iter_mut().enumerate() {
            a.check(m, n, LANES[0], &bytes).unwrap();
            let start = a.offset() + 8;
            for (i, page) in bytes.chunks(PAGE).enumerate() {
                assert_eq!(
                    m.read(SAVES, LANES[0], start + i * PAGE, page.len())
                        .unwrap(),
                    page
                );
            }
            assert_eq!(m.writes.last(), Some(&(a.offset(), 8)));
            assert_eq!(a.offset() % 8, 0);
        }
    }
}

#[test]
fn alternating_slots_preserve_all_bytes_after_failure_and_abandonment() {
    for mode in 0..3 {
        let mut r = Rig::new(SIZE);
        let mut b = vec![1; STATE];
        let first = r.publish(1, &b, &[]).unwrap();
        r.check(first, &b);
        let old = b.clone();
        b[PAGE] = 2;
        match mode {
            0 => {
                let second = r.publish(2, &b, &[1]).unwrap();
                r.check(second, &b);
            }
            1 => {
                r.mem[1].die = Some(r.mem[1].writes.len() + 2);
                assert_eq!(r.publish(2, &b, &[1]), Err(Failure::Mirror(1, Gone::Reset)));
                r.mem[1].die = None;
            }
            _ => {
                r.saver
                    .stage(
                        &r.pool,
                        pair(&mut r.mem),
                        2,
                        &image(&b),
                        Written::Pages(&[1]),
                    )
                    .unwrap();
            }
        }
        for (n, m) in r.mem.iter_mut().enumerate() {
            first.check(m, n, LANES[0], image(&old).bytes()).unwrap();
        }
        if mode != 0 {
            assert_eq!(r.pool.agreed(1).unwrap(), Some(first));
        }
        b[2 * PAGE] = 3;
        for m in &mut r.mem {
            m.writes.clear();
        }
        let third = r.publish(3, &b, &[2]).unwrap();
        r.check(third, &b);
        if mode == 0 {
            assert_eq!(first.offset(), third.offset());
            assert_eq!(
                r.mem[0]
                    .writes
                    .iter()
                    .filter(|(_, len)| *len == PAGE)
                    .count(),
                2
            );
        }
        b[STATE - 1] = 4;
        let fourth = r.publish(4, &b, &[3]).unwrap();
        r.check(fourth, &b);
    }
}

#[test]
fn no_output_on_partial_mirror_and_no_stale_agreement() {
    let mut r = Rig::new(SIZE);
    let b = vec![9; STATE];
    let a = r.publish(1, &b, &[]).unwrap();
    {
        let session = r.pool.session(&r.won.grant).unwrap();
        let mut sink = |_: Name, _: &[u8]| Ok(());
        let mut sender = Client::new(session.owner(), 1, session.channel(&mut sink));
        sender.send(2, 0, 1, b"one").unwrap();
        r.mem[1].die = Some(r.mem[1].writes.len() + 3);
        let half = r.saver.publish(
            &r.pool,
            pair(&mut r.mem),
            2,
            &image(&b),
            Written::Pages(&[]),
        );
        assert_eq!(half, Err(Failure::Mirror(1, Gone::Reset)));
        assert!(
            sender.send(2, 0, 2, b"blocked").is_err(),
            "partial mirror left output open"
        );
    }
    assert_eq!(r.pool.agreed(1).unwrap(), Some(a));
    r.mem[1].die = None;
    let pending = r
        .saver
        .stage(
            &r.pool,
            pair(&mut r.mem),
            3,
            &image(&b),
            Written::Pages(&[]),
        )
        .unwrap();
    let new = r.publish(4, &b, &[]).unwrap();
    assert_eq!(
        r.saver.agree(&r.pool, pair(&mut r.mem), pending),
        Err(Failure::Stale)
    );
    assert_eq!(r.publish(3, &b, &[]), Err(Failure::Stale));
    assert_eq!(r.pool.agreed(1).unwrap(), Some(new));
    drop(r.pool);
    let pool = Pool::open(&r.dir.0).unwrap();
    assert_eq!(pool.agreed(1).unwrap(), Some(new));
}

#[test]
fn torn_word_bit_flip_and_foreign_manifest_never_vote() {
    let mut r = Rig::new(SIZE);
    let b = vec![9; STATE];
    let a = r.publish(1, &b, &[]).unwrap();
    let base = space(SIZE).unwrap() / 2 - a.offset();
    for (i, at) in [
        0,
        8 + PAGE,
        8 + SIZE,
        8 + SIZE + 8,
        8 + SIZE + 16,
        8 + SIZE + 24,
        8 + SIZE + 32,
        8 + SIZE + 40,
        8 + SIZE + 48,
        8 + SIZE + 56,
    ]
    .into_iter()
    .enumerate()
    {
        r.mem[1].flip = Some(base + at);
        let result = r.publish(2 + i as u64, &b, &[1]);
        assert!(
            matches!(result, Err(Failure::Mirror(1, Gone::Changed))),
            "offset {at}: {result:?}"
        );
        assert_eq!(r.pool.agreed(1).unwrap(), Some(a));
    }
    let staged = r
        .saver
        .stage(&r.pool, pair(&mut r.mem), 20, &image(&b), Written::All)
        .unwrap();
    r.mem[0].damage(base + 8);
    assert_eq!(
        r.saver.agree(&r.pool, pair(&mut r.mem), staged),
        Err(Failure::Mirror(0, Gone::Changed))
    );
}

#[test]
fn lost_marks_and_layout_edges() {
    assert!(space(0).is_err());
    assert!(space(usize::MAX).is_err());
    for len in [1usize << 32, 1usize << 33] {
        assert_eq!(space(len).unwrap(), 2 * (len + 64 + 32 * (len / PAGE)));
    }
    for len in [PAGE - 1, PAGE, PAGE + 1, 2048 * PAGE, 2048 * PAGE + 1] {
        let mut r = Rig::new(len);
        let mut b = vec![4; len - REST];
        r.publish(1, &b, &[]).unwrap();
        r.publish(2, &b, &[]).unwrap();
        *b.last_mut().unwrap() = 5;
        let v = r
            .saver
            .publish(&r.pool, pair(&mut r.mem), 3, &image(&b), Written::All)
            .unwrap();
        r.check(v, &b);
        let mut empty = std::array::from_fn(|_| Memory::new(len));
        let mut host = Start(len);
        let mut door = Door::new(&r.pool, &mut host, pair(&mut empty), 9);
        let new = claim(
            &r.book,
            request(1),
            &mut r.votes.each_mut().map(|m| Some(m as &mut dyn Card)),
            &mut door,
        );
        assert_eq!(new, Err(Refused::NoManifest));
        assert!(door.receipt().is_some());
        assert_eq!(r.publish(4, &b, &[]), Err(Failure::Stale));
    }
}

#[test]
fn warm_slot_retry_keeps_pages_on_both_lists() {
    for abandon in [false, true] {
        let mut r = Rig::new(SIZE);
        let mut b = vec![3; STATE];
        r.publish(1, &b, &[]).unwrap();
        let good = r.publish(2, &b, &[]).unwrap();
        b[0] = 4;
        b[PAGE] = 5;
        if abandon {
            r.saver
                .stage(
                    &r.pool,
                    pair(&mut r.mem),
                    3,
                    &image(&b),
                    Written::Pages(&[0, 1]),
                )
                .unwrap();
        } else {
            r.mem[1].die = Some(r.mem[1].writes.len() + 2);
            assert_eq!(
                r.publish(3, &b, &[0, 1]),
                Err(Failure::Mirror(1, Gone::Reset))
            );
            r.mem[1].die = None;
        }
        assert_eq!(r.pool.agreed(1).unwrap(), Some(good));
        b[2 * PAGE] = 6;
        let a = r.publish(4, &b, &[2]).unwrap();
        r.check(a, &b);
        b[3 * PAGE] = 7;
        let a = r.publish(5, &b, &[3]).unwrap();
        r.check(a, &b);
    }
}

#[test]
fn never_reopen_an_older_image_when_the_agreed_save_is_unavailable() {
    let mut r = Rig::new(SIZE);
    r.publish(1, &[2; STATE], &[]).unwrap();
    r.mem = std::array::from_fn(|_| Memory::new(SIZE));
    let mut host = Start(SIZE);
    let mut door = Door::new(&r.pool, &mut host, pair(&mut r.mem), 9);
    let result = claim(
        &r.book,
        request(1),
        &mut r.votes.each_mut().map(|m| Some(m as &mut dyn Card)),
        &mut door,
    );
    assert_eq!(result, Err(Refused::NoManifest));
    assert!(door.image().is_none());
    assert!(r.pool.session(&r.won.grant).is_err());
}

fn take(r: &mut Rig, slot: usize) -> Result<(Won, Vec<u8>), Refused> {
    let mut host = Start(SIZE);
    let mut door = Door::new(&r.pool, &mut host, pair(&mut r.mem), 9);
    let won = claim(
        &r.book,
        request(slot),
        &mut r.votes.each_mut().map(|m| Some(m as &mut dyn Card)),
        &mut door,
    )?;
    Ok((won, door.image().unwrap().state().to_vec()))
}

#[test]
fn recover_one_missing_memory_or_different_bad_pages_and_repair_both() {
    for mode in 0..6 {
        let mut r = Rig::new(SIZE);
        let old = vec![23; STATE];
        let mut b = old.clone();
        r.publish(1, &b, &[]).unwrap();
        b[PAGE] = 99;
        let a = r.publish(2, &b, &[1]).unwrap();
        r.saver
            .stage(&r.pool, pair(&mut r.mem), 3, &image(&old), Written::All)
            .unwrap();
        let off = a.offset();
        match mode {
            0 | 1 => r.mem[mode] = Memory::new(SIZE),
            2 => {
                r.mem[0].damage(off + 8);
                r.mem[1].damage(off + 8 + PAGE);
            }
            3 => r.mem[0].damage(off),
            4 => r.mem[1].damage(off + 8 + SIZE + 24),
            _ => r.mem[0].damage(off + 8 + SIZE + 56),
        }
        let (won, bytes) = take(&mut r, 1).unwrap();
        assert_eq!(bytes, b);
        assert_eq!((won.from.save, won.from.digest), (2, a.digest()));
        for (n, m) in r.mem.iter_mut().enumerate() {
            a.check(m, n, LANES[1], image(&b).bytes()).unwrap();
        }
        assert!(r.pool.session(&r.won.grant).is_err());
        let (again, bytes) = take(&mut r, 2).unwrap();
        assert_eq!((again.from.save, again.from.digest), (2, a.digest()));
        assert_eq!(bytes, b);
    }
}

#[test]
fn recover_names_shared_damage_and_preserves_unique_good_pages() {
    for (at, why) in [
        (0, Refused::NoManifest),
        (8 + SIZE, Refused::NoManifest),
        (8 + SIZE + 8, Refused::NoManifest),
        (8 + SIZE + 24, Refused::NoManifest),
        (8 + PAGE, Refused::MissingPage(1)),
    ] {
        let mut r = Rig::new(SIZE);
        let b = vec![2; STATE];
        let a = r.publish(1, &b, &[]).unwrap();
        for m in &mut r.mem {
            m.damage(a.offset() + at);
            m.writes.clear();
        }
        assert_eq!(take(&mut r, 1), Err(why));
        assert!(r.mem.iter().all(|m| m.writes.is_empty()));
        assert!(r.pool.session(&r.won.grant).is_err());
    }
    let mut r = Rig::new(SIZE);
    let b = vec![7; STATE];
    let a = r.publish(1, &b, &[]).unwrap();
    r.mem[0].damage(a.offset() + 8);
    r.mem[1].damage(a.offset() + 8 + PAGE);
    r.mem[0].die = Some(r.mem[0].writes.len());
    assert_eq!(take(&mut r, 1), Err(Refused::Repair(0)));
    r.mem[0].die = None;
    assert_eq!(take(&mut r, 2).unwrap().1, b);
}

fn start(r: &Rig, won: &Won, slot: usize, state: &[u8]) -> Result<Vec<u8>, NotStarted> {
    let started = |i: &Image| i.state().to_vec();
    Checked::new(&r.pool, won, &image(state))?.start(&r.pool, won, LANES[slot], started)
}

#[test]
fn a_start_needs_this_servers_current_vote_and_the_agreed_image() {
    let mut r = Rig::new(SIZE);
    let original = vec![23; STATE];
    let saved = r.publish(1, &original, &[]).unwrap();
    // The source runs, and its vote is current. It is no vote for the neighbour that has its image.
    let mut sources = r.won;
    sources.from.digest = saved.digest();
    let not = |r: &Rig, w: &Won, n: usize, b: &[u8]| start(r, w, n, b).err();
    assert_eq!(not(&r, &sources, 1, &original), Some(NotStarted::NoVote));
    let (won, mut recovered) = take(&mut r, 1).unwrap();
    assert_eq!(not(&r, &sources, 0, &recovered), Some(NotStarted::NoVote));
    assert_eq!(start(&r, &won, 1, &recovered), Ok(original));
    recovered[STATE / 2] ^= 1;
    assert_eq!(not(&r, &won, 1, &recovered), Some(NotStarted::ChangedImage));
    recovered[STATE / 2] ^= 1;
    assert_eq!(
        not(&r, &won, 1, &recovered[1..]),
        Some(NotStarted::ChangedImage)
    );
    // A later owner has won since. What was recovered before is not started any more.
    take(&mut r, 2).unwrap();
    assert_eq!(not(&r, &won, 1, &recovered), Some(NotStarted::NoVote));
}

#[test]
fn what_changed_after_the_check_of_the_image_is_not_started() {
    let mut r = Rig::new(SIZE);
    r.publish(1, &[23; STATE], &[]).unwrap();
    let (won, recovered) = take(&mut r, 1).unwrap();
    let recovered = image(&recovered);
    let never = |_: &Image| panic!("the machine was started");
    // The new owner has saved the machine again, so this image is behind what is agreed.
    let checked = Checked::new(&r.pool, &won, &recovered).unwrap();
    let mut saver = Saver::new(&r.pool, &won.grant).unwrap();
    let next = image(&[24; STATE]);
    saver
        .publish(&r.pool, pair(&mut r.mem), 2, &next, Written::All)
        .unwrap();
    assert_eq!(
        checked.start(&r.pool, &won, LANES[1], never),
        Err(NotStarted::ChangedImage)
    );
    // Another server has won.
    let mut r = Rig::new(SIZE);
    r.publish(1, &[23; STATE], &[]).unwrap();
    let (won, recovered) = take(&mut r, 1).unwrap();
    let recovered = image(&recovered);
    let checked = Checked::new(&r.pool, &won, &recovered).unwrap();
    take(&mut r, 2).unwrap();
    assert_eq!(
        checked.start(&r.pool, &won, LANES[1], never),
        Err(NotStarted::NoVote)
    );
}

/// Says when the other claimant has resets dropped, and when it stops the machine of the owner before it.
struct Other(Sender<&'static str>);
impl Host for Other {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        self.0.send("hush").map_err(|_| Refused::CannotSay)
    }
    fn drain(&mut self, _: Owner) -> Result<(), Refused> {
        self.0.send("drain").map_err(|_| Refused::CannotSay)
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        Err(Refused::CannotSay)
    }
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
}

#[test]
fn another_claimant_passes_its_fence_only_after_a_start_that_has_begun() {
    let mut r = Rig::new(SIZE);
    r.publish(1, &[23; STATE], &[]).unwrap();
    let (won, recovered) = take(&mut r, 1).unwrap();
    let recovered = image(&recovered);
    let (claims, claimed) = channel();
    let (says, said) = channel();
    let checked = Checked::new(&r.pool, &won, &recovered).unwrap();
    let pool = &r.pool;
    let (book, votes, mem) = (&r.book, &mut r.votes, &mut r.mem);
    let next = std::thread::scope(|scope| {
        let mut other = None;
        checked
            .start(pool, &won, LANES[1], |_| {
                other = Some(scope.spawn(move || {
                    let mut host = Other(says);
                    claims.send(()).unwrap();
                    claim(
                        book,
                        request(2),
                        &mut votes.each_mut().map(|m| Some(m as &mut dyn Card)),
                        &mut Door::new(pool, &mut host, pair(mem), 9),
                    )
                }));
                claimed.recv().unwrap();
                assert_eq!(
                    said.recv_timeout(Duration::from_millis(300)),
                    Err(RecvTimeoutError::Timeout),
                    "the other claimant passed its fence while the machine started"
                );
            })
            .unwrap();
        other.unwrap().join().unwrap().unwrap()
    });
    assert_eq!(said.try_iter().collect::<Vec<_>>(), ["hush", "drain"]);
    assert_eq!(next.grant.owner().epoch, 4);
    assert!(pool.session(&won.grant).is_err());
}
