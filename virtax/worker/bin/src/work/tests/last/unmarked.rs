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
