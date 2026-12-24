//! A move that is called off for another reason than a loaded computer is not
//! asked again: the machine should have moved.

use super::*;

/// How the reason of a move begins, or how it ends, whose rounds used up the
/// time that all of them have together ([`straight::ROUNDS_AT_MOST`], 5 s in a
/// build for tests and 600 s in the product), or that was held still for too
/// long: on a loaded computer that happens to a move that is right.
const LOADED: [(&str, &str); 3] = [
    ("round ", " within 0 s"),
    ("the switch waited ", ""),
    ("", "s a moving machine may be held still"),
];

fn is_the_load(why: &str) -> bool {
    let is = |(begins, holds): &(&str, &str)| why.starts_with(begins) && why.contains(holds);
    LOADED.iter().any(is)
}

impl Bench {
    /// Has `machine` move to `to` and waits until it runs there: or else why
    /// not, at once for any reason but a loaded computer.
    async fn moves(&self, machine: &str, to: &str) -> Result<(), String> {
        let moving = async {
            loop {
                let before = self.placed(machine).and_then(|placed| placed.called_off);
                self.move_to(machine, to, Hold::Generous).await?;
                let why = loop {
                    if let Some(placed) = self.placed(machine)
                        && placed.moving.is_none()
                    {
                        let there = placed.on.as_deref() == Some(to);
                        let runs = placed.phase() == model::Phase::Running;
                        if there && runs && placed.arriving.is_none() {
                            return Ok(());
                        }
                        let off = placed.called_off.filter(|off| Some(off) != before.as_ref());
                        if let Some(off) = off.filter(|_| !there) {
                            break off.why;
                        }
                    }
                    tokio::time::sleep(Duration::from_millis(20)).await;
                };
                if !is_the_load(&why) {
                    return Err(why);
                }
                tracing::warn!(machine, to, %why, "the move is asked again");
            }
        };
        let within = tokio::time::timeout(PATIENCE, moving).await;
        within.unwrap_or_else(|_| Err(format!("not within {PATIENCE:?}")))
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
            .is_err_and(|why| !why.starts_with("not within")),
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
