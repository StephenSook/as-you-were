// SPDX-License-Identifier: Apache-2.0
use door2::card::{Card, Gone, Lane, Local, Region};
use door2::receiver::*;
use door2::save::{Agreed, Saver, Written, space};
use door2::vote::*;
use door2::wire::{Client, Error, Reply, SendFrame};
use std::{
    array,
    cell::RefCell,
    fs,
    os::{fd::AsRawFd, unix::fs::FileExt, unix::net::UnixStream},
    path::{Path, PathBuf},
    process::Command,
    rc::Rc,
    thread,
};

const A: Segment = Segment {
    machine: 1,
    volume: 4,
    index: 0,
    generation: 1,
};
const B: Segment = Segment {
    machine: 2,
    volume: 6,
    index: 1,
    generation: 1,
};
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
/// The owner numbers of a run: 2 to 7.
const NUMBERS: usize = 6;
const LEN: usize = 4096;
type Batches = Vec<Vec<Row>>;
/// The machine's disk after its first batch, and one more for each of `marks`.
fn wrote(seg: Segment, marks: &[u8]) -> Batches {
    let first = Row {
        segment: seg,
        offset: 0,
        bytes: vec![7; 16],
    };
    let rows = marks.iter().map(|&x| row(seg, x));
    std::iter::once(first)
        .chain(rows)
        .map(|r| vec![r])
        .collect()
}
fn end(batches: &Batches) -> End {
    batches
        .iter()
        .fold(End::default(), |end, rows| end.then(rows))
}
fn with(state: Vec<u8>, batches: Batches, place: Option<u64>) -> Image {
    let held = place.map(|place| Frame {
        held: Held {
            made: 1,
            identifiable: false,
        },
        queue: 2,
        place,
        bytes: vec![1],
    });
    let disk = Tail {
        after: End::default(),
        batches,
    };
    Image::new(state, &disk, held.as_slice(), LEN).unwrap()
}
fn after(batches: Batches) -> Image {
    with(vec![9; 40], batches, Some(7))
}
fn image(seg: Segment) -> Image {
    after(wrote(seg, &[]))
}
/// A memory that every server of the group reaches.
#[derive(Clone)]
struct Shared(Rc<RefCell<Local>>);
impl Card for Shared {
    fn read(&mut self, r: Region, l: Lane, off: usize, len: usize) -> Result<Vec<u8>, Gone> {
        self.0.borrow_mut().read(r, l, off, len)
    }
    fn write(&mut self, r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        self.0.borrow_mut().write(r, l, off, b)
    }
    fn close(&mut self, w: u64, b: u64) -> Result<(), Gone> {
        self.0.borrow_mut().close(w, b)
    }
}
type Saves = [Shared; 2];
fn cards(saves: &mut Saves) -> [&mut dyn Card; 2] {
    saves.each_mut().map(|c| c as &mut dyn Card)
}
struct Rig {
    book: Book,
    c: [Local; 3],
    saves: Saves,
    seg: Segment,
    hushed: u64,
    die: bool,
}
impl Rig {
    fn new(seg: Segment) -> Self {
        let book = Book::new(
            seg.machine,
            1,
            LANES.to_vec(),
            NUMBERS,
            image(seg).head(seg.machine, 1, 5, 0),
        )
        .unwrap();
        let c = array::from_fn(|n| {
            let mut m = Local::new(seg.machine, 1, LANES, &[], &[], book.bytes()).unwrap();
            book.initialize(n, &mut m, LANES[0]).unwrap();
            m
        });
        let saves = array::from_fn(|_| {
            let m = Local::new(seg.machine, 1, LANES, &[], &[], space(LEN).unwrap());
            Shared(Rc::new(RefCell::new(m.unwrap())))
        });
        Self {
            book,
            c,
            saves,
            seg,
            hushed: 0,
            die: false,
        }
    }
    fn take(&mut self, pool: &Pool, i: usize) -> Outcome {
        let r = Request {
            machine: self.seg.machine,
            expected_epoch: i as u64 + 1,
            destination: LANES[i].writer,
            boot: LANES[i].boot,
            slot: i,
            copy: Source::Save,
            empty: None,
        };
        let mut host = Hooks {
            seg: self.seg,
            hushed: &mut self.hushed,
            die: self.die,
        };
        let mut door = Door::new(pool, &mut host, cards(&mut self.saves), 1);
        let outcome = claim(
            &self.book,
            r,
            &mut self.c.each_mut().map(|c| Some(c as &mut dyn Card)),
            &mut door,
        );
        if let Ok(w) = outcome {
            assert_eq!(door.receipt().unwrap().owner(), w.grant.owner());
            assert_eq!(door.image().unwrap().state(), [9; 40]);
        }
        outcome
    }
    /// The owner's machine has written these batches, and the save that holds them is agreed.
    fn save(&mut self, p: &Pool, w: &Won, number: u64, batches: Batches) -> (Agreed, Image) {
        let image = after(batches);
        let agreed = Saver::new(p, &w.grant)
            .unwrap()
            .publish(p, cards(&mut self.saves), number, &image, Written::All)
            .unwrap();
        (agreed, image)
    }
    /// The same, and the owner hands the pool what it lacks of them.
    fn run(&mut self, p: &Pool, w: &Won, number: u64, batches: Batches) -> Reply {
        let (agreed, image) = self.save(p, w, number, batches);
        push(p, w, agreed, &image)
    }
}
fn push(p: &Pool, w: &Won, agreed: Agreed, image: &Image) -> Reply {
    let session = p.session(&w.grant).unwrap();
    let mut sink = |_: Name, _: &[u8]| Ok(());
    let mut client = Client::new(session.owner(), agreed.number(), session.channel(&mut sink));
    image.push(agreed, &mut client)
}
struct Hooks<'a> {
    seg: Segment,
    hushed: &'a mut u64,
    die: bool,
}
impl Host for Hooks<'_> {
    fn hush(&mut self, o: Owner) -> Result<(), Refused> {
        *self.hushed = (*self.hushed).max(o.epoch);
        Ok(())
    }
    fn drain(&mut self, o: Owner) -> Result<(), Refused> {
        assert!(*self.hushed >= o.epoch);
        if self.die {
            std::process::exit(23)
        }
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        Ok(image(self.seg))
    }
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, o: Owner) -> Result<(), Refused> {
        if *self.hushed <= o.epoch {
            *self.hushed = 0
        };
        Ok(())
    }
}

fn directory(test: &str) -> PathBuf {
    std::env::temp_dir().join(format!(
        "door2-{test}-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ))
}
fn open(test: &str) -> (PathBuf, Pool) {
    let dir = directory(test);
    let pool = Pool::create(&dir, 4096, 2).unwrap();
    pool.assign(A).unwrap();
    pool.assign(B).unwrap();
    (dir, pool)
}
fn row(seg: Segment, x: u8) -> Row {
    Row {
        segment: seg,
        offset: 3,
        bytes: vec![x; 3],
    }
}

#[test]
fn frozen_owner_and_reused_segment() {
    let (dir, p) = open("freeze");
    let mut a = Rig::new(A);
    let mut b = Rig::new(B);
    let old = a.take(&p, 0).unwrap();
    let other = b.take(&p, 0).unwrap();
    assert_eq!(p.read(A, 0, 16).unwrap(), [7; 16]);
    let s = p.session(&old.grant).unwrap();
    let mut output = vec![];
    let mut deliver = |name: Name, bytes: &[u8]| {
        output.push((name, bytes.to_vec()));
        Ok(())
    };
    let mut pass = |_: Name, _: &[u8]| Ok(());
    let mut both = wrote(A, &[3]);
    both.push(vec![row(A, 4), row(A, 5)]);
    let (six, saved) = a.save(&p, &old, 6, both);
    let queued;
    let new;
    {
        let mut client = Client::new(s.owner(), 6, s.channel(&mut deliver));
        saved.push(six, &mut client).unwrap();
        assert_eq!(p.read(A, 3, 3).unwrap(), [5; 3]);
        client.send(2, 0, 9, b"same").unwrap();
        queued = client.encode_batch(saved.end(), &[row(A, 8)]).unwrap();
        new = a.take(&p, 1).unwrap();
        b.run(&p, &other, 6, wrote(B, &[9])).unwrap();
        assert!(client.batch(saved.end(), &[row(A, 1)]).is_err());
        assert!(client.send(2, 0, 10, b"stale").is_err());
        assert!(s.accept(&queued, &mut pass).is_err());
        assert!(p.session(&old.grant).is_err());
        assert_eq!(p.read(A, 3, 3).unwrap(), [5; 3]);
    }
    {
        let n = p.session(&new.grant).unwrap();
        let mut nc = Client::new(n.owner(), 6, n.channel(&mut deliver));
        nc.send(3, 0, 9, b"same").unwrap();
        nc.send(3, 1, 9, b"different queue").unwrap();
        assert!(nc.send(2, 0, 10, b"wrong").is_err());
    }
    let next = |rows: Vec<Row>| {
        let mut all = wrote(A, &[3]);
        all.push(vec![row(A, 4), row(A, 5)]);
        all.push(rows);
        all
    };
    let foreign = a.run(&p, &new, 7, next(vec![row(B, 7)]));
    assert_eq!(foreign, Err(Error::Stale), "a row of another machine");
    let half = a.run(&p, &new, 8, next(vec![row(A, 1), row(B, 6)]));
    assert_eq!(half, Err(Error::Stale));
    assert_eq!(p.read(A, 3, 3).unwrap(), [5; 3], "half a batch");
    let reused = Segment {
        index: 0,
        generation: 2,
        ..B
    };
    p.assign(reused).unwrap();
    let mut more = wrote(B, &[9]);
    more.push(vec![row(reused, 8)]);
    b.run(&p, &other, 7, more).unwrap();
    let given_away = a.run(&p, &new, 9, next(vec![row(A, 1)]));
    assert_eq!(given_away, Err(Error::Stale), "a row of another generation");
    assert!(s.accept(&queued, &mut pass).is_err());
    assert_eq!(p.read(reused, 3, 3).unwrap(), [8; 3]);
    assert_eq!(p.read(B, 3, 3).unwrap(), [9; 3]);
    assert_eq!(output.len(), 2);
    assert_eq!(
        output[0].0,
        Name {
            machine: 1,
            queue: 0,
            place: 9
        }
    );
    assert!(Pool::open(&dir).is_err());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn floor_survives_death_before_answer() {
    if let Some(dir) = std::env::var_os("TEST_DOOR2_CHILD") {
        let p = Pool::open(&PathBuf::from(dir)).unwrap();
        let mut a = Rig::new(A);
        a.die = true;
        let _ = a.take(&p, 1);
        panic!("drain did not run")
    }
    let (dir, p) = open("death");
    let mut a = Rig::new(A);
    let old = a.take(&p, 0).unwrap();
    drop(p);
    let result = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", "floor_survives_death_before_answer"])
        .env("TEST_DOOR2_CHILD", &dir)
        .status()
        .unwrap();
    assert_eq!(result.code(), Some(23));
    let p = Pool::open(&dir).unwrap();
    assert_eq!(p.floor(1).unwrap(), 3);
    assert!(p.session(&old.grant).is_err());
    assert_eq!(Rig::new(A).take(&p, 0), Err(Refused::Lost(3)));
    let w = a.take(&p, 2).unwrap();
    assert_eq!(w.grant.owner().epoch, 4);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn inflight_async_wire_request_is_checked_at_landing() {
    let (dir, p) = open("queue");
    let mut a = Rig::new(A);
    let old = a.take(&p, 0).unwrap();
    let sess = p.session(&old.grant).unwrap();
    let (tx, mut rx) = UnixStream::pair().unwrap();
    let mut sender = Client::over(old.grant.owner(), 6, tx);
    let mut sink = |_: Name, _: &[u8]| Ok(());
    let (_, saved) = a.save(&p, &old, 6, wrote(A, &[8, 6]));
    thread::scope(|scope| {
        let t = scope.spawn(|| sess.serve_one(&mut rx, &mut sink));
        sender.batch(end(&wrote(A, &[])), &[row(A, 8)]).unwrap();
        t.join().unwrap().unwrap();
    });
    assert_eq!(p.read(A, 3, 3).unwrap(), [8; 3]);
    let job = sender.batch_then(end(&wrote(A, &[8])), vec![row(A, 6)]);
    // The server has read the length, but does not grant the disk write yet.
    let mut buf = [0; 4];
    std::io::Read::read_exact(&mut rx, &mut buf).unwrap();
    // The next owner has added that batch itself, and one of its own.
    let new = a.take(&p, 1).unwrap();
    assert_eq!(new.from.save, 6);
    assert_eq!(p.read(A, 3, 3).unwrap(), [6; 3]);
    a.run(&p, &new, 7, wrote(A, &[8, 6, 4])).unwrap();
    sess.serve_body(&mut rx, u32::from_le_bytes(buf), &mut sink)
        .unwrap();
    assert_eq!(job.join().unwrap(), Err(Error::Stale));
    assert_eq!(p.read(A, 3, 3).unwrap(), [4; 3]);
    assert_eq!(saved.end().number, 3);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn receipt_and_frame_survive_reopen() {
    let (dir, p) = open("frames");
    let mut a = Rig::new(A);
    let old = a.take(&p, 0).unwrap();
    let mut deliveries = 0;
    let mut sink = |_: Name, _: &[u8]| {
        deliveries += 1;
        Ok(())
    };
    {
        let s = p.session(&old.grant).unwrap();
        let mut c = Client::new(s.owner(), 5, s.channel(&mut sink));
        c.send(2, 0, u64::MAX - 1, b"committed").unwrap();
    }
    drop(p);
    let p = Pool::open(&dir).unwrap();
    let new = a.take(&p, 1).unwrap();
    let s = p.session(&new.grant).unwrap();
    {
        let mut c = Client::new(s.owner(), 5, s.channel(&mut sink));
        c.send(3, 0, u64::MAX - 1, b"committed").unwrap();
        c.send(3, 0, u64::MAX, b"next").unwrap();
    }
    assert_eq!(deliveries, 2);
    let mut discard = |_: Name, _: &[u8]| Ok(());
    assert!(
        Client::new(s.owner(), 6, s.channel(&mut discard))
            .send(3, 0, 0, b"future")
            .is_err()
    );
    let first = image(A).end();
    assert_eq!(
        Client::new(old.grant.owner(), 5, s.channel(&mut discard)).batch(first, &[row(A, 1)]),
        Err(Error::Stale)
    );
    assert!(p.assign(A).is_err());
    let at = |offset: u64, len: usize| {
        let mut all = wrote(A, &[]);
        all.push(vec![Row {
            segment: A,
            offset,
            bytes: vec![1; len],
        }]);
        all
    };
    assert_eq!(a.run(&p, &new, 6, at(u64::MAX, 5)), Err(Error::Invalid));
    assert_eq!(a.run(&p, &new, 7, at(4095, 2)), Err(Error::Invalid));
    a.run(&p, &new, 8, at(4095, 1)).unwrap();
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn a_late_open_cannot_lower_the_floor() {
    let (dir, p) = open("start");
    let mut rig = Rig::new(A);
    let mut hooks = Hooks {
        seg: A,
        hushed: &mut 0,
        die: false,
    };
    let (mut ours, mut theirs) = (rig.saves.clone(), rig.saves.clone());
    let mut first = Door::new(&p, &mut hooks, cards(&mut ours), 1);
    let r = Request {
        machine: 1,
        expected_epoch: 1,
        destination: 1,
        boot: 10,
        slot: 0,
        copy: Source::Save,
        empty: None,
    };
    let mut a = Attempt::new(&rig.book, r, [0, 1, 2]).unwrap();
    let mut m = rig.c.each_mut().map(|x| Some(x as &mut dyn Card));
    for _ in 0..16 {
        if a.action() == Action::Start {
            break;
        }
        assert!(a.step(&mut m, &mut first).is_none());
    }
    assert_eq!(a.action(), Action::Start);
    let mut second_hooks = Hooks {
        seg: A,
        hushed: &mut 0,
        die: false,
    };
    let mut second = Door::new(&p, &mut second_hooks, cards(&mut theirs), 1);
    let next = Request {
        expected_epoch: 2,
        destination: 2,
        boot: 11,
        slot: 1,
        ..r
    };
    let w = claim(&rig.book, next, &mut m, &mut second).unwrap();
    assert_eq!(
        a.step(&mut m, &mut first),
        Some(Err(Refused::Lost(3))),
        "late disk open"
    );
    assert!(first.image().is_none());
    assert_eq!(p.session(&w.grant).unwrap().owner(), w.grant.owner());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn frozen_sender_wakes_on_an_old_stream() {
    let (dir, p) = open("park");
    let mut a = Rig::new(A);
    let old = a.take(&p, 0).unwrap();
    let s = p.session(&old.grant).unwrap();
    let (tx, mut rx) = UnixStream::pair().unwrap();
    let (ready, wait) = std::sync::mpsc::channel();
    let worker = thread::spawn(move || {
        // It has the number of a save that only the owner after it agreed.
        let mut c = Client::over(old.grant.owner(), 6, tx);
        ready.send(()).unwrap();
        thread::park();
        c.batch(end(&wrote(A, &[])), &[row(A, 6)])
    });
    wait.recv().unwrap();
    let new = a.take(&p, 1).unwrap();
    let (agreed, saved) = a.save(&p, &new, 6, wrote(A, &[4]));
    let mut discard = |_: Name, _: &[u8]| Ok(());
    worker.thread().unpark();
    s.serve_one(&mut rx, &mut discard).unwrap();
    assert_eq!(
        worker.join().unwrap(),
        Err(Error::Stale),
        "old session wrote"
    );
    push(&p, &new, agreed, &saved).unwrap();
    assert_eq!(p.read(A, 3, 3).unwrap(), [4; 3]);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn raw_frames_keep_the_maker_and_a_torn_log_stops_open() {
    use std::io::Write;
    let (dir, p) = open("raw");
    let mut a = Rig::new(A);
    let mut passed = vec![];
    for i in 0..2 {
        let w = a.take(&p, i).unwrap();
        let session = p.session(&w.grant).unwrap();
        let mut out = |name: Name, _: &[u8]| {
            passed.push(name);
            Ok(())
        };
        let mut sender = Client::new(w.grant.owner(), w.from.save, session.channel(&mut out));
        let copy = image(A);
        assert_eq!(copy.release(w, &mut sender).unwrap(), 1 - i);
    }
    assert_eq!(passed.len(), 1);
    drop(p);
    let mut f = fs::OpenOptions::new()
        .append(true)
        .open(dir.join("decisions"))
        .unwrap();
    f.write_all(&[1]).unwrap();
    f.sync_all().unwrap();
    assert!(Pool::open(&dir).is_err());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn wire_size_and_truncation() {
    let (dir, p) = open("size");
    let w = Rig::new(A).take(&p, 0).unwrap();
    let s = p.session(&w.grant).unwrap();
    let mut calls = 0;
    let mut sink = |_: Name, _: &[u8]| {
        calls += 1;
        Ok(())
    };
    {
        let mut c = Client::new(s.owner(), 5, s.channel(&mut sink));
        let bytes = vec![7; 16 * 1024 * 1024 - 76];
        c.send(2, 1, 1, &bytes).unwrap();
        let mut oversized = bytes;
        oversized.push(0);
        assert!(c.send(2, 1, 2, &oversized).is_err());
        let encoded = c.encode_batch(image(A).end(), &[row(A, 3)]).unwrap();
        for n in 0..encoded.len() {
            assert!(s.accept(&encoded[..n], &mut |_, _| Ok(())).is_err());
        }
        assert_eq!(p.read(A, 3, 3).unwrap(), [7; 3]);
    }
    assert_eq!(calls, 1);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn recorded_frame_lost_before_handoff_is_not_repeated() {
    let (dir, p) = open("handoff");
    let won = Rig::new(A).take(&p, 0).unwrap();
    let mut calls = 0;
    let mut sink = |_: Name, _: &[u8]| {
        calls += 1;
        Err(Error::Uncertain)
    };
    {
        let s = p.session(&won.grant).unwrap();
        let mut c = Client::new(s.owner(), 5, s.channel(&mut sink));
        assert_eq!(c.send(2, 0, 42, b"held"), Err(Error::Uncertain));
    }
    drop(p);
    let p = Pool::open(&dir).unwrap();
    {
        let s = p.session(&won.grant).unwrap();
        let mut c = Client::new(s.owner(), 5, s.channel(&mut sink));
        assert_eq!(c.send(2, 0, 42, b"held"), Ok(()));
    }
    assert_eq!(calls, 1);
    fs::remove_dir_all(dir).unwrap();
}

fn request(i: usize, copy: Source) -> Request {
    Request {
        machine: 1,
        expected_epoch: i as u64 + 1,
        destination: LANES[i].writer,
        boot: LANES[i].boot,
        slot: i,
        copy,
        empty: None,
    }
}

#[test]
fn a_late_put_cannot_change_the_running_disk() {
    let (dir, p) = open("late-put");
    let mut rig = Rig::new(A);
    let mut h1 = Hooks {
        seg: A,
        hushed: &mut 0,
        die: false,
    };
    let mut h2 = Hooks {
        seg: A,
        hushed: &mut 0,
        die: false,
    };
    let (mut ours, mut theirs) = (rig.saves.clone(), rig.saves.clone());
    let mut first = Door::new(&p, &mut h1, cards(&mut ours), 1);
    let mut second = Door::new(&p, &mut h2, cards(&mut theirs), 1);
    let mut c = rig.c.each_mut().map(|m| Some(m as &mut dyn Card));
    let mut a = Attempt::new(&rig.book, request(0, Source::Save), [0, 1, 2]).unwrap();
    for _ in 0..24 {
        if a.action() == Action::PutDisk {
            break;
        }
        assert!(a.step(&mut c, &mut first).is_none());
    }
    assert_eq!(a.action(), Action::PutDisk);
    claim(&rig.book, request(1, Source::Save), &mut c, &mut second).unwrap();
    let result = a.step(&mut c, &mut first);
    assert_eq!(p.read(A, 0, 16).unwrap(), [7; 16]);
    assert_eq!(result, Some(Err(Refused::Lost(3))));
    fs::remove_dir_all(dir).unwrap();
}

/// Reads an image that differs in one thing from the one that it is asked for.
struct Wrong(fn() -> Image);
impl Host for Wrong {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn drain(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        Ok((self.0)())
    }
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        panic!("a wrong image was started")
    }
}

#[test]
fn another_image_than_the_chosen_one_is_neither_started_nor_let_out() {
    let (dir, p) = open("image");
    let others: [fn() -> Image; 4] = [
        || with([vec![9; 39], vec![8]].concat(), wrote(A, &[]), Some(7)),
        || after(wrote(A, &[9])),
        || with(vec![9; 40], wrote(A, &[]), Some(8)),
        || with(vec![9; 40], wrote(A, &[]), None),
    ];
    for other in others {
        let mut rig = Rig::new(A);
        let mut host = Wrong(other);
        let result = claim(
            &rig.book,
            request(0, Source::Save),
            &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
            &mut Door::new(&p, &mut host, cards(&mut rig.saves), 1),
        );
        assert_eq!(result, Err(Refused::CannotSay));
        assert_eq!(p.read(A, 0, 16).unwrap(), [0; 16]);
    }
    let won = Rig::new(A).take(&p, 0).unwrap();
    let session = p.session(&won.grant).unwrap();
    let mut out = |_: Name, _: &[u8]| panic!("a frame of a wrong image left");
    let mut sender = Client::new(session.owner(), 5, session.channel(&mut out));
    for other in others {
        assert_eq!(other().release(won, &mut sender), Err(Error::Invalid));
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn a_disk_given_away_before_the_start_stops_the_start() {
    let (dir, p) = open("given");
    let mut rig = Rig::new(A);
    let mut hooks = Hooks {
        seg: A,
        hushed: &mut 0,
        die: false,
    };
    let mut door = Door::new(&p, &mut hooks, cards(&mut rig.saves), 1);
    let mut c = rig.c.each_mut().map(|m| Some(m as &mut dyn Card));
    let mut a = Attempt::new(&rig.book, request(0, Source::Save), [0, 1, 2]).unwrap();
    while a.action() != Action::Start {
        assert!(a.step(&mut c, &mut door).is_none());
    }
    p.assign(Segment {
        machine: 2,
        generation: 2,
        ..A
    })
    .unwrap();
    assert_eq!(a.step(&mut c, &mut door), Some(Err(Refused::CannotSay)));
    assert!(door.image().is_none());
    fs::remove_dir_all(dir).unwrap();
}

/// How many pages of the pool the kernel has not yet written to the drive.
fn unwritten(dir: &Path) -> u64 {
    unsafe extern "C" {
        fn syscall(number: i64, ...) -> i64;
    }
    const CACHESTAT: i64 = 451;
    let pool = fs::OpenOptions::new()
        .read(true)
        .write(true)
        .open(dir.join("pool"))
        .unwrap();
    let whole = [0u64; 2];
    let mut pages = [0u64; 5];
    // SAFETY: both structures live through the call and have the sizes of linux/mman.h.
    let said = unsafe {
        syscall(
            CACHESTAT,
            i64::from(pool.as_raw_fd()),
            whole.as_ptr(),
            pages.as_mut_ptr(),
            0i64,
        )
    };
    assert_eq!(said, 0, "{}", std::io::Error::last_os_error());
    let [_, dirty, writing, ..] = pages;
    dirty + writing
}

/// Looks at the drive where another server may rely on it: when it is the next owner, and before the start is recorded.
struct Drive<'a>(&'a Path, Vec<u64>);
impl Host for Drive<'_> {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn drain(&mut self, _: Owner) -> Result<(), Refused> {
        self.1.push(unwritten(self.0));
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        panic!("the agreed save lies in the memories")
    }
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        self.1.push(unwritten(self.0));
        Ok(())
    }
}

#[test]
fn a_batch_is_on_the_drive_before_the_pool_says_that_it_has_it() {
    let (dir, p) = open("drive");
    let mut rig = Rig::new(A);
    let old = rig.take(&p, 0).unwrap();
    let file = fs::OpenOptions::new()
        .write(true)
        .open(dir.join("pool"))
        .unwrap();
    file.write_all_at(&[1], B.index * 4096).unwrap();
    assert_ne!(unwritten(&dir), 0, "this file system does not say it");
    file.sync_all().unwrap();
    rig.run(&p, &old, 6, wrote(A, &[8])).unwrap();
    // This one is left to the next owner.
    rig.save(&p, &old, 7, wrote(A, &[8, 5]));
    let mut drive = Drive(&dir, vec![]);
    claim(
        &rig.book,
        request(1, Source::Save),
        &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
        &mut Door::new(&p, &mut drive, cards(&mut rig.saves), 1),
    )
    .unwrap();
    assert_eq!(p.read(A, 3, 3).unwrap(), [5; 3]);
    assert_eq!(drive.1, [0, 0], "pages that a power cut would lose");
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn save_six_does_not_repeat_a_place_from_save_five() {
    let (dir, p) = open("place");
    let mut rig = Rig::new(A);
    let old = rig.take(&p, 0).unwrap();
    let delivered = std::cell::RefCell::new(Vec::new());
    let mut sink = |n: Name, _: &[u8]| {
        delivered.borrow_mut().push((n.queue, n.place));
        Ok(())
    };
    {
        let s = p.session(&old.grant).unwrap();
        Client::new(s.owner(), 5, s.channel(&mut sink))
            .send(2, 0, 9, b"same")
            .unwrap();
    }
    drop(p);
    let p = Pool::open(&dir).unwrap();
    let mut host = Hooks {
        seg: A,
        hushed: &mut 0,
        die: false,
    };
    let mut door = Door::new(&p, &mut host, cards(&mut rig.saves), 1);
    let six = Source::Exact(image(A).head(1, 2, 6, 0));
    let mut c = rig.c.each_mut().map(|m| Some(m as &mut dyn Card));
    let new = claim(&rig.book, request(1, six), &mut c, &mut door).unwrap();
    assert_eq!(new.from.save, 6);
    let s = p.session(&new.grant).unwrap();
    let mut client = Client::new(s.owner(), 6, s.channel(&mut sink));
    client.send(3, 0, 9, b"same").unwrap();
    client.send(3, 1, 9, b"other queue").unwrap();
    assert_eq!(*delivered.borrow(), [(0, 9), (1, 9)]);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn the_pool_gets_only_batches_of_an_agreed_save() {
    let (dir, p) = open("agreed");
    let mut rig = Rig::new(A);
    let won = rig.take(&p, 0).unwrap();
    let (six, saved) = rig.save(&p, &won, 6, wrote(A, &[3]));
    push(&p, &won, six, &saved).unwrap();
    // The machine wrote on. Its next save lies in both memories, and is not agreed yet.
    let next = after(wrote(A, &[3, 4]));
    let mut saver = Saver::new(&p, &won.grant).unwrap();
    let staged = saver
        .stage(&p, cards(&mut rig.saves), 7, &next, Written::All)
        .unwrap();
    let s = p.session(&won.grant).unwrap();
    for number in [6, 7] {
        let mut sink = |_: Name, _: &[u8]| Ok(());
        let mut client = Client::new(s.owner(), number, s.channel(&mut sink));
        let early = client.batch(saved.end(), &[row(A, 4)]);
        assert_eq!(
            early,
            Err(Error::Stale),
            "a batch before its save, as of {number}"
        );
    }
    assert_eq!(push(&p, &won, six, &next), Err(Error::Invalid));
    assert_eq!(there(&p), [3; 3]);
    let seven = saver.agree(&p, cards(&mut rig.saves), staged).unwrap();
    let mut sink = |_: Name, _: &[u8]| Ok(());
    let mut client = Client::new(s.owner(), 6, s.channel(&mut sink));
    let older = client.batch(saved.end(), &[row(A, 4)]);
    assert_eq!(older, Err(Error::Stale), "a batch as of an older save");
    drop(client);
    assert_eq!(there(&p), [3; 3]);
    push(&p, &won, seven, &next).unwrap();
    assert_eq!(there(&p), [4; 3]);
    // Batches that are there already are there once. One of another branch, or behind a gap, is refused.
    push(&p, &won, seven, &next).unwrap();
    let ends = [&[][..], &[3], &[3, 4], &[3, 9]].map(|marks| end(&wrote(A, marks)));
    let eight = rig.save(&p, &won, 8, wrote(A, &[3, 4, 5, 6])).0;
    let mut sink = |_: Name, _: &[u8]| Ok(());
    let mut client = Client::new(s.owner(), eight.number(), s.channel(&mut sink));
    for (after, mark, why) in [
        (
            ends[0],
            9,
            "another batch in the place of one that is there",
        ),
        (ends[3], 5, "a batch of another branch"),
        (ends[2].then(&[row(A, 5)]), 6, "a batch behind a gap"),
    ] {
        assert_eq!(
            client.batch(after, &[row(A, mark)]),
            Err(Error::Invalid),
            "{why}"
        );
        assert_eq!(there(&p), [4; 3], "{why}");
    }
    assert_eq!(client.batch(ends[1], &[row(A, 4)]), Ok(()));
    client.batch(ends[2], &[row(A, 5)]).unwrap();
    assert_eq!(there(&p), [5; 3]);
    drop(client);
    drop(p);
    // The pool still knows after its own restart what it has.
    let p = Pool::open(&dir).unwrap();
    let next = rig.take(&p, 1).unwrap();
    assert_eq!((next.from.save, there(&p)), (8, vec![6; 3]));
    fs::remove_dir_all(dir).unwrap();
}
fn there(p: &Pool) -> Vec<u8> {
    p.read(A, 3, 3).unwrap()
}

/// A server with a stopped copy of its own.
struct Copy(Option<Batches>);
impl Host for Copy {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn drain(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn read(&mut self, source: Source, _: Head) -> Result<Image, Refused> {
        assert!(matches!(source, Source::Own(_) | Source::Exact(_)));
        Ok(after(self.0.take().expect("its copy was not chosen")))
    }
    fn named(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
}
/// The copy of a refused owner, newer than its last agreed save, and the server that has it.
fn stopped(marks: &[u8]) -> (Source, Copy) {
    let copy = wrote(A, marks);
    let head = after(wrote(A, marks)).head(1, 2, 6, 1);
    (Source::Own(head), Copy(Some(copy)))
}

/// Two owner numbers that both stop on the way, each at every step, and a third that comes after them. Each of the two
/// has a copy with three batches more than the agreed save, and not the same ones.
#[test]
fn a_rescue_that_stops_anywhere_is_finished_with_the_state_that_was_chosen() {
    const SAVED: &[u8] = &[3];
    const COPIES: [&[u8]; 2] = [&[3, 11, 12, 13], &[3, 21, 22, 23]];
    let mut finished = [0; 3];
    let mut in_the_middle = 0;
    let mut stands = Vec::new();
    for (first, second) in (0..18).flat_map(|i| (0..18).map(move |j| (i, j))) {
        let (dir, p) = open(&format!("stops-{first}-{second}"));
        let mut rig = Rig::new(A);
        let won = rig.take(&p, 0).unwrap();
        rig.run(&p, &won, 6, wrote(A, SAVED)).unwrap();
        let [mut ours, mut theirs, mut last] = array::from_fn(|_| rig.saves.clone());
        let mut c = rig.c.each_mut().map(|m| Some(m as &mut dyn Card));
        let [(own1, mut h1), (own2, mut h2)] = COPIES.map(stopped);
        let mut d1 = Door::new(&p, &mut h1, cards(&mut ours), 1);
        let mut d2 = Door::new(&p, &mut h2, cards(&mut theirs), 1);
        let mut a1 = Attempt::new(&rig.book, request(1, own1), [0, 1, 2]).unwrap();
        let mut a2 = Attempt::new(&rig.book, request(2, own2), [1, 2, 0]).unwrap();
        let ends = [
            (0..first).fold(None, |_, _| a1.step(&mut c, &mut d1)),
            (0..second).fold(None, |_, _| a2.step(&mut c, &mut d2)),
        ];
        // The one that stood still goes on for a moment.
        let before = there(&p);
        let woke = a1.step(&mut c, &mut d1);
        if p.floor(1).unwrap() == 4 {
            assert!(ends[0] == woke || !matches!(woke, Some(Ok(_))));
            assert_eq!(there(&p), before, "a lower number wrote");
        }
        in_the_middle += usize::from(before != [3; 3] && ends == [None, None]);
        let mut h3 = Copy(None);
        let mut d3 = Door::new(&p, &mut h3, cards(&mut last), 1);
        let third = Request {
            expected_epoch: 4,
            ..request(0, Source::Save)
        };
        let result = match claim(&rig.book, third, &mut c, &mut d3) {
            // One memory names the copy of the first, and the second put its own over it.
            Err(Refused::NoManifest) if ends == [None, None] => {
                assert_eq!(there(&p), [3; 3]);
                stands.push((first, second));
                fs::remove_dir_all(dir).unwrap();
                continue;
            }
            result => result.unwrap_or_else(|e| panic!("{first} {second}: {e}")),
        };
        let all = [SAVED, COPIES[0], COPIES[1]];
        let of = all.map(|marks| {
            let head = after(wrote(A, marks)).head(1, 2, 6, u64::from(marks != SAVED));
            head.digest == result.from.digest
        });
        let of = of.iter().position(|same| *same).unwrap();
        for ran in ends.into_iter().flatten().flatten() {
            assert_eq!(ran.from.digest, result.from.digest, "a state that ran");
        }
        assert_eq!(there(&p), [*all[of].last().unwrap(); 3]);
        assert_eq!(d3.image().unwrap().end(), end(&wrote(A, all[of])));
        finished[of] += 1;
        fs::remove_dir_all(dir).unwrap();
    }
    println!("finished with {finished:?}, stands still after {stands:?}");
    assert!(finished.iter().all(|n| *n > 0) && in_the_middle > 0);
    // docs/LIMITS.md says when the machine stands still.
    assert!(stands.len() <= 12, "{stands:?}");
}

#[test]
fn a_state_that_the_disk_is_no_beginning_of_is_refused_before_it_is_chosen() {
    let (dir, p) = open("beginning");
    let mut rig = Rig::new(A);
    let won = rig.take(&p, 0).unwrap();
    rig.run(&p, &won, 6, wrote(A, &[3, 4])).unwrap();
    // Another branch, one batch too few, and one that begins behind a gap.
    let gap = |b: Batches| {
        let disk = Tail {
            after: end(&wrote(A, &[3, 4, 5])),
            batches: b,
        };
        Image::new(vec![9; 40], &disk, &[], LEN).unwrap()
    };
    // The last one is right, and writes to a segment that the machine does not have.
    let others: [(usize, &dyn Fn() -> Image); 4] = [
        (1, &|| after(wrote(A, &[3, 5, 6]))),
        (2, &|| after(wrote(A, &[3]))),
        (1, &|| gap(vec![vec![row(A, 6)]])),
        (2, &|| {
            let mut all = wrote(A, &[3, 4]);
            all.push(vec![row(B, 5)]);
            after(all)
        }),
    ];
    for (n, (i, other)) in others.into_iter().enumerate() {
        struct This<'a>(&'a dyn Fn() -> Image);
        impl Host for This<'_> {
            fn hush(&mut self, _: Owner) -> Result<(), Refused> {
                Ok(())
            }
            fn drain(&mut self, _: Owner) -> Result<(), Refused> {
                Ok(())
            }
            fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
                Ok((self.0)())
            }
            fn named(&mut self, _: Owner) -> Result<(), Refused> {
                Ok(())
            }
            fn attach(&mut self, _: Owner) -> Result<(), Refused> {
                panic!("a disk of another state was opened")
            }
        }
        let source = Source::Own(other().head(1, 2, 7, 0));
        let asked = Request {
            expected_epoch: 2 + n as u64,
            ..request(i, source)
        };
        let mut host = This(other);
        let result = claim(
            &rig.book,
            asked,
            &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
            &mut Door::new(&p, &mut host, cards(&mut rig.saves), 1),
        );
        assert_eq!(result, Err(Refused::OtherDisk));
        assert_eq!(there(&p), [4; 3]);
    }
    // Nothing of it was chosen, so the agreed save is there for the next one.
    let asked = Request {
        expected_epoch: 6,
        ..request(0, Source::Save)
    };
    let won = claim(
        &rig.book,
        asked,
        &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
        &mut Door::new(&p, &mut Copy(None), cards(&mut rig.saves), 1),
    );
    assert_eq!(won.unwrap().from.save, 6);
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn the_disk_goes_to_the_state_only_where_the_clusters_record_names_the_server() {
    struct Record(bool, Copy);
    impl Host for Record {
        fn hush(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn drain(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
        fn read(&mut self, s: Source, h: Head) -> Result<Image, Refused> {
            self.1.read(s, h)
        }
        fn named(&mut self, _: Owner) -> Result<(), Refused> {
            self.0.then_some(()).ok_or(Refused::NotNamed)
        }
        fn attach(&mut self, _: Owner) -> Result<(), Refused> {
            Ok(())
        }
    }
    let (dir, p) = open("named");
    let mut rig = Rig::new(A);
    let won = rig.take(&p, 0).unwrap();
    rig.run(&p, &won, 6, wrote(A, &[3])).unwrap();
    let mut take = |i: usize, copy: Source, host: &mut Record| {
        claim(
            &rig.book,
            request(i, copy),
            &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
            &mut Door::new(&p, host, cards(&mut rig.saves), 1),
        )
    };
    let (own, copy) = stopped(&[3, 4]);
    let result = take(1, own, &mut Record(false, copy));
    assert_eq!(result, Err(Refused::NotNamed));
    assert_eq!(there(&p), [3; 3]);
    // Two memories have accepted that copy, so the next one takes it, and not its own.
    let (other, copy) = stopped(&[3, 5]);
    let won = take(2, other, &mut Record(true, copy)).unwrap();
    assert_eq!((won.from.owner, won.source), (3, Source::Save));
    assert_eq!(there(&p), [4; 3]);
    fs::remove_dir_all(dir).unwrap();
}
