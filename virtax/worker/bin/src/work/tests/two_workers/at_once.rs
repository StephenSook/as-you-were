//! A move that is called off for another reason than a loaded computer is not
//! asked again: the machine should have moved.

use super::*;

impl Bench {
    /// Has `machine` move to `to` and waits until it runs there, or else says
    /// why it does not, as the other tests here do.
    pub(super) async fn moves(&self, machine: &str, to: &str) -> Result<(), String> {
        let before = self.placed(machine).and_then(|placed| placed.called_off);
        self.move_to(machine, to, Hold::Generous).await?;
        self.until_moved_asking_again(machine, to, before, Hold::Generous, false)
            .await
    }
}

/// A machine whose disk is written moves there and back, each time as it is
/// asked. That this sees a move that is called off is shown before, by one to
/// a worker that cannot run the machine.
#[tokio::test(flavor = "multi_thread")]
async fn a_move_is_not_called_off_for_another_reason_than_a_loaded_computer() {
    use std::sync::atomic::Ordering::SeqCst;
    let bench = Bench::up(18, None).await;
    let (moved, disk) = (String::from("mch-o"), String::from("dsk-mch-o"));
    bench.machine(&moved, "worker-0").await;
    let writing = Writing::start(&moved, &disk, &bench.serves());
    bench.ok("the first writes", writing.until_written(LEG).await);
    writing.moving(true);
    let starts = &bench.sides[1].processes.starts;
    let cannot_run = |cannot| {
        starts.unfit.store(cannot, SeqCst);
        starts.refusing.store(cannot, SeqCst);
    };
    cannot_run(true);
    let why = bench.moves(&moved, "worker-1").await;
    assert!(
        why.as_ref()
            .is_err_and(|why| !why.contains("asked again each time")),
        "it says at once why the machine did not move: {why:?}"
    );
    cannot_run(false);
    bench
        .until_on(&moved, "worker-0", model::Phase::Running)
        .await;
    for to in ["worker-1", "worker-0", "worker-1", "worker-0"] {
        let moves = bench.moves(&moved, to).await;
        bench.ok(&format!("the move to {to}"), moves);
        bench.check(&format!("the move to {to}"), &[&disk]);
        bench.ok("the read back", writing.read_back().await);
    }
    let _ = writing.end();
    bench.down().await;
}
