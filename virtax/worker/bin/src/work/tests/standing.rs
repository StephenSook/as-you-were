//! A machine that a save holds still, and the worker's looks at it.

use super::raised::{Host, Working, soon};
use super::*;

impl Host {
    /// The machine's vmm, as a save calls it: beside the worker.
    fn vmm(&self) -> crate::vmm::Orders {
        let running = self.processes.running.lock().unwrap();
        crate::vmm::orders(running.keys().next().expect("its vmm"))
    }

    /// The phase its vmm says it is in.
    pub(super) async fn is(&self) -> i32 {
        let holding = self
            .vmm()
            .holding(vmm::HoldingRequest::default())
            .await
            .unwrap();
        match holding.into_inner().holding {
            Some(vmm::holding_answer::Holding::Busy(busy)) => busy.phase,
            other => panic!("it has no machine: {other:?}"),
        }
    }

    pub(super) async fn pause(&self) {
        self.vmm().pause(vmm::PauseRequest {}).await.unwrap();
    }

    async fn resume(&self) {
        self.vmm().resume(vmm::ResumeRequest {}).await.unwrap();
    }
}

pub(super) const PAUSED: i32 = machine::Phase::Paused as i32;
pub(super) const RUNNING: i32 = machine::Phase::Running as i32;

async fn runs(host: &Host) {
    tokio::time::timeout(Duration::from_secs(10), async {
        while host.is().await != RUNNING {
            host.wake();
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .expect("it runs again in time");
}

async fn works(name: &str) -> (Host, Working) {
    let host = Host::new(name).await;
    let working = host.work_with(None, &host.local);
    working.passes(2, &host).await;
    (host, working)
}

/// Without a word of a save the worker lets a machine run that somebody
/// paused: that is what a save has to say so against. With it the machine
/// stands for as long as the save goes on, and runs when the save lets it.
#[tokio::test]
async fn a_machine_stands_for_as_long_as_its_save_goes_on() {
    let (host, working) = works("stands").await;
    host.pause().await;
    runs(&host).await;

    let standing = &working.shared.standing;
    let still = standing.begin(&host.machine).expect("no other save");
    host.pause().await;
    working.passes(10, &host).await;
    assert_eq!(host.is().await, PAUSED);
    assert!(
        standing.begin(&host.machine).is_none(),
        "one save at a time"
    );
    standing.quiet_for(&host.machine, Duration::from_secs(9));
    working.passes(5, &host).await;
    assert_eq!(host.is().await, PAUSED);
    assert!(standing.goes_on(&still));
    standing.quiet_for(&host.machine, Duration::from_secs(9));
    working.passes(5, &host).await;
    assert_eq!(host.is().await, PAUSED, "counted from its last word");
    host.resume().await;
    assert!(standing.over(still), "nobody let it run before");
    assert_eq!(
        host.phase(),
        Phase::Running,
        "the cluster saw nothing of it"
    );

    host.pause().await;
    runs(&host).await;
    working.end().await;
    host.end();
}

/// A save that says nothing more is over: the machine is let run, and the
/// save learns that it counts for nothing, also once another save began.
#[tokio::test]
async fn a_save_that_says_nothing_more_does_not_leave_its_machine_standing() {
    let (host, working) = works("not-for-ever").await;
    let standing = &working.shared.standing;
    let still = standing.begin(&host.machine).expect("no other save");
    host.pause().await;
    working.passes(5, &host).await;
    assert_eq!(host.is().await, PAUSED);
    standing.quiet_for(&host.machine, Duration::from_secs(10));
    runs(&host).await;
    assert!(!standing.goes_on(&still), "it ran meanwhile");
    let next = standing.begin(&host.machine).expect("the last one is over");
    assert!(!standing.goes_on(&still));
    assert!(!standing.over(still), "it counts for nothing");
    assert!(standing.over(next), "and takes nothing from the next");
    working.end().await;
    host.end();
}

/// A person who stops the machine does not wait for its save.
#[tokio::test]
async fn a_machine_that_stands_for_a_save_can_be_stopped() {
    let (host, working) = works("stopped-in-a-save").await;
    let still = working.shared.standing.begin(&host.machine).unwrap();
    host.pause().await;
    working.passes(3, &host).await;
    host.wants(Phase::Stopped).await;
    soon("it is stopped", || host.phase() == Phase::Stopped).await;
    soon("its vmm is ended", || host.processes.count() == 0).await;
    assert!(!working.shared.standing.over(still));
    working.end().await;
    host.end();
}

/// The worker is started again in the middle of a save: that save died with
/// the worker before, so the machine is let run.
#[tokio::test]
async fn a_worker_started_again_lets_a_machine_run_that_a_save_left() {
    let (host, working) = works("save-before").await;
    let _still = working.shared.standing.begin(&host.machine).unwrap();
    host.pause().await;
    working.passes(3, &host).await;
    working.end().await;
    assert_eq!(host.is().await, PAUSED);
    let working = host.work_with(None, &host.local);
    runs(&host).await;
    working.end().await;
    host.end();
}

/// A machine whose resume was not answered may have run. That a save holds it
/// still now does not take that back: whoever asks is not told that it did not
/// run here.
#[tokio::test]
async fn a_machine_that_stands_for_a_save_is_not_said_to_have_not_run() {
    use crate::work::runs::{self, Answer, answer};
    let (host, working) = works("may-have-run").await;
    let still = working.shared.standing.begin(&host.machine).unwrap();
    host.pause().await;
    let its = &working.shared.runs;
    runs::gone(its, &host.machine);
    runs::unsure(its, &host.machine);
    working.passes(5, &host).await;
    assert_eq!(host.is().await, PAUSED);
    assert_eq!(answer(its, &host.machine, None, true), Answer::CannotTell);
    assert!(working.shared.standing.over(still));
    working.end().await;
    host.end();
}

/// A machine that came back paused, as one that was held still for a save when
/// the Linux ended, is let run once it is this worker's again.
#[tokio::test]
async fn a_machine_that_came_back_paused_is_let_run() {
    let host = Host::new("back-paused").await;
    host.write(&host.record());
    host.pause().await;
    let working = host.work(raised::NOW);
    soon("it is this worker's again", || !host.file().exists()).await;
    runs(&host).await;
    working.passes(5, &host).await;
    assert_eq!((host.phase(), host.starts()), (Phase::Running, 1));
    working.end().await;
    host.end();
}
