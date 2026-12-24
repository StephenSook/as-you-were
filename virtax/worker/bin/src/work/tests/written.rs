//! What a machine wrote, told to its move and to its saves.

use super::*;
use crate::memory::Memory;
use crate::work::straight::Run;
use crate::work::written::{Target, Written};

const PAGE: u64 = 4096;
const AT: u64 = 1 << 30;

/// A machine with one region, which starts at [`AT`] in its memory.
struct Machine {
    id: MachineId,
    module: FakeMemory,
    memory: Arc<dyn Memory>,
    written: Arc<Written>,
}

impl Machine {
    fn new() -> Self {
        let module = FakeMemory::default();
        Self {
            id: "mch_written".into(),
            memory: Arc::new(module.clone()),
            module,
            written: Arc::default(),
        }
    }

    fn regions() -> Vec<(RegionName, u64, u64)> {
        vec![("region-1".into(), AT, 64 * MIB)]
    }

    fn writes(&self, pages: &[u64]) {
        let runs = pages.iter().map(|page| (page * PAGE, PAGE));
        self.module.0.lock().unwrap().pending.extend(runs);
    }

    async fn begin(&self, target: Target) -> anyhow::Result<()> {
        self.written
            .begin(&self.memory, &self.id, target, Self::regions())
            .await
    }

    /// The pages told to `target`, each as often as it was told.
    async fn told(&self, target: Target) -> Result<Vec<u64>, String> {
        let regions = Self::regions();
        let told = self
            .written
            .written_for(&self.memory, &self.id, target, regions);
        let pages = |run: Run| (0..run.len / PAGE).map(move |page| (run.at - AT) / PAGE + page);
        told.await
            .map(|runs| runs.into_iter().flat_map(pages).collect())
            .map_err(|error| format!("{error:#}"))
    }
}

/// The module tells each page once, and both the move and the saves are told
/// it, whoever of them asked: also a page that only a begin took.
#[tokio::test]
async fn a_written_page_is_told_to_the_move_and_to_the_saves() {
    let machine = Machine::new();
    machine.writes(&[1]);
    machine.begin(Target::Save).await.unwrap();
    machine.writes(&[5, 6]);
    machine.begin(Target::Move).await.unwrap();
    machine.writes(&[2, 6]);
    assert_eq!(machine.told(Target::Move).await.unwrap(), [2, 6]);
    machine.written.brought(&machine.id, Target::Move);
    machine.writes(&[9]);
    assert_eq!(machine.told(Target::Save).await.unwrap(), [2, 5, 6, 9]);
    machine.written.brought(&machine.id, Target::Save);
    assert_eq!(machine.told(Target::Move).await.unwrap(), [9]);
    assert!(machine.told(Target::Save).await.unwrap().is_empty());
}

/// A save that did not go through is told its pages again with the next.
#[tokio::test]
async fn what_was_told_is_told_again_until_it_is_in_the_copy() {
    let machine = Machine::new();
    machine.begin(Target::Save).await.unwrap();
    machine.writes(&[7, 3]);
    assert_eq!(machine.told(Target::Save).await.unwrap(), [7, 3]);
    machine.writes(&[4, 7]);
    assert_eq!(machine.told(Target::Save).await.unwrap(), [3, 4, 7]);
    machine.written.brought(&machine.id, Target::Save);
    machine.writes(&[4]);
    assert_eq!(machine.told(Target::Save).await.unwrap(), [4]);
    machine.written.brought(&machine.id, Target::Save);

    // The module tells runs of pages, and one may begin within another.
    let runs = |runs: &[(u64, u64)]| {
        let runs = runs.iter().map(|(page, pages)| (page * PAGE, pages * PAGE));
        machine.module.0.lock().unwrap().pending.extend(runs);
    };
    runs(&[(1, 4)]);
    assert_eq!(machine.told(Target::Save).await.unwrap(), [1, 2, 3, 4]);
    runs(&[(3, 3), (8, 1)]);
    let told = machine.told(Target::Save).await.unwrap();
    assert_eq!(told, [1, 2, 3, 4, 5, 8], "each page once");
}

/// An ask that fails may have taken marks: nobody is told a list with holes.
#[tokio::test]
async fn an_ask_that_fails_ends_the_list_of_everyone() {
    for fails in ["the move's ask", "the move's begin", "its own ask"] {
        let machine = Machine::new();
        machine.begin(Target::Save).await.unwrap();
        if fails != "the move's begin" {
            machine.begin(Target::Move).await.unwrap();
        }
        machine.writes(&[1]);
        {
            let mut module = machine.module.0.lock().unwrap();
            module.failing_ask = Some(module.asked);
        }
        match fails {
            "the move's ask" => drop(machine.told(Target::Move).await.unwrap_err()),
            "the move's begin" => drop(machine.begin(Target::Move).await.unwrap_err()),
            _ => drop(machine.told(Target::Save).await.unwrap_err()),
        }
        machine.writes(&[2]);
        for target in [Target::Move, Target::Save] {
            let why = machine.told(target).await.unwrap_err();
            assert!(!why.is_empty(), "{fails}: {target:?}");
        }
        let why = machine.told(Target::Save).await.unwrap_err();
        assert!(why.contains("not known any more"), "{fails}: {why}");
        machine.begin(Target::Save).await.unwrap();
        machine.writes(&[3]);
        assert_eq!(machine.told(Target::Save).await.unwrap(), [3], "{fails}");
    }
}

/// A move whose work is cut while the module answers takes nothing with it.
#[tokio::test]
async fn an_ask_that_is_cut_short_loses_nothing() {
    let machine = Machine::new();
    machine.begin(Target::Save).await.unwrap();
    machine.begin(Target::Move).await.unwrap();
    machine.writes(&[8]);
    let (answered, go_on) = (std::sync::mpsc::channel(), std::sync::mpsc::channel::<()>());
    machine.module.0.lock().unwrap().on_ask = Some(Box::new(move |_| {
        let _ = answered.0.send(());
        let _ = go_on.1.recv_timeout(Duration::from_secs(10));
    }));
    let asking = tokio::spawn({
        let (written, memory, id) = (
            Arc::clone(&machine.written),
            Arc::clone(&machine.memory),
            machine.id.clone(),
        );
        async move {
            written
                .written_for(&memory, &id, Target::Move, Machine::regions())
                .await
        }
    });
    let within = Duration::from_secs(10);
    tokio::task::spawn_blocking(move || answered.1.recv_timeout(within))
        .await
        .unwrap()
        .expect("the module is asked");
    asking.abort();
    assert!(asking.await.unwrap_err().is_cancelled());
    drop(go_on.0);
    assert_eq!(machine.told(Target::Save).await.unwrap(), [8]);
}

/// Who did not begin, or whose machine's memory is given up, has no list, and
/// is told so in place of a part of what was written.
#[tokio::test]
async fn without_a_begin_nothing_is_told() {
    let machine = Machine::new();
    assert!(machine.told(Target::Move).await.is_err());
    machine.begin(Target::Move).await.unwrap();
    machine.begin(Target::Save).await.unwrap();
    machine.written.over(&machine.id, Target::Move);
    machine.writes(&[1]);
    assert!(machine.told(Target::Move).await.is_err());
    assert_eq!(machine.told(Target::Save).await.unwrap(), [1]);
    machine.written.forget(&machine.id);
    assert!(machine.told(Target::Save).await.is_err());
}
