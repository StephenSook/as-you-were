//! What a worker reads after its server lost power: its own copy of a live
//! layer's log is written to the server's disk without a sync, so a power cut
//! can leave that copy shorter than what the pool already has.
//!
//! A cut is made here by writing zeroes over the end of the newest file of the
//! local log, which is what a file whose last blocks were never written out
//! reads as.

use std::os::unix::fs::FileExt;

use super::*;

const BLOCK: u64 = 4096;
const SIZE: u64 = 64 * MIB;
/// Where the writes after the cut lie: past every write before it.
const LATER: u64 = 8000;

/// The newest file of `node`'s own copy of layer `layer`'s log.
fn newest_file(place: &Place, node: &str, layer: &str) -> std::path::PathBuf {
    let layer = place.dir.path().join(node).join("layers").join(layer);
    let newest = std::fs::read_dir(&layer)
        .expect("the layer's files")
        .filter_map(|entry| entry.ok()?.file_name().to_str()?.parse::<u32>().ok())
        .max()
        .expect("a file of the log");
    layer.join(newest.to_string())
}

/// Leaves `percent` of what the newest file of the local log holds, and
/// zeroes after it. Answers how many bytes are gone.
fn cut(place: &Place, percent: u64) -> u64 {
    let path = newest_file(place, "worker-0", "v-0");
    let held = std::fs::read(&path).expect("the log's file");
    let used = held
        .chunks(BLOCK as usize)
        .rposition(|block| block.iter().any(|byte| *byte != 0))
        .map_or(0, |last| (last as u64 + 1) * BLOCK);
    let keep = used * percent / 100 / BLOCK * BLOCK;
    std::fs::OpenOptions::new()
        .write(true)
        .open(&path)
        .expect("the log's file")
        .write_all_at(&vec![0; (used - keep) as usize], keep)
        .expect("zeroes");
    used - keep
}

/// Writes blocks 1 to `count`, each holding `mark` and its number, and
/// flushes after each as a guest's database does.
fn write_numbered(disk: &Disk, at: u64, count: u64, mark: u64) {
    for number in 1..=count {
        let mut block = vec![0; BLOCK as usize];
        block[..8].copy_from_slice(&(mark + number).to_le_bytes());
        disk.write((at + number) * BLOCK, &block).expect("a write");
        disk.flush().expect("a flush");
    }
}

/// How many of these blocks the disk still holds.
fn count_numbered(disk: &Disk, at: u64, count: u64, mark: u64) -> u64 {
    (1..=count)
        .filter(|number| {
            let mut block = vec![0; BLOCK as usize];
            disk.read((at + number) * BLOCK, &mut block)
                .expect("a read");
            block[..8] == (mark + number).to_le_bytes()
        })
        .count() as u64
}

fn opened(place: &Place, node: &str) -> (Arc<Engine>, Arc<Disk>) {
    place.record.put("v", SIZE, &[], Some("v-0"), Some(node));
    let engine = place.worker(node);
    let disk = engine.warm(&VolumeName::from("v")).expect("warm");
    (engine, disk)
}

/// Writes, waits until the engine says the pool has all of it, stops, and
/// cuts the local log.
fn written_and_cut(place: &Place, count: u64, percent: u64) {
    {
        let (engine, disk) = opened(place, "worker-0");
        write_numbered(&disk, 0, count, 0);
        settle(&engine);
        assert_eq!(
            disk.unpushed(),
            0,
            "the pool has every write before the cut"
        );
        let _ = engine.stop();
    }
    let gone = cut(place, percent);
    assert_eq!(
        gone == 0,
        percent == 100,
        "the cut is the one this test asks for"
    );
}

/// The pool has every write, and says so. A power cut then shortens only this
/// worker's own copy: the worker reads what the pool has, not the shorter copy.
#[test]
fn a_power_cut_loses_nothing_that_the_pool_already_had() {
    let mut wrong = Vec::new();
    for count in [40, 200, 600] {
        for percent in [100, 75, 50, 25] {
            let place = Place::small();
            written_and_cut(&place, count, percent);
            let (_engine, disk) = opened(&place, "worker-0");
            let found = count_numbered(&disk, 0, count, 0);
            println!(
                "{percent}% of the newest local file left: {found} of {count} writes read back"
            );
            if percent == 100 {
                assert_eq!(found, count, "with nothing cut, nothing is lost");
            } else if found != count {
                wrong.push((count, percent, found));
            }
        }
    }
    assert!(
        wrong.is_empty(),
        "{} of 9 cuts lost writes that were in the pool: {wrong:?}",
        wrong.len()
    );
}

/// After such a cut the worker goes on, and the pool gets every later write
/// too, and says so. A worker that has only the pool then reads the later
/// writes. The first worker does not end clean, as in a second cut.
/// `VIRTAX_TEST_REST` is how many seconds the pool is left alone before the
/// other worker reads it (0 when unset): a checkpoint written in that time
/// puts the pool right again.
#[test]
fn a_reader_of_the_pool_gets_what_was_written_after_a_power_cut() {
    let rest = std::env::var("VIRTAX_TEST_REST")
        .ok()
        .and_then(|seconds| seconds.parse().ok())
        .unwrap_or(0);
    let mut wrong = Vec::new();
    for count in [40, 200, 600] {
        for percent in [100, 75, 50] {
            for later in [1, 10, 50, 200, 600] {
                let place = Place::small();
                written_and_cut(&place, count, percent);
                let (engine, disk) = opened(&place, "worker-0");
                write_numbered(&disk, LATER, later, 1_000_000);
                settle(&engine);
                assert_eq!(disk.unpushed(), 0, "the pool has every later write");
                assert_eq!(count_numbered(&disk, LATER, later, 1_000_000), later);
                thread::sleep(Duration::from_secs(rest));
                std::mem::forget((engine, disk));

                let (_other, disk) = opened(&place, "worker-1");
                let found = count_numbered(&disk, LATER, later, 1_000_000);
                let before = count_numbered(&disk, 0, count, 0);
                println!(
                    "{percent}% left, {later} later writes: the pool's reader has {found} of them, and {before} of the {count} before the cut"
                );
                if percent == 100 {
                    assert_eq!(
                        (found, before),
                        (later, count),
                        "with nothing cut, both are whole"
                    );
                } else if found != later {
                    wrong.push((count, percent, later, found));
                }
            }
        }
    }
    assert!(
        wrong.is_empty(),
        "{} of 30 cuts hid later writes from a reader of the pool: {wrong:?}",
        wrong.len()
    );
}
