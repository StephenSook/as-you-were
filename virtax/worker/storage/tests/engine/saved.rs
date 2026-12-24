//! The disks of one machine as a save of it has them, for a judge that is not
//! this program: `tests/rounds/tail.py`. It gets what each write was, in the
//! order of the answers, and each disk read out whole on the next server.

use std::io::Write as _;

use super::kept::{HERE, SIZE, Server};
use super::strict::{Shared, dies};
use super::*;

use virtax_storage::tail::{self, Agreed, Cut};

const DISKS: [&str; 3] = ["a", "b", "c"];
const NEXT: &str = "worker-1";
const ROOM: u64 = 32 * MIB;
const SECTOR: u64 = 512;

/// A write to the pool that did not land yet.
struct Asked {
    at: u64,
    data: Arc<[u8]>,
    done: WriteDone,
}

/// Writes land in the pool, and are answered, in the opposite order of the one
/// in which they were asked for.
struct Backwards {
    pool: Arc<dyn PoolIo>,
    asked: Mutex<Vec<Asked>>,
    turned: AtomicU64,
}

impl Backwards {
    fn land(&self) {
        let asked = std::mem::take(&mut *self.asked.lock().expect("what is asked"));
        let others = asked.len().saturating_sub(1) as u64;
        self.turned.fetch_add(others, Ordering::Relaxed);
        for Asked { at, data, done } in asked.into_iter().rev() {
            done(self.pool.write(at, &data));
        }
    }
}

impl Through for Backwards {
    fn inner(&self) -> &dyn PoolIo {
        self.pool.as_ref()
    }

    fn write_then(&self, at: u64, data: Arc<[u8]>, done: WriteDone) {
        let mut asked = self.asked.lock().expect("what is asked");
        asked.push(Asked { at, data, done });
    }
}

through!(Backwards);

fn layer(disk: &str) -> String {
    format!("{disk}-0")
}

/// The file with the newest batches of `disk` on server `kept`.
fn file(place: &Place, disk: &str) -> std::path::PathBuf {
    virtax_storage::kept_disk(&place.dir.path().join("kept"), disk).join(tail::NAME)
}

fn opened_by(place: &Place, node: &str) {
    for disk in DISKS {
        let live = layer(disk);
        place.record.put(disk, SIZE, &[], Some(&live), Some(node));
    }
}

/// A machine that says of each write what it was, once it is answered.
struct Machine<'a> {
    server: &'a Server,
    said: std::fs::File,
    number: u64,
}

impl Machine<'_> {
    fn says(&mut self, line: std::fmt::Arguments<'_>) {
        writeln!(self.said, "{line}").expect("it is said");
    }

    /// Each sector says which write it is of, and which sector it is.
    fn does(&mut self, disk: &str, what: &str, first: u64, sectors: u64) {
        self.number += 1;
        let number = self.number;
        let open = self.server.engine.disk(&disk.into()).expect("it is open");
        let (at, bytes) = (first * SECTOR, sectors * SECTOR);
        match what {
            "zeroes" => open.write_zeroes(at, bytes),
            "discard" => open.discard(at, bytes),
            _ => {
                let mut data = Vec::new();
                for sector in first..first + sectors {
                    data.extend(format!("{disk} {number} {sector} ").into_bytes());
                    data.resize(((sector - first + 1) * SECTOR) as usize, b'.');
                }
                open.write(at, &data)
            }
        }
        .expect("it is answered");
        self.says(format_args!("{what} {disk} {number} {first} {sectors}"));
    }

    /// Small writes, large ones that go over the end of a segment, zeroes and
    /// discards, many over what an earlier one wrote.
    fn works(&mut self, seed: u64) {
        for index in 0..18 {
            let first = (seed * 7 + index * 5) % 60 * 512 + seed % 8;
            for disk in DISKS {
                match index % 6 {
                    5 => self.does(disk, "zeroes", first, 128),
                    4 => self.does(disk, "discard", first + 8, 64),
                    3 => self.does(disk, "write", first, 2048),
                    small => self.does(disk, "write", first, 1 << small),
                }
            }
        }
    }

    fn saves(&mut self, place: &Place, to: &Path) {
        std::fs::create_dir(to).expect("a folder for the save");
        for disk in DISKS {
            std::fs::copy(file(place, disk), to.join(disk)).expect("a copy of its batches");
        }
        let name = to.file_name().expect("a name").display().to_string();
        self.says(format_args!("{name}"));
    }
}

fn read_out(engine: &Engine, to: &Path, kind: &str) {
    for disk in DISKS {
        let open = engine.disk(&disk.into()).expect("it is open");
        let mut whole = vec![0; SIZE as usize];
        open.read(0, &mut whole).expect("the whole disk");
        std::fs::write(to.join(format!("{kind}-{disk}")), whole).expect("it is written down");
    }
}

fn cut_of(save: &Path, disk: &str) -> Cut {
    let saved = std::fs::File::open(save.join(disk)).expect("a disk of the save");
    let read = |at, into: &mut [u8]| std::os::unix::fs::FileExt::read_exact_at(&saved, into, at);
    tail::read(&read).expect("a cut")
}

/// The part of `disk` in save `save` is agreed. Answers how far the pool gets
/// by that. The log can have a batch of the cleaner behind it by now.
fn agree(place: &Place, disk: &str, save: &Path) -> u64 {
    let end = cut_of(save, disk).end;
    let word = Agreed::open(&file(place, disk)).expect("the word");
    word.to(end.sequence);
    end.at
}

fn until(what: &str, is: impl Fn() -> bool) {
    let began = Instant::now();
    while !is() {
        assert!(began.elapsed() < Duration::from_secs(60), "{what}");
        thread::sleep(Duration::from_millis(5));
    }
}

#[test]
#[ignore = "run by tests/rounds/tail.py, which judges it"]
fn the_disks_of_a_save() {
    let to = std::env::var_os("TAIL_OUT").expect("a folder in TAIL_OUT");
    let to = Path::new(&to);
    let place = Place::small();
    opened_by(&place, HERE);
    let pool = Arc::new(Backwards {
        pool: place.base(),
        asked: Mutex::default(),
        turned: AtomicU64::new(0),
    });
    let over = Arc::new(AtomicBool::new(false));
    let lands = {
        let (pool, over) = (pool.clone(), over.clone());
        thread::spawn(move || {
            while !over.load(Ordering::Acquire) {
                thread::sleep(Duration::from_millis(3));
                pool.land();
            }
        })
    };
    let owner = Server::boots_on(&place, HERE, "a", None, pool.clone());
    let said = std::fs::File::create(to.join("writes.txt")).expect("a list of the writes");
    let mut machine = Machine {
        server: &owner,
        said,
        number: 0,
    };
    for disk in DISKS {
        owner.engine.warm(&disk.into()).expect("a volume warms");
    }
    machine.works(1);
    for disk in DISKS {
        until("it is strict", || {
            let strict = owner.engine.begin_strict(&disk.into(), ROOM);
            strict.expect("strict").is_some()
        });
    }
    machine.works(2);
    machine.saves(&place, &to.join("save-1"));
    for disk in DISKS {
        let end = agree(&place, disk, &to.join("save-1"));
        until("the pool has the first save", || {
            stats(&owner.engine, &layer(disk)).pushed == end
        });
    }
    for seed in 3..6 {
        machine.works(seed);
    }
    for disk in DISKS {
        machine.does(disk, "row", 100_000, 1);
    }
    machine.saves(&place, &to.join("save-2"));
    // The owner has it from two of three for one disk, and its pushes land.
    // It dies before it hears that for the others.
    let end = agree(&place, "b", &to.join("save-2"));
    until("the pool has the second save of a disk", || {
        stats(&owner.engine, &layer("b")).pushed == end
    });
    machine.works(6);
    for disk in DISKS {
        let batches = cut_of(&to.join("save-2"), disk).batches;
        let in_segments: BTreeSet<u64> = batches.iter().map(|it| it.at / place.segment).collect();
        let (batches, segments) = (batches.len(), in_segments.len());
        machine.says(format_args!("segments {disk} {segments} {batches}"));
    }
    let turned = pool.turned.load(Ordering::Relaxed);
    machine.says(format_args!("turned {turned}"));
    let mut said = machine.said;
    dies(&place, owner);
    over.store(true, Ordering::Release);
    lands.join().expect("the pool");

    // What a server finds that has the pool alone.
    let was = Shared::of(&place);
    let alone = place.worker("worker-2");
    opened_by(&place, "worker-2");
    for disk in DISKS {
        alone.warm(&disk.into()).expect("the pool has a disk");
    }
    read_out(&alone, to, "pool");
    assert!(alone.stop());
    was.back(&place);

    // The next owner. First with one disk of an older save, and with a file
    // that has the end of one save and batches of the other.
    opened_by(&place, NEXT);
    let next = Server::boots_as(&place, NEXT, "a", None);
    let mixed = to.join("mixed");
    let mut spliced = std::fs::read(to.join("save-2/a")).expect("the second save");
    let first = std::fs::read(to.join("save-1/a")).expect("the first save");
    let batches = 4 * 4096;
    spliced[batches..].copy_from_slice(&first[batches..]);
    std::fs::write(&mixed, spliced).expect("a file of two saves");
    for (disk, from) in [("b", to.join("save-1/b")), ("a", mixed)] {
        let put = next.engine.put_to_save(&disk.into(), &from, 2, ROOM);
        match put {
            Err(EngineError::NotPut { why, .. }) => {
                writeln!(said, "refused {disk} {why:?}").expect("it is said");
            }
            other => panic!("{disk}: {other:?}"),
        }
    }
    for disk in DISKS {
        let from = to.join("save-2").join(disk);
        let put = next.engine.put_to_save(&disk.into(), &from, 2, ROOM);
        let strict = put.expect("put").expect("the pool has all but the save");
        writeln!(said, "put {disk} {}", strict.end.sequence).expect("it is said");
    }
    read_out(&next.engine, to, "restored");
    next.ends();
}
