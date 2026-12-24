
/// EXPERIMENT of lane strict, not for a commit as it stands: two joins of
/// one disk at once. A machine came back before its storage server; the
/// monitor asks again and again for its disk. The storage server is started
/// and stopped where it stands, so that the join that is out stays out. Then
/// the machine is paused and resumed: the resume asks for the disk too.
/// When the storage server goes on, it has two askers for one disk. The
/// disk has to answer again. No gate: the machine is not strict.
#[tokio::test(flavor = "multi_thread")]
#[ignore = "needs what tests/rounds/monitor.sh gives it"]
async fn a_machine_resumed_while_the_join_of_its_disk_is_out_has_its_disk() {
    let plays = number("VIRTAX_TRY_ENDS", 3);
    // The control: the same play without the pause and the resume.
    let pauses = number("VIRTAX_TRY_PAUSES", 1) == 1;
    let mut wrong = 0;
    for at in 0..plays {
        let mut round = Round::start(2).await;
        round.work(Duration::from_millis(500)).await;
        let stopped = round.stop(Control::None).await;
        let dir = round.directory.path().to_owned();
        let (tables, cluster) = (Round::tables(&dir), round.cluster.clone());
        // The monitor first: it asks for its disk again and again.
        round.go_on(stopped.left).await.unwrap();
        let storage = Storage::start(&dir, &tables, &cluster, true).await;
        storage.freeze();
        // Long enough for the monitor's next asking to be out, at a storage server that stands.
        tokio::time::sleep(Duration::from_millis(400)).await;
        let mut orders = round.vmm().orders.clone();
        let resumed = if pauses {
            orders.pause(PauseRequest {}).await.unwrap();
            let mut orders = orders.clone();
            Some(tokio::spawn(async move {
                orders.resume(ResumeRequest {}).await.map(|_| ()).map_err(|no| no.message().to_owned())
            }))
        } else {
            None
        };
        // The resume's own asking is out too by now.
        tokio::time::sleep(Duration::from_millis(300)).await;
        storage.thaw();
        round.storage = Some(storage);
        let first = match resumed {
            Some(resumed) => format!("{:?}", tokio::time::timeout(Duration::from_secs(40), resumed).await.map(|said| said.unwrap())),
            None => String::from("not asked"),
        };
        let seen = round.seen.clone();
        let done = |says: &Says| says.number("writes") + says.number("reads");
        let enough = done(&seen.says()) + number("VIRTAX_TRY_DISK_THREADS", 24);
        let began = Instant::now();
        let mut answers = false;
        let mut last = String::new();
        while began.elapsed() < Duration::from_secs(100) && !answers {
            if pauses && let Err(refused) = orders.resume(ResumeRequest {}).await {
                last = refused.message().to_owned();
            }
            answers = until(Duration::from_secs(2), || done(&seen.says()) > enough).await;
        }
        let after = began.elapsed().as_millis();
        let mut after_restart = false;
        if !answers {
            drop(round.storage.take());
            round.storage = Some(Storage::start(&dir, &tables, &cluster, true).await);
            let again = Instant::now();
            while again.elapsed() < Duration::from_secs(60) && !after_restart {
                if pauses && let Err(refused) = orders.resume(ResumeRequest {}).await {
                    last = refused.message().to_owned();
                }
                after_restart = until(Duration::from_secs(2), || done(&seen.says()) > enough).await;
            }
        }
        result(&format!(
            "two joins at once ({pauses}), play {at}: the first resume said {first}; its disk answers again: {answers} after {after} ms; the last refusal of a resume: {last:?}; after a new storage server: {after_restart}",
        ));
        wrong += u64::from(!answers);
    }
    assert_eq!(wrong, 0);
}
