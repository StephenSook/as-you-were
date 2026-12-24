// SPDX-License-Identifier: Apache-2.0
use door2::note::{Door, LIMIT, Note, Stop, Wait};
use std::{cell::RefCell, sync::mpsc, time::Instant};

const BOOT: &str = "14d3cb61-4f40-4f7d-a279-25d24d2da99e";
const AT: &str = "0000:01:00.0";
const ID: &str = "8086:159b";

#[test]
fn only_this_start_generation_and_function() {
    let note = Note::new(BOOT, 7, 13, AT, ID).unwrap();
    let mut raw = [0; Note::SIZE];
    note.write(&mut raw);
    let read = |raw: &[u8]| Note::read(raw, BOOT, 7, 13);
    let n = read(&raw).unwrap();
    assert_eq!(n, note);
    assert!(n.spare(AT, ID, |a| a == AT));
    assert!(!n.spare(AT, ID, |_| false));
    assert!(!n.spare("0000:01:00.1", ID, |_| panic!()));
    assert!(!n.spare(AT, "8086:159c", |_| panic!()));
    assert!(Note::read(&raw, BOOT, 8, 13).is_none());
    assert!(Note::read(&raw, BOOT, 7, 14).is_none());
    assert!(Note::read(&raw, &BOOT.replace('1', "2"), 7, 13).is_none());
    for i in 0..raw.len() {
        assert!(read(&raw[..i]).is_none());
        let mut torn = raw;
        torn[i] ^= 1;
        assert!(read(&torn).is_none(), "byte {i}");
    }
    for wrong in ["0000:01:00.8", "0000:01:20.0", "0000:01:../x"] {
        assert!(Note::new(BOOT, 7, 13, wrong, ID).is_none());
    }
}

#[test]
fn record_then_close_even_when_record_fails() {
    for (decision, record, closed, want) in [
        (Some(Door::Here), true, true, Ok(Door::Here)),
        (Some(Door::Away), true, true, Ok(Door::Away)),
        (None, true, true, Err(Stop::NoVote)),
        (Some(Door::Away), false, true, Err(Stop::Record)),
        (Some(Door::Here), true, false, Err(Stop::Bus)),
    ] {
        let (tx, rx) = mpsc::channel();
        if let Some(d) = decision {
            tx.send(d).unwrap();
        }
        drop(tx);
        let steps = RefCell::new(vec![]);
        let result = Wait::begin().finish(
            rx,
            |d| {
                assert_eq!(d, decision);
                steps.borrow_mut().push("closing");
                record
            },
            || {
                steps.borrow_mut().push("bus read back");
                closed
            },
        );
        assert_eq!(result, want);
        assert_eq!(steps.into_inner(), ["closing", "bus read back"]);
    }
}

#[test]
fn no_vote_by_limit() {
    let (_tx, rx) = mpsc::channel();
    let started = Instant::now();
    let answer = Wait::begin().finish(rx, |d| d.is_none(), || true);
    let elapsed = started.elapsed();
    eprintln!("vote limit {LIMIT:?}, record and close returned after {elapsed:?}");
    assert_eq!(answer, Err(Stop::NoVote));
    assert!(elapsed >= LIMIT);
}
