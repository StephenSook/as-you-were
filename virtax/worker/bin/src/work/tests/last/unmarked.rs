use super::*;

/// That a machine arrives cannot be written down: a worker that brings machines
/// back does not say that its last is here, since the one started after it would
/// not know of it. The machine stays where it is, and comes when its last is sent
/// again and that can be written. A worker that brings none back takes the
/// machine all the same, as it always did.
#[tokio::test]
async fn a_last_is_refused_while_its_mark_cannot_be_written_down() {
    for raises in [true, false] {
        let mut coming = coming_to(None, |_| {}, None, raises).await;
        let marks = coming._directory.path().join("arriving.json");
        // A folder is in the place of the file.
        std::fs::create_dir_all(marks.join("in-the-way")).unwrap();
        coming
            .client
            .pages(tokio_stream::iter(vec![page(0, 0xab)]))
            .await
            .expect("the pages are held");
        let its_last = || tokio_stream::iter(last(&[9, 9], 4096, 0xcd));
        let answer = coming.client.last(its_last()).await;
        assert_eq!(answer.is_err(), raises, "{answer:?}");
        std::fs::remove_dir_all(&marks).unwrap();
        if let Err(refused) = answer {
            assert!(
                refused.message().contains("cannot be written down"),
                "{refused}"
            );
            assert!(lock(&coming.shared.arriving).is_empty());
            assert!(coming.processes.taken_states().is_empty());
            coming
                .client
                .last(its_last())
                .await
                .expect("it is taken once it can be written down");
        }
        coming.agreed(Phase::Running);
        want(&coming.local, phase_of("m", Phase::Running)).await;
        coming.ran_from_its_last();
        coming.end().await;
    }
}

/// Two machines move here, and the drive takes its time with the mark of the
/// first: the pages and the last of the other one are laid meanwhile. The first
/// is not said to be here before its mark is on the drive.
#[tokio::test(flavor = "multi_thread", worker_threads = 6)]
async fn while_one_machine_is_marked_the_pages_of_another_are_laid() {
    use durable::recording::Step;
    let another = |state: &mut State| {
        let its = state.machines.get_mut(&MachineId::from("m")).unwrap();
        its.wanted = Phase::Running;
        let mut other = its.clone();
        other.disks = Vec::new();
        other.regions[0].layers = vec!["m.base".into(), "o.own".into()];
        state.machines.insert(MachineId::from("o"), other);
    };
    let mut coming = coming_to(None, another, None, true).await;
    let expected = crate::proto::ExpectRequest {
        machine: "o".into(),
        from: "worker-0".into(),
        ..Default::default()
    };
    coming.client.expect(expected).await.expect("expected");
    let first = tokio_stream::iter(vec![page(0, 0xab)]);
    coming.client.pages(first).await.expect("held");
    let marks = coming._directory.path().join("arriving.json");
    let aside = coming._directory.path().join("arriving.json.new");
    *coming.steps.slow.lock().unwrap() = Some(aside.clone());
    let sends = |chunks: Vec<crate::proto::LastChunk>| {
        let mut client = coming.client.clone();
        tokio::spawn(async move { client.last(tokio_stream::iter(chunks)).await })
    };
    let its_last = sends(last(&[9, 9], 4096, 0xcd));
    let writes = |steps: &[Step]| steps.contains(&Step::Sync(aside.clone()));
    until_steps(&coming, "its mark is being written", writes).await;

    let soon = Duration::from_secs(5);
    let others = crate::proto::PageChunk {
        machine: "o".into(),
        ..page(0, 0x0e)
    };
    let mut client = coming.client.clone();
    let others = client.pages(tokio_stream::iter(vec![others]));
    let held = tokio::time::timeout(soon, others).await;
    held.expect("the other one's pages wait for no mark")
        .expect("held");
    let mut others = last(&[7, 7], 4096, 0x0f);
    for chunk in &mut others {
        chunk.machine = "o".into();
    }
    let others_last = sends(others);
    let laid = ("virtax-o".to_owned(), 4096);
    tokio::time::timeout(soon, async {
        while !coming.memory.0.lock().unwrap().pages.contains_key(&laid) {
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    })
    .await
    .expect("nor does its last");
    assert!(!its_last.is_finished() && !marks.exists());

    *coming.steps.slow.lock().unwrap() = None;
    for answer in [its_last, others_last] {
        answer.await.unwrap().expect("it is here, and marked");
    }
    let marked: Vec<String> = serde_json::from_slice(&std::fs::read(&marks).unwrap()).unwrap();
    assert_eq!(marked, ["m", "o"]);
    coming.end().await;
}

/// A move of attempt "newer" is called off while the last of its machine is
/// taken, by a call that names `attempt`: what the last was answered.
async fn called_off_as_its_last_comes(
    attempt: &str,
    last_is_first: bool,
) -> (Coming, Result<(), tonic::Status>) {
    let wanted = |state: &mut State| {
        let its = state.machines.get_mut(&MachineId::from("m")).unwrap();
        its.wanted = Phase::Running;
    };
    let mut coming = coming_to(None, wanted, None, true).await;
    coming.expect_attempt("newer").await;
    // A layer that was brought for it, to be cleaned up behind the call.
    let brought = MemoryLayerName::from("m.brought");
    let now = std::time::Instant::now();
    lock(&coming.shared.bringing).insert(brought.clone(), now);
    {
        let mut expecting = lock(&coming.shared.expecting);
        let expected = expecting.get_mut(&MachineId::from("m")).unwrap();
        assert!(expected.layers.insert(brought.clone()));
    }
    let shared = Arc::clone(&coming.shared);
    coming.steps.watching(move || {
        let bringing = shared.bringing.try_lock();
        let is_there = bringing.is_ok_and(|layers| layers.contains_key(&brought));
        is_there.to_string()
    });
    let first = crate::proto::PageChunk {
        attempt: "newer".into(),
        ..page(0, 0xab)
    };
    let first = tokio_stream::iter(vec![first]);
    coming.client.pages(first).await.expect("held");
    let (sends, sent) = tokio::sync::mpsc::unbounded_channel();
    for mut chunk in last(&[9, 9], 4096, 0xcd) {
        chunk.attempt = "newer".into();
        sends.send(chunk).unwrap();
    }
    let mut client = coming.client.clone();
    let its_last = tokio::spawn(async move {
        let sent = tokio_stream::wrappers::UnboundedReceiverStream::new(sent);
        client.last(sent).await
    });
    let until = async |what: &str, so: &dyn Fn() -> bool| {
        let waits = async {
            while !so() {
                tokio::time::sleep(Duration::from_millis(2)).await;
            }
        };
        let waited = tokio::time::timeout(Duration::from_secs(10), waits).await;
        waited.unwrap_or_else(|_| panic!("{what}"));
    };
    let laid = ("virtax-m".to_owned(), 4096);
    until("its pages are laid", &|| {
        coming.memory.0.lock().unwrap().pages.contains_key(&laid)
    })
    .await;

    // Both wait for the lock of the machine, one after the other.
    let id = MachineId::from("m");
    let machine = coming.shared.receive_lock(&id);
    let held_up = machine.lock().await;
    let before = Arc::strong_count(&machine);
    let mut sends = Some(sends);
    if last_is_first {
        drop(sends.take());
        until("its last waits", &|| {
            its_last.is_finished() || Arc::strong_count(&machine) > before
        })
        .await;
    }
    let waiting = Arc::strong_count(&machine);
    let mut client = coming.client.clone();
    let call = crate::proto::ForgetRequest {
        attempt: attempt.into(),
        machine: "m".into(),
        from: "worker-0".into(),
    };
    let called_off = tokio::spawn(async move { client.forget(call).await });
    until("the call waits", &|| Arc::strong_count(&machine) > waiting).await;
    let waiting = Arc::strong_count(&machine);
    if !last_is_first {
        drop(sends.take());
        until("its last waits", &|| {
            its_last.is_finished() || Arc::strong_count(&machine) > waiting
        })
        .await;
    }
    drop(held_up);
    called_off.await.unwrap().expect("it is called off");
    let answer = its_last.await.unwrap().map(drop);
    assert!(coming.memory.0.lock().unwrap().regions.is_empty());
    (coming, answer)
}

/// Whether the machine is marked as one that arrives here, by what the worker
/// has in its memory and by what is on the drive.
fn marked(coming: &Coming) -> (bool, bool) {
    let marks = coming._directory.path().join("arriving.json");
    let marks = std::fs::read_to_string(marks).unwrap_or_default();
    let here = lock(&coming.shared.arriving).contains(&MachineId::from("m"));
    (here, marks.contains("\"m\""))
}

/// Whichever comes first, the last or the call that calls its own attempt off,
/// the machine is not marked as one that arrives here afterwards.
#[tokio::test]
async fn a_move_called_off_as_its_last_comes_leaves_no_mark() {
    for last_is_first in [true, false] {
        let (coming, answer) = called_off_as_its_last_comes("newer", last_is_first).await;
        assert_eq!(marked(&coming), (false, false), "{answer:?}");
        assert_eq!(answer.is_ok(), last_is_first, "{answer:?}");
        if last_is_first {
            // Before all other cleaning: a worker that ends in it leaves none.
            use durable::recording::Step;
            let marks = coming._directory.path().join("arriving.json");
            let watched = coming.steps.watched();
            let taken_back = watched.iter().rfind(|(step, _)| match step {
                Step::Rename(_, to) | Step::Remove(to) => *to == marks,
                _ => false,
            });
            let (_, still_to_clean) = taken_back.expect("it was marked");
            assert_eq!(still_to_clean, "true", "{watched:?}");
        }
        coming.end().await;
    }
}

/// A call that names no attempt, as a worker that started again sends one, comes
/// late and meets a newer move, whose sender is told that its last is here. The
/// machine stays marked. Switched here, it is not started from its disks: the
/// worker that it left still has its memory.
#[tokio::test]
async fn a_late_call_that_names_no_attempt_leaves_the_mark_of_a_newer_move() {
    let (mut coming, answer) = called_off_as_its_last_comes("", true).await;
    answer.expect("the sender is told that it is here");
    super::restarted::switched(&coming);
    let told = coming.client.run(crate::proto::RunRequest {
        machine: "m".into(),
        at: coming.local.position(),
        sends_again: true,
    });
    let told = told.await;
    assert_eq!(coming.processes.ran(), 0, "from its disks: {told:?}");
    assert!(told.is_err(), "{told:?}");
    assert_eq!(marked(&coming), (true, true));
    coming.end().await;
}
