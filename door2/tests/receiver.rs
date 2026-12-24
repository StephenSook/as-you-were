// SPDX-License-Identifier: Apache-2.0
use door2::card::{Card, Lane, Local};
use door2::receiver::*;
use door2::vote::*;
use door2::wire::{Client, SendFrame};
use std::{
    array, fs,
    os::{fd::AsRawFd, unix::net::UnixStream},
    path::{Path, PathBuf},
    process::Command,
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
fn image(seg: Segment) -> Image {
    Image {
        state: vec![9; 40],
        held: vec![Frame {
            held: Held {
                made: 1,
                identifiable: false,
            },
            queue: 2,
            place: 7,
            bytes: vec![1],
        }],
        disk: vec![Row {
            segment: seg,
            offset: 0,
            bytes: vec![7; 16],
        }],
    }
}
struct Rig {
    book: Book,
    c: [Local; 3],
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
            LANES.len(),
            image(seg).head(seg.machine, 1, 5, 0),
        )
        .unwrap();
        let c = array::from_fn(|n| {
            let mut m = Local::new(seg.machine, 1, LANES, &[], &[], book.bytes()).unwrap();
            book.initialize(n, &mut m, LANES[0]).unwrap();
            m
        });
        Self {
            book,
            c,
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
        let mut door = Door::new(pool, &mut host);
        let outcome = claim(
            &self.book,
            r,
            &mut self.c.each_mut().map(|c| Some(c as &mut dyn Card)),
            &mut door,
        );
        if let Ok(w) = outcome {
            assert_eq!(door.receipt().unwrap().owner(), w.grant.owner());
            assert_eq!(door.image().unwrap().state, vec![9; 40]);
        }
        outcome
    }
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
    let s = p.session(&old.grant).unwrap();
    let t = p.session(&other.grant).unwrap();
    let mut output = vec![];
    let mut deliver = |name: Name, bytes: &[u8]| {
        output.push((name, bytes.to_vec()));
        Ok(())
    };
    let mut pass = |_: Name, _: &[u8]| Ok(());
    let queued;
    let new;
    {
        let mut client = Client::new(s.owner(), 5, s.channel(&mut deliver));
        client.write(row(A, 3)).unwrap();
        client.batch(&[row(A, 4), row(A, 5)]).unwrap();
        client.zero(A, 4, 1).unwrap();
        client.flush(A).unwrap();
        assert_eq!(p.read(A, 3, 3).unwrap(), [5, 0, 5]);
        client.send(2, 0, 9, b"same").unwrap();
        queued = client.encode_write(row(A, 8)).unwrap();
        new = a.take(&p, 1).unwrap();
        let mut concurrent = pass;
        Client::new(t.owner(), 5, t.channel(&mut concurrent))
            .write(row(B, 9))
            .unwrap();
        assert!(client.write(row(A, 1)).is_err());
        assert!(client.batch(&[row(A, 2), row(A, 3)]).is_err());
        assert!(client.zero(A, 0, 5).is_err());
        assert!(client.flush(A).is_err());
        assert!(client.send(2, 0, 10, b"stale").is_err());
        assert!(s.accept(&queued, &mut pass).is_err());
        assert!(p.session(&old.grant).is_err());
        assert_eq!(p.read(A, 3, 3).unwrap(), [7; 3]);
    }
    let mut other_out = pass;
    let mut other_c = Client::new(t.owner(), 5, t.channel(&mut other_out));
    {
        let n = p.session(&new.grant).unwrap();
        let mut nc = Client::new(n.owner(), 5, n.channel(&mut deliver));
        nc.send(3, 0, 9, b"same").unwrap();
        nc.send(3, 1, 9, b"different queue").unwrap();
        assert!(nc.send(2, 0, 10, b"wrong").is_err());
        assert!(nc.write(row(B, 7)).is_err());
        assert!(nc.batch(&[row(A, 5), row(B, 6)]).is_err());
        assert_eq!(p.read(A, 3, 3).unwrap(), [7; 3]);
        let reused = Segment {
            index: 0,
            generation: 2,
            ..B
        };
        p.assign(reused).unwrap();
        other_c.write(row(reused, 8)).unwrap();
        assert!(nc.write(row(A, 1)).is_err());
        assert!(nc.zero(A, 0, 6).is_err());
        assert!(s.accept(&queued, &mut pass).is_err());
        assert_eq!(p.read(reused, 3, 3).unwrap(), [8; 3]);
        assert_eq!(p.read(B, 3, 3).unwrap(), [9; 3]);
    }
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
    let old = Rig::new(A).take(&p, 0).unwrap();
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
    let w = Rig::new(A).take(&p, 2).unwrap();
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
    let mut sender = Client::over(old.grant.owner(), 5, tx);
    let mut sink = |_: Name, _: &[u8]| Ok(());
    thread::scope(|scope| {
        let t = scope.spawn(|| sess.serve_one(&mut rx, &mut sink));
        sender.write(row(A, 8)).unwrap();
        t.join().unwrap().unwrap();
    });
    assert_eq!(p.read(A, 3, 3).unwrap(), [8; 3]);
    let job = sender.write_then(row(A, 6));
    // The server has read the length, but does not grant the disk write yet.
    let mut buf = [0; 4];
    std::io::Read::read_exact(&mut rx, &mut buf).unwrap();
    a.take(&p, 1).unwrap();
    sess.serve_body(&mut rx, u32::from_le_bytes(buf), &mut sink)
        .unwrap();
    assert!(job.join().unwrap().is_err());
    assert_eq!(p.read(A, 3, 3).unwrap(), [7; 3]);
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
    assert!(
        Client::new(old.grant.owner(), 5, s.channel(&mut discard))
            .write(row(A, 1))
            .is_err()
    );
    assert!(p.assign(A).is_err());
    let mut client = Client::new(s.owner(), 5, s.channel(&mut discard));
    assert!(client.zero(A, u64::MAX, 5).is_err());
    client.zero(A, 4095, 1).unwrap();
    assert!(client.zero(A, 4095, 2).is_err());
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
    let mut first = Door::new(&p, &mut hooks);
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
    let mut second = Door::new(&p, &mut second_hooks);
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
        let mut c = Client::over(old.grant.owner(), 5, tx);
        ready.send(()).unwrap();
        thread::park();
        c.write(row(A, 6))
    });
    wait.recv().unwrap();
    let new = a.take(&p, 1).unwrap();
    let n = p.session(&new.grant).unwrap();
    let mut discard = |_: Name, _: &[u8]| Ok(());
    Client::new(n.owner(), 5, n.channel(&mut discard))
        .write(row(A, 4))
        .unwrap();
    worker.thread().unpark();
    s.serve_one(&mut rx, &mut discard).unwrap();
    assert_eq!(
        worker.join().unwrap(),
        Err(door2::wire::Error::Stale),
        "old session wrote"
    );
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
        let encoded = c.encode_write(row(A, 3)).unwrap();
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
    use door2::wire::Error;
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
    let mut first = Door::new(&p, &mut h1);
    let mut second = Door::new(&p, &mut h2);
    let mut c = rig.c.each_mut().map(|m| Some(m as &mut dyn Card));
    let mut a = Attempt::new(&rig.book, request(0, Source::Save), [0, 1, 2]).unwrap();
    for _ in 0..24 {
        if a.action() == Action::PutDisk {
            break;
        }
        assert!(a.step(&mut c, &mut first).is_none());
    }
    assert_eq!(a.action(), Action::PutDisk);
    let new = claim(&rig.book, request(1, Source::Save), &mut c, &mut second).unwrap();
    let s = p.session(&new.grant).unwrap();
    let mut sink = |_: Name, _: &[u8]| Ok(());
    Client::new(s.owner(), 5, s.channel(&mut sink))
        .write(row(A, 9))
        .unwrap();
    let result = a.step(&mut c, &mut first);
    assert_eq!(p.read(A, 3, 3).unwrap(), [9; 3], "late put changed disk");
    assert_eq!(result, Some(Err(Refused::Lost(3))));
    fs::remove_dir_all(dir).unwrap();
}

/// Reads an image that differs in one thing from the one that it is asked for.
struct Wrong(fn(&mut Image));
impl Host for Wrong {
    fn hush(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn drain(&mut self, _: Owner) -> Result<(), Refused> {
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        let mut read = image(A);
        (self.0)(&mut read);
        Ok(read)
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        panic!("a wrong image was started")
    }
}

#[test]
fn another_image_than_the_chosen_one_is_neither_started_nor_let_out() {
    let (dir, p) = open("image");
    let changes: [fn(&mut Image); 4] = [
        |i| i.state[7] ^= 1,
        |i| i.disk[0].bytes[7] ^= 1,
        |i| i.held[0].place += 1,
        |i| i.held.clear(),
    ];
    for change in changes {
        let mut rig = Rig::new(A);
        let mut host = Wrong(change);
        let result = claim(
            &rig.book,
            request(0, Source::Save),
            &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
            &mut Door::new(&p, &mut host),
        );
        assert_eq!(result, Err(Refused::CannotSay));
        assert_eq!(p.read(A, 0, 16).unwrap(), [0; 16]);
    }
    let won = Rig::new(A).take(&p, 0).unwrap();
    let session = p.session(&won.grant).unwrap();
    let mut out = |_: Name, _: &[u8]| panic!("a frame of a wrong image left");
    let mut sender = Client::new(session.owner(), 5, session.channel(&mut out));
    for change in changes {
        let mut other = image(A);
        change(&mut other);
        assert_eq!(
            other.release(won, &mut sender),
            Err(door2::wire::Error::Invalid)
        );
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
    let mut door = Door::new(&p, &mut hooks);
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

/// Looks at the drive where another server may rely on it: after the number is recorded, and before the start is.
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
        Ok(image(A))
    }
    fn attach(&mut self, _: Owner) -> Result<(), Refused> {
        self.1.push(unwritten(self.0));
        Ok(())
    }
}

#[test]
fn the_disk_is_on_the_drive_before_a_number_and_a_start_are_recorded() {
    let (dir, p) = open("drive");
    let mut rig = Rig::new(A);
    let old = rig.take(&p, 0).unwrap();
    let mut sink = |_: Name, _: &[u8]| Ok(());
    let s = p.session(&old.grant).unwrap();
    Client::new(s.owner(), 5, s.channel(&mut sink))
        .write(row(A, 8))
        .unwrap();
    assert_ne!(unwritten(&dir), 0, "this file system does not say it");
    let mut drive = Drive(&dir, vec![]);
    claim(
        &rig.book,
        request(1, Source::Save),
        &mut rig.c.each_mut().map(|c| Some(c as &mut dyn Card)),
        &mut Door::new(&p, &mut drive),
    )
    .unwrap();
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
    let mut door = Door::new(&p, &mut host);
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
