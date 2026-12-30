use std::sync::Arc;
use std::time::Duration;

use tokio_util::sync::CancellationToken;

use super::{Kept, Region, on_own_thread_every, with_region};
use crate::cluster::Local;
use crate::state::State;

#[test]
fn a_worker_whose_runtime_is_kept_busy_still_reports_its_usage() {
    let directory = tempfile::tempdir().unwrap();
    let local = Arc::new(
        Local::open(
            "worker-0".into(),
            directory.path().join("record.json"),
            || State::new(64 << 20, Vec::new()),
        )
        .unwrap(),
    );
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap();
    runtime.block_on(async {
        let stop = CancellationToken::new();
        let measuring = tokio::spawn(on_own_thread_every(
            Arc::clone(&local),
            stop.clone(),
            false,
            Arc::default(),
            Duration::from_millis(50),
        ));
        tokio::task::yield_now().await;
        std::thread::sleep(Duration::from_secs(1));
        assert!(
            local.told_usage().is_some(),
            "the usage is told while the worker's own runtime does not get to run"
        );
        stop.cancel();
        measuring.await.unwrap().unwrap();
    });
}

#[test]
fn the_first_usage_is_told_as_the_worker_starts_and_says_nothing_measured_over_time() {
    let directory = tempfile::tempdir().unwrap();
    let local = Arc::new(
        Local::open(
            "worker-0".into(),
            directory.path().join("record.json"),
            || State::new(64 << 20, Vec::new()),
        )
        .unwrap(),
    );
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap();
    runtime.block_on(async {
        let stop = CancellationToken::new();
        let measuring = tokio::spawn(on_own_thread_every(
            Arc::clone(&local),
            stop.clone(),
            false,
            Arc::default(),
            Duration::from_secs(3600),
        ));
        let began = std::time::Instant::now();
        while local.told_usage().is_none() && began.elapsed() < Duration::from_secs(2) {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        let told = local
            .told_usage()
            .expect("the first usage is told at once, not a whole interval after the start");
        assert_eq!(told.cpu, 0.0, "no time has passed to measure the cpu over");
        assert!(told.cpus > 0 && told.memory_total > 0);
        stop.cancel();
        measuring.await.unwrap().unwrap();
    });
}

/// How often a host that keeps `kept` told its usage, and how often the
/// cluster's entry was to be put right, after some reports.
fn told_and_recorded(kept: Kept) -> (usize, usize) {
    let directory = tempfile::tempdir().unwrap();
    let local = Arc::new(
        Local::open(
            "worker-0".into(),
            directory.path().join("record.json"),
            || State::new(64 << 20, Vec::new()),
        )
        .unwrap(),
    );
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap();
    runtime.block_on(async {
        let stop = CancellationToken::new();
        let measuring = tokio::spawn(with_region(
            Arc::clone(&local),
            stop.clone(),
            false,
            Arc::default(),
            Duration::from_millis(10),
            move || kept,
        ));
        let began = std::time::Instant::now();
        while local.told().0 < 5 && began.elapsed() < Duration::from_secs(10) {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        stop.cancel();
        measuring.await.unwrap().unwrap();
    });
    local.told()
}

#[test]
fn only_a_host_that_keeps_a_region_looks_after_each_report_whether_it_is_written_down() {
    let region = Kept::Region(Region {
        pages: 1 << 30,
        free: 1 << 30,
    });
    for kept in [region, Kept::NotHeard] {
        let (told, recorded) = told_and_recorded(kept);
        assert!(told >= 5);
        assert_eq!(recorded, told, "once for each report of {kept:?}");
    }
    let (told, recorded) = told_and_recorded(Kept::Nothing);
    assert!(told >= 5);
    assert_eq!(recorded, 0, "virtax's own reports are all that is sent");
}
