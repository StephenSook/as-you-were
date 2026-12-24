// SPDX-License-Identifier: Apache-2.0
use door2::card::{Card, Fault, Gone, Lane, Local, Played, Region, Slot};
use door2::vote::*;
use std::array;

const ROOT: Head = Head {
    owner: 1,
    save: 1,
    sent: 0,
    digest: [1; 32],
};
const STOP: Head = Head {
    save: 2,
    digest: [2; 32],
    ..ROOT
};
const LANES: [Lane; 4] = [
    Lane {
        writer: 1,
        boot: 11,
    },
    Lane {
        writer: 2,
        boot: 12,
    },
    Lane {
        writer: 1,
        boot: 13,
    },
    Lane {
        writer: 3,
        boot: 14,
    },
];
/// The owner numbers of a run: 2 to 7.
const NUMBERS: usize = 6;

fn request(i: usize, expected_epoch: u64) -> Request {
    Request {
        machine: 1,
        expected_epoch,
        destination: LANES[i].writer,
        boot: LANES[i].boot,
        slot: i,
        copy: Source::Save,
        empty: None,
    }
}

#[derive(Default)]
struct Pool {
    floor: u64,
    hush: u64,
    disk: Option<Head>,
    /// How many of its two batches the disk has of that state.
    batches: u8,
    active: Option<Owner>,
    starts: Vec<Owner>,
    previous: Option<Head>,
}
impl Receiver for Pool {
    fn hush(&mut self, g: &Grant) -> Result<(), Refused> {
        assert_eq!(g.votes().0.count_ones(), 2, "prepare quorum");
        self.hush = self.hush.max(g.owner().epoch);
        Ok(())
    }
    fn fence(&mut self, g: &Grant) -> Result<(), Refused> {
        let e = g.owner().epoch;
        if e < self.floor {
            return Err(Refused::Lost(self.floor));
        }
        assert!(self.hush >= e, "reset window");
        self.active = None;
        self.floor = e;
        Ok(())
    }
    fn restore(&mut self, g: &Grant, _: Source, _: Head) -> Result<(), Refused> {
        assert!(self.floor >= g.owner().epoch, "read before fence");
        Ok(())
    }
    fn put_disk(&mut self, g: &Grant, h: Head) -> Result<bool, Refused> {
        if self.floor != g.owner().epoch {
            return Err(Refused::Lost(self.floor));
        }
        assert_eq!(g.votes().1.count_ones(), 2, "put before the vote");
        if self.batches > 0
            && let Some(there) = self.disk
        {
            assert!(follows(there, h), "the disk has {there:?}, not {h:?}");
        }
        if self.disk.is_none_or(|d| d.digest != h.digest) {
            self.batches = 0;
        }
        self.disk = Some(h);
        self.batches += u8::from(self.batches < 2);
        Ok(self.batches == 2)
    }
    fn start(&mut self, g: &Grant, h: Head) -> Result<(), Refused> {
        let o = g.owner();
        if self.floor != o.epoch {
            return Err(Refused::Lost(self.floor));
        }
        assert_eq!(g.votes().1.count_ones(), 2, "accept quorum");
        assert_eq!((self.disk, self.batches), (Some(h), 2), "disk not put");
        assert!(
            self.active.is_none() && self.starts.iter().all(|p| p.epoch < o.epoch),
            "two owners"
        );
        self.active = Some(o);
        if let Some(last) = self.previous {
            assert!(
                follows(last, h),
                "started behind the previous agreed state: {last:?} then {h:?}"
            );
        }
        self.previous = Some(h);
        self.starts.push(o);
        if self.hush <= o.epoch {
            self.hush = 0
        }
        Ok(())
    }
}
/// Whether `next` is `last`, or a later state of the same machine.
fn follows(last: Head, next: Head) -> bool {
    let same = next.save == last.save && next.sent >= last.sent && next.digest == last.digest;
    next.save > last.save || same
}
fn cards(book: &Book) -> [Played; 3] {
    array::from_fn(|i| {
        let mut c = Played::new(Local::new(1, 1, LANES, &[], &[], book.bytes()).unwrap());
        book.initialize(i, &mut c, LANES[0]).unwrap();
        c
    })
}
fn refs(c: &mut [Played; 3]) -> [Option<&mut dyn Card>; 3] {
    c.each_mut().map(|x| Some(x as &mut dyn Card))
}

fn advance_to(a: &mut Attempt<'_>, c: &mut [Played; 3], pool: &mut Pool, until: Action) {
    for _ in 0..24 {
        if a.action() == until {
            return;
        }
        assert!(a.step(&mut refs(c), pool).is_none(), "unexpected end");
    }
    panic!("did not reach {until:?}")
}

fn control(case: u64, book: &Book, c: &mut [Played; 3], p: &mut Pool) {
    match case {
        0 => {
            let mut old = Attempt::new(book, request(0, 1), [0, 1, 2]).unwrap();
            advance_to(&mut old, c, p, Action::Start);
            let mut new = Attempt::new(book, request(1, 2), [1, 2, 0]).unwrap();
            advance_to(&mut new, c, p, Action::Restore);
            let result = old.step(&mut refs(c), p);
            assert_eq!(result, Some(Err(Refused::Lost(3))), "late Start");
            assert!(p.active.is_none());
        }
        1..=3 => {
            let mut nb = Attempt::new(book, request(1, 1), [0, 1, 2]).unwrap();
            let until = [Action::Restore, Action::PutDisk, Action::Start];
            advance_to(&mut nb, c, p, until[case as usize - 1]);
            let mut back = request(2, 2);
            back.copy = Source::Own(STOP);
            let w = claim(book, back, &mut refs(c), p).unwrap();
            if case == 1 {
                assert_eq!(w.from, STOP, "lost own copy")
            } else {
                assert_eq!(w.from, Head { owner: 2, ..ROOT }, "reused old copy")
            }
        }
        4 => {
            let mut req = request(2, 2);
            req.empty = Some(2);
            let mut a = Attempt::new(book, req, [0, 1, 2]).unwrap();
            a.step(&mut refs(c), p);
            assert_eq!(a.action(), Action::Hear, "heard only one");
            let mut m = refs(c);
            m[1] = None;
            assert_eq!(a.step(&mut m, p), Some(Err(Refused::CannotSay)));
            assert!(p.starts.is_empty());
        }
        5 => {
            let w = claim(book, request(0, 1), &mut refs(c), p).unwrap();
            let w2 = claim(book, request(1, 2), &mut refs(c), p).unwrap();
            let raw = Held {
                made: 1,
                identifiable: false,
            };
            assert!(raw.may_release(2, w.from.owner));
            assert!(!raw.may_release(3, w2.from.owner), "third raw send");
        }
        6 => {
            let mut m = refs(c);
            m[1] = None;
            m[2] = None;
            assert_eq!(
                claim(book, request(0, 1), &mut m, p),
                Err(Refused::CannotSay)
            );
            assert!(p.starts.is_empty());
        }
        _ => unreachable!(),
    }
}

struct Draw(u64);
impl Draw {
    fn pick(&mut self, n: usize) -> usize {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        (self.0 >> 32) as usize % n
    }
    fn order(&mut self) -> [usize; 3] {
        let mut v = [0, 1, 2];
        v.swap(2, self.pick(3));
        v.swap(1, self.pick(2));
        v
    }
}

#[derive(Default, Debug)]
struct Counts {
    wins: [usize; 2],
    crashes: usize,
    again: usize,
    delayed: usize,
    loss: usize,
    restart: usize,
    clean: usize,
    cuts: u32,
}

fn run(seed: u64, count: &mut Counts) {
    let mut rng = Draw(seed);
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut pool = Pool::default();
    let case = seed % 32;
    if case < 7 {
        control(case, &book, &mut c, &mut pool);
        c = cards(&book);
        pool = Pool::default();
    }
    let mut l2 = request(0, 1);
    if rng.pick(2) == 1 {
        l2.copy = Source::Exact(STOP)
    }
    let same = rng.pick(2) == 1;
    let mut a = [
        Attempt::new(&book, l2, rng.order()).unwrap(),
        Attempt::new(&book, request(1, if same { 1 } else { 2 }), rng.order()).unwrap(),
    ];
    let mut alive = [true, true];
    let mut again = [true, true];
    let mut pending: Option<usize> = None;
    let mut step = [0, 0];
    let mut won = [false, false];
    let cut = rng.pick(17);
    let doomed = rng.pick(2);
    let mut lost = None;
    for _ in 0..200 {
        // A claim that failed, or whose program ended, is made again under a later number by the same Linux.
        for i in 0..2 {
            if !alive[i] && again[i] && !won[i] && rng.pick(2) == 1 {
                a[i] = Attempt::new(&book, request(i, 3 + i as u64), rng.order()).unwrap();
                (alive[i], again[i]) = (true, false);
                count.again += 1;
            }
        }
        if !alive[0] && !alive[1] {
            break;
        }
        let mut i = rng.pick(2);
        if !alive[i] {
            i = 1 - i
        }
        if i == doomed && step[i] == cut {
            count.cuts |= 1 << cut;
            alive[i] = false;
            count.crashes += 1;
            continue;
        }
        if let Some(n) = pending
            && rng.pick(4) == 0
        {
            c[n].release().unwrap();
            count.delayed += 1;
            pending = None;
        }
        let missing = (rng.pick(12) == 0).then(|| rng.pick(3));
        if let Some(n) = a[i].voter()
            && lost != Some(n)
            && missing != Some(n)
        {
            let read = matches!(a[i].action(), Action::LookPrep | Action::LookAcc);
            match rng.pick(32) {
                0 if lost.is_none() => {
                    lost = Some(n);
                    count.loss += 1;
                }
                1 if read => c[n].inject(Fault::TornRead),
                2 if read => c[n].inject(Fault::WrongGeneration),
                3 if read => c[n].inject(Fault::LostCompletion),
                _ => {}
            }
        }
        let mut m = refs(&mut c);
        if let Some(n) = lost {
            m[n] = None
        }
        if let Some(n) = missing {
            m[n] = None;
        }
        if pending.is_none()
            && matches!(a[i].action(), Action::WritePrep | Action::WriteAcc)
            && let Some(n) = a[i].voter()
            && m[n].is_some()
            && rng.pick(9) == 0
        {
            c[n].inject(Fault::LateWrite);
            pending = Some(n);
            m = refs(&mut c);
            if let Some(k) = lost {
                m[k] = None
            }
        }
        let outcome = a[i].step(&mut m, &mut pool);
        step[i] += 1;
        if let Some(outcome) = outcome {
            alive[i] = false;
            if let Ok(w) = outcome {
                assert_eq!(pool.active, Some(w.grant.owner()), "start bypassed");
                count.wins[i] += 1;
                won[i] = true;
            }
        }
        if same {
            let second = pool.starts.iter().filter(|o| o.epoch == 2);
            assert!(second.count() <= 1, "same number won twice")
        }
        if pool.floor > 0 && pool.active.is_none() {
            assert!(pool.hush >= pool.floor)
        }
    }
    assert_eq!(alive, [false, false]);
    // Reconnect, Land: replay a real delayed write after the fresh ballot.
    let mut next = request(2, 5);
    next.empty = lost;
    if lost.is_some() {
        count.restart += 1
    }
    let w =
        claim(&book, next, &mut refs(&mut c), &mut pool).expect("no winner after faults stopped");
    assert_eq!(pool.active, Some(w.grant.owner()));
    if let Some(n) = pending {
        c[n].release().unwrap();
        count.delayed += 1;
    }
    let mut m = refs(&mut c);
    if let Some(n) = lost {
        m[n] = None
    }
    let w = claim(&book, request(3, 6), &mut m, &mut pool).unwrap();
    assert_eq!(w.from.owner, 6, "lost accepted state");
    count.clean += 1;
}

#[test]
fn races() {
    let seed = std::env::var("VOTE_SEED")
        .ok()
        .map(|s| s.parse::<u64>().unwrap())
        .unwrap_or(71_732_096);
    let runs = std::env::var("VOTE_RUNS")
        .ok()
        .map(|s| s.parse::<u64>().unwrap())
        .unwrap_or(100_000);
    assert!(runs > 0);
    println!("seed={seed} runs={runs} played network card");
    let mut count = Counts::default();
    for i in 0..runs {
        let s = seed.wrapping_add(i);
        if let Err(err) =
            std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| run(s, &mut count)))
        {
            eprintln!("caught run={} seed={s}", i + 1);
            std::panic::resume_unwind(err)
        }
    }
    println!("runs={runs} {count:?}");
    assert_eq!(count.clean as u64, runs);
    if runs >= 100_000 {
        assert!(
            count.wins.iter().all(|n| *n > 0)
                && count.restart > 0
                && count.loss > 0
                && count.delayed > 0
                && count.again > 0
        );
        assert_eq!(count.cuts & 0xffff, 0xffff);
    }
}

#[test]
fn a_bad_read_is_no_vote() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    for fault in [Fault::WrongGeneration, Fault::LostCompletion, Fault::Reset] {
        let mut c = cards(&book);
        let mut p = Pool::default();
        let mut a = Attempt::new(&book, request(0, 1), [0, 1, 2]).unwrap();
        advance_to(&mut a, &mut c, &mut p, Action::LookPrep);
        c[0].inject(fault);
        let mut m = refs(&mut c);
        m[2] = None;
        let result = (0..24).find_map(|_| a.step(&mut m, &mut p));
        assert_eq!(result, Some(Err(Refused::CannotSay)));
        assert_eq!(p.floor, 0);
    }
    let mut c = cards(&book);
    c[0] = Played::new(Local::new(1, 1, LANES, &[], &[], book.bytes()).unwrap());
    let mut m = refs(&mut c);
    m[2] = None;
    let mut p = Pool::default();
    assert_eq!(
        claim(&book, request(0, 1), &mut m, &mut p),
        Err(Refused::CannotSay)
    );
    assert_eq!(p.floor, 0);
}

#[test]
fn a_later_preparation_prevents_a_late_accept() {
    // Of the same start of Linux, or of a neighbour.
    for by in [0, 1] {
        late_accept(by);
    }
}
fn late_accept(by: usize) {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut first = request(0, 1);
    first.copy = Source::Exact(STOP);
    let mut early = Attempt::new(&book, first, [0, 1, 2]).unwrap();
    let mut late = Attempt::new(&book, request(by, 2), [0, 1, 2]).unwrap();
    advance_to(&mut early, &mut c, &mut p, Action::WriteAcc);
    advance_to(&mut late, &mut c, &mut p, Action::Hush);
    let one = (0..24)
        .find_map(|_| early.step(&mut refs(&mut c), &mut p))
        .unwrap();
    let two = (0..24)
        .find_map(|_| late.step(&mut refs(&mut c), &mut p))
        .unwrap()
        .unwrap();
    assert_eq!(one, Err(Refused::Lost(3)));
    assert_eq!(two.from, ROOT);
}

#[test]
fn own_and_crash_copies_must_fit_the_agreed_history() {
    for source in [Source::Exact, Source::Own] {
        for h in [Head { owner: 2, ..STOP }, Head { save: 0, ..ROOT }] {
            let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
            let mut c = cards(&book);
            let mut p = Pool::default();
            let mut req = request(0, 1);
            req.copy = source(h);
            assert_eq!(
                claim(&book, req, &mut refs(&mut c), &mut p),
                Err(Refused::CannotSay)
            );
            assert!(p.starts.is_empty());
        }
    }
}

#[test]
fn one_claim_made_twice_starts_one_machine() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    claim(&book, request(0, 1), &mut refs(&mut c), &mut p).unwrap();
    // The program under the claim started again and does not know how far it came.
    assert_eq!(
        claim(&book, request(0, 1), &mut refs(&mut c), &mut p),
        Err(Refused::CannotSay)
    );
    assert_eq!(p.starts.len(), 1);
}

const VOTES: Region = Region {
    machine: 1,
    generation: 1,
    slot: Slot::Votes,
};

#[test]
fn an_acceptance_that_did_not_land_is_no_vote() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut a = Attempt::new(&book, request(0, 1), [0, 1, 2]).unwrap();
    advance_to(&mut a, &mut c, &mut p, Action::LookAcc);
    // The card called the write done, and the memory does not have it.
    c[0].write(VOTES, LANES[0], 2 * 96, &[0; 96]).unwrap();
    let mut m = refs(&mut c);
    m[2] = None;
    let result = (0..24).find_map(|_| a.step(&mut m, &mut p));
    assert_eq!(result, Some(Err(Refused::CannotSay)));
}

#[test]
fn a_half_written_field_is_no_vote() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut first = request(0, 1);
    first.copy = Source::Exact(STOP);
    let mut a = Attempt::new(&book, first, [0, 1, 2]).unwrap();
    advance_to(&mut a, &mut c, &mut p, Action::Start);
    // Of the accepted state only the half with the numbers landed in two memories.
    for m in &mut c[..2] {
        let whole = m.read(VOTES, LANES[0], 2 * 96, 96).unwrap();
        assert_ne!(whole[48..], [0; 48]);
        m.write(VOTES, LANES[0], 2 * 96 + 48, &[0; 48]).unwrap();
    }
    assert_eq!(
        claim(&book, request(1, 2), &mut refs(&mut c), &mut p),
        Err(Refused::CannotSay)
    );
}

/// The memories after a claim that brought this state into the vote, in a group of its own with the same writers.
fn accepted(book: &Book, by: usize, state: Head) -> [Played; 3] {
    let mut c = cards(book);
    let mut req = request(by, 1);
    req.copy = Source::Exact(state);
    claim(book, req, &mut refs(&mut c), &mut Pool::default()).unwrap();
    c
}
/// Brings the two fields of a writer's place from one memory into another.
fn bring(from: &mut Played, to: &mut Played, writer: usize) {
    let at = (1 + 2 * writer * NUMBERS) * 96;
    let both = from.read(VOTES, LANES[0], at, 2 * 96).unwrap();
    assert_ne!(both[96..], [0; 96]);
    to.write(VOTES, LANES[0], at, &both).unwrap();
}
const OTHER: Head = Head {
    digest: [3; 32],
    ..STOP
};

// By the rules no two states get one number. If two are there all the same, no program may pick one of them.
#[test]
fn two_states_of_one_owner_number_give_no_vote() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut ours = accepted(&book, 0, STOP);
    let mut theirs = accepted(&book, 1, OTHER);
    let asked = |m: &mut [Option<&mut dyn Card>; 3]| {
        let mut p = Pool::default();
        (claim(&book, request(3, 2), m, &mut p), p.floor)
    };
    let nothing = (Err(Refused::CannotSay), 0);
    let ([a, ..], [_, b, _]) = (&mut ours, &mut theirs);
    assert_eq!(asked(&mut [Some(a), Some(b), None]), nothing, "in two");
    let mut ours = accepted(&book, 0, STOP);
    for (from, to) in theirs.iter_mut().zip(&mut ours).take(2) {
        bring(from, to, 1);
    }
    let [a, b, _] = &mut ours;
    assert_eq!(asked(&mut [Some(a), Some(b), None]), nothing, "in one");
}

#[test]
fn an_acceptance_of_another_state_in_its_own_place_is_no_vote() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut others = accepted(&book, 0, OTHER);
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut req = request(0, 1);
    req.copy = Source::Exact(STOP);
    let mut a = Attempt::new(&book, req, [0, 1, 2]).unwrap();
    advance_to(&mut a, &mut c, &mut p, Action::LookAcc);
    bring(&mut others[0], &mut c[0], 0);
    let mut m = refs(&mut c);
    m[2] = None;
    let result = (0..24).find_map(|_| a.step(&mut m, &mut p));
    assert_eq!(result, Some(Err(Refused::CannotSay)), "counted as its own");
}

/// A memory that shows a promise in every second reading. What it shows is whole each time.
struct Wavering(Played, usize);
impl Card for Wavering {
    fn read(&mut self, r: Region, l: Lane, off: usize, n: usize) -> Result<Vec<u8>, Gone> {
        let mut b = self.0.read(r, l, off, n)?;
        if n > 96 {
            self.1 += 1;
            if self.1 % 2 == 1 {
                b[96..2 * 96].fill(0);
            }
        }
        Ok(b)
    }
    fn write(&mut self, r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        self.0.write(r, l, off, b)
    }
    fn close(&mut self, w: u64, b: u64) -> Result<(), Gone> {
        self.0.close(w, b)
    }
}

#[test]
fn a_memory_that_does_not_say_the_same_twice_gives_no_vote() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut early = Attempt::new(&book, request(0, 1), [0, 1, 2]).unwrap();
    advance_to(&mut early, &mut c, &mut Pool::default(), Action::Hush);
    let [c0, mut c1, _] = c;
    let mut c0 = Wavering(c0, 0);
    let mut m: [Option<&mut dyn Card>; 3] = [Some(&mut c0), Some(&mut c1), None];
    let result = claim(&book, request(1, 2), &mut m, &mut Pool::default());
    assert_eq!(result, Err(Refused::CannotSay), "one look was enough");
}

#[test]
fn a_memory_that_forgot_what_it_was_told_gives_no_vote() {
    for until in [Action::LookPrep, Action::WriteAcc, Action::LookAcc] {
        let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
        let mut c = cards(&book);
        let mut p = Pool::default();
        let mut a = Attempt::new(&book, request(0, 1), [0, 1, 2]).unwrap();
        advance_to(&mut a, &mut c, &mut p, until);
        // Two servers started again and made the group anew, against the rule for a live one.
        c = cards(&book);
        let mut m = refs(&mut c);
        m[2] = None;
        let result = (0..24).find_map(|_| a.step(&mut m, &mut p));
        assert_eq!(result, Some(Err(Refused::CannotSay)), "after {until:?}");
        assert!(p.starts.is_empty());
    }
}

#[test]
fn an_abandoned_preparation_does_not_spend_the_linux_boot() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut early = Attempt::new(&book, request(0, 1), [0, 1, 2]).unwrap();
    advance_to(&mut early, &mut c, &mut p, Action::Fence);
    let won =
        claim(&book, request(0, 2), &mut refs(&mut c), &mut p).expect("retry after preparation");
    assert_eq!(won.grant.owner().epoch, 3);
    assert_eq!(
        early.step(&mut refs(&mut c), &mut p),
        Some(Err(Refused::Lost(3)))
    );
    assert_eq!(p.active, Some(won.grant.owner()));
}

#[test]
fn a_failed_claim_does_not_spend_the_start_of_a_server() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut m = refs(&mut c);
    (m[1], m[2]) = (None, None);
    let alone = claim(&book, request(0, 1), &mut m, &mut p);
    assert_eq!(alone, Err(Refused::CannotSay));
    let won = claim(&book, request(0, 2), &mut refs(&mut c), &mut p).expect("the next number");
    assert_eq!(won.grant.owner().epoch, 3);
}

/// A memory in which something changes between any two readings.
struct Restless(Played, usize);
impl Card for Restless {
    fn read(&mut self, r: Region, l: Lane, off: usize, n: usize) -> Result<Vec<u8>, Gone> {
        let mut b = self.0.read(r, l, off, n)?;
        if n > 96 {
            self.1 += 1;
            b[n - 1] ^= self.1 as u8;
        }
        Ok(b)
    }
    fn write(&mut self, r: Region, l: Lane, off: usize, b: &[u8]) -> Result<(), Gone> {
        self.0.write(r, l, off, b)
    }
    fn close(&mut self, w: u64, b: u64) -> Result<(), Gone> {
        self.0.close(w, b)
    }
}

#[test]
fn a_reading_that_another_claimant_disturbed_is_done_again_and_not_for_ever() {
    let book = Book::new(1, 1, LANES.to_vec(), NUMBERS, ROOT).unwrap();
    let mut c = cards(&book);
    let mut p = Pool::default();
    let mut a = Attempt::new(&book, request(0, 1), [0, 1, 2]).unwrap();
    for look in [Action::LookPrep, Action::LookAcc] {
        advance_to(&mut a, &mut c, &mut p, look);
        c[0].inject(Fault::TornRead);
        let mut m = refs(&mut c);
        m[2] = None;
        assert_eq!(a.step(&mut m, &mut p), None);
    }
    let mut m = refs(&mut c);
    m[2] = None;
    let result = (0..24).find_map(|_| a.step(&mut m, &mut p));
    assert!(
        result.expect("no end").is_ok(),
        "one memory lost, one disturbed"
    );

    let [c0, mut c1, _] = cards(&book);
    let mut c0 = Restless(c0, 0);
    let mut m: [Option<&mut dyn Card>; 3] = [Some(&mut c0), Some(&mut c1), None];
    let result = claim(&book, request(0, 1), &mut m, &mut Pool::default());
    assert_eq!(result, Err(Refused::CannotSay));
    assert!(c0.1 <= 10, "read {} times", c0.1);
}
