//! The disk of a strict machine, asked for as its vmm and a receiver do: over
//! the storage server's own socket, with each server a process of its own.
use std::fs;
use std::os::unix::fs::{FileExt as _, symlink};
use std::process::Stdio;
use std::time::Instant;

use tonic::{Code, Status};
use virtax_storage::tail::{self, Agreed};
use virtax_storage::{BeginStrictRequest, EndStrictRequest, PutToSaveRequest, StrictAnswer};

use super::durability::{AtWork, Machine, NAME, READ, WRITE, attach, front, pattern, table};
use super::handover::{KEEPS, Place, Program, listens};
use super::*;

const ROOM: u64 = 72 << 20;

pub(super) async fn begin(server: &Server) -> Result<StrictAnswer, Status> {
    let begins = BeginStrictRequest {
        volume: NAME.into(),
        room: ROOM,
    };
    let answer = server.storage().begin_strict(begins).await;
    answer.map(tonic::Response::into_inner)
}

async fn end(server: &Server) -> Result<(), Status> {
    let ends = EndStrictRequest {
        volume: NAME.into(),
    };
    server.storage().end_strict(ends).await.map(|_| ())
}

pub(super) async fn put(server: &Server, file: &Path, epoch: u64) -> Result<StrictAnswer, Status> {
    let puts = PutToSaveRequest {
        volume: NAME.into(),
        file: file.display().to_string(),
        epoch,
        room: ROOM,
    };
    let answer = server.storage().put_to_save(puts).await;
    answer.map(tonic::Response::into_inner)
}

/// Asks until the answer is more than "not yet".
async fn answered<T>(ask: impl AsyncFn() -> Result<T, Status>) -> Result<T, Status> {
    let start = Instant::now();
    loop {
        match ask().await {
            Err(not_yet) if not_yet.code() == Code::Unavailable => {
                assert!(start.elapsed() < PATIENCE, "{not_yet:?}");
            }
            answer => return answer,
        }
        tokio::time::sleep(Duration::from_millis(5)).await;
    }
}

fn batches(file: &Path) -> tail::Cut {
    let file = fs::File::open(file).unwrap();
    tail::read(&|at, into: &mut [u8]| file.read_exact_at(into, at)).unwrap()
}

/// A storage server with its worker, whose record is in `record`.
async fn serves(place: &Place, run: &Server, record: &Path) -> (Program, AtWork) {
    let program = place.starts(run, &KEEPS, Stdio::inherit());
    listens(&run.link()).await;
    let worker = AtWork::at(run, record).await;
    listens(&run.blocks()).await;
    (program, worker)
}

/// A machine whose disk is attached here for the first time.
async fn machine(run: &Server) -> Machine {
    let mut link = front(&virtax_storage::vhost_socket(&run.blocks(), &NAME.into()));
    table(&mut link, None);
    let memory = tempfile::tempfile().unwrap();
    memory.set_len(Machine::BYTES).unwrap();
    Machine::of(memory, link)
}

/// What the machine wrote after the save was seen by no one outside: the
/// neighbour's disk has none of it.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_neighbour_serves_the_disk_as_the_save_has_it() {
    let (place, run) = (Place::new(), Place::run());
    let record = place.root.path();
    let (first, worker) = serves(&place, &run, record).await;
    attach(&run).await.unwrap();
    let strict = answered(async || begin(&run).await).await.unwrap();
    let own = PathBuf::from(&strict.file);
    let writes = machine(&run).await;
    for block in 0..100 {
        writes.one(WRITE, block, 1);
    }
    let saved = batches(&own);
    assert_eq!(saved.layer.to_string(), strict.layer);
    assert_eq!(saved.end.sequence, strict.sequence + 100);
    let save = record.join("save");
    fs::copy(&own, &save).unwrap();
    Agreed::open(&own).unwrap().to(saved.end.sequence);
    for block in 0..50 {
        writes.one(WRITE, block, 2);
    }
    // While the machine runs, neither its own vmm nor a receiver changes that.
    for asked in [begin(&run).await, put(&run, &save, 2).await] {
        assert_eq!(asked.unwrap_err().code(), Code::Unavailable);
    }
    drop((first, worker));

    // The record names each of the two servers by the same name.
    let (second, next) = (Place::new(), Place::run());
    symlink(record.join("pool"), second.root.path().join("pool")).unwrap();
    let (_serves, _worker) = serves(&second, &next, record).await;
    let taken = answered(async || put(&next, &save, 2).await).await.unwrap();
    assert_eq!(taken.sequence, saved.end.sequence);
    assert_eq!(taken.layer, strict.layer);
    let refused = answered(async || put(&next, &save, 1).await).await;
    let refused = refused.expect_err("an older owner's");
    assert_eq!(refused.code(), Code::FailedPrecondition, "{refused:?}");

    attach(&next).await.unwrap();
    let reads = machine(&next).await;
    for block in 0..100 {
        let (_, wrong) = reads.one(READ, block, 1);
        assert!(!wrong, "block {block} is not as the save has it");
    }
    // Strict from its first write on, and no longer than its vmm says. The
    // cleaner of the log can add batches of its own.
    reads.one(WRITE, 7, 3);
    let kept = PathBuf::from(&taken.file);
    let newest = batches(&kept).batches;
    assert!(
        newest
            .iter()
            .any(|batch| batch.bytes.ends_with(&pattern(7, 3)))
    );
    end(&next).await.unwrap();
    assert!(!kept.exists());
    assert!(!reads.one(READ, 7, 3).1);
}

/// Its newest batches would be gone with the server.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_storage_server_that_keeps_nothing_has_no_strict_machine() {
    let (place, run) = (Place::new(), Place::run());
    let _serves = place.starts(&run, &[], Stdio::inherit());
    listens(&run.blocks()).await;
    let nothing = place.root.path().join("save");
    for asked in [
        begin(&run).await.map(|_| ()),
        end(&run).await,
        put(&run, &nothing, 2).await.map(|_| ()),
    ] {
        assert_eq!(asked.unwrap_err().code(), Code::FailedPrecondition);
    }
}
