//! Writes that wait together for room in the pool: is what the disk reads
//! afterwards the newest that was answered?
//!
//! Put this file into worker/storage/tests/ of virtax v0.1.19 and run
//!   cargo test --locked -p virtax-storage --test overwritten -- --nocapture
//! It changes nothing in the source. It needs no root and no network.

use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Barrier, Mutex};
use std::time::Duration;

use virtax_storage::engine::{
    AnyLayer, Asking, Chain, Cluster, Engine, EngineConfig, FilePool, LayerName, MemoryLayerName,
    NoSuchLayer, NoSuchPoint, NoSuchVolume, NodeName, PIECES, PointId, PoolFull, PoolIo, PoolName,
    Segment, Told, Use, Volume, VolumeName,
};

const MIB: u64 = 1 << 20;
const SEGMENT: u64 = 4 * MIB;
const SEGMENTS: u64 = 256;
const WRITERS: u64 = 8;
const EACH: usize = 256 << 10;

/// A cluster of one worker and one disk, whose pool is full while `full`.
struct Small {
    given: Mutex<Vec<Segment>>,
    full: AtomicBool,
}

impl Cluster for Small {
    fn volume(&self, name: &VolumeName) -> Result<(Volume, Vec<Segment>), Asking<NoSuchVolume>> {
        let volume = Volume {
            name: name.clone(),
            size: 64 * MIB,
            chain: Chain {
                frozen: Vec::new(),
                live: Some(LayerName::from("disk-0")),
            },
            open: Some(NodeName::from("worker")),
            left: None,
        };
        Ok((volume, self.given.lock().unwrap().clone()))
    }

    fn segment(&self, layer: AnyLayer) -> Result<Segment, Asking<PoolFull>> {
        let mut given = self.given.lock().unwrap();
        if self.full.load(Ordering::SeqCst) || given.len() as u64 == SEGMENTS {
            return Err(Asking::No(PoolFull));
        }
        let at = given.len() as u64 * SEGMENT;
        given.push(Segment {
            on: PoolName::from("pool"),
            at,
            usage: Use::Held {
                by: NodeName::from("worker"),
                layer,
            },
        });
        Ok(given[given.len() - 1].clone())
    }

    fn layer(&self, layer: &MemoryLayerName) -> Result<Vec<Segment>, Asking<NoSuchLayer>> {
        let layer = layer.clone();
        Err(Asking::No(NoSuchLayer { layer }))
    }

    fn state(&self, _: &PointId) -> Result<Vec<Segment>, Asking<NoSuchPoint>> {
        Ok(Vec::new())
    }

    fn place(&self, _: &PoolName, at: u64) -> Result<Vec<Segment>, String> {
        let given = self.given.lock().unwrap();
        Ok(given.iter().filter(|one| one.at == at).cloned().collect())
    }

    fn tell(&self, _: Told) {}
}

/// What writer `writer` writes in turn `turn` of round `round`: every sector
/// says which write it is of.
fn bytes(round: u64, writer: u64, turn: u64) -> Vec<u8> {
    let name = format!("round {round:>4} writer {writer} write {turn}");
    let mut sector = vec![0u8; 512];
    sector[..name.len()].copy_from_slice(name.as_bytes());
    sector.repeat(EACH / 512)
}

/// Each writer has 256 KiB of the disk to itself and writes it three times,
/// each time once the write before is answered. The pool is full as they
/// begin and has room again after 300 ms. Then each reads its own place.
#[test]
fn a_disk_reads_the_newest_answered_write() {
    let dir = tempfile::tempdir().unwrap();
    let pool = FilePool::create(&dir.path().join("pool"), SEGMENTS * SEGMENT, 512).unwrap();
    let cluster = Arc::new(Small {
        given: Mutex::new(Vec::new()),
        full: AtomicBool::new(false),
    });
    let engine = Engine::new(EngineConfig {
        node: NodeName::from("worker"),
        local: dir.path().join("local"),
        pools: HashMap::from([(PoolName::from("pool"), Arc::new(pool) as Arc<dyn PoolIo>)]),
        chunk: 2 * MIB,
        segment: SEGMENT,
        cluster: cluster.clone(),
        pieces: PIECES,
    })
    .unwrap();
    let disk = engine.warm(&VolumeName::from("disk")).unwrap();
    let rounds = 20;
    let mut old = 0;
    for round in 0..rounds {
        cluster.full.store(true, Ordering::SeqCst);
        let start = Barrier::new(WRITERS as usize);
        std::thread::scope(|scope| {
            for writer in 0..WRITERS {
                let (disk, start) = (&disk, &start);
                scope.spawn(move || {
                    start.wait();
                    for turn in 1..=3 {
                        let at = writer * EACH as u64;
                        disk.write(at, &bytes(round, writer, turn)).unwrap();
                    }
                });
            }
            std::thread::sleep(Duration::from_millis(300));
            cluster.full.store(false, Ordering::SeqCst);
        });
        for writer in 0..WRITERS {
            let mut read = vec![0; EACH];
            disk.read(writer * EACH as u64, &mut read).unwrap();
            if read != bytes(round, writer, 3) {
                old += 1;
                let first = read.split(|byte| *byte == 0).next().unwrap_or_default();
                println!(
                    "round {round}, writer {writer}: the newest answered write is 3, the disk reads \"{}\"",
                    String::from_utf8_lossy(first)
                );
            }
        }
    }
    assert_eq!(
        old,
        0,
        "of {} places read, so many have an older write than the newest answered one",
        rounds * WRITERS
    );
}
