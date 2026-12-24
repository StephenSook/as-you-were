//! A machine that runs while its worker is started again, with a view from
//! before the machine got what it has: nothing of it is changed until the view
//! follows the cluster, and then what the cluster agreed is done.

use super::alter::{did_of, until_did};
use super::raised::{BEFORE, Host, NOW};
use super::*;

const THINGS: [&str; 3] = ["net", "disk", "memory"];

/// A host whose machine has a second disk.
async fn host(name: &str) -> Host {
    let host = Host::new(name).await;
    let volume = format!("{name}.data");
    want(
        &host.local,
        Want::Volume {
            volume: volume.as_str().into(),
            size: 64 * MIB,
            over: Vec::new(),
        },
    )
    .await;
    let working = host.work(BEFORE);
    change(&host, |machine| {
        machine.disks.push(Disk {
            name: "data".into(),
            volume: volume.as_str().into(),
        });
    });
    let plugged = Did::Plugged("data".into());
    until_did(&host.processes, name, |did| did.contains(&plugged)).await;
    working.end().await;
    host
}

fn change(host: &Host, change: impl FnOnce(&mut Machine)) {
    host.local
        .change(|state| change(state.machines.get_mut(&host.machine).unwrap()))
        .unwrap();
}

/// The view becomes one from before the machine had this `thing` as it is now.
/// Answers what the cluster agreed.
fn older(host: &Host, thing: &str) -> State {
    let agreed = (*host.local.state()).clone();
    host.local.behind(true);
    change(host, |machine| match thing {
        "net" => machine.shape.nets.clear(),
        "disk" => machine.disks.retain(|disk| disk.name != "data".into()),
        _ => machine.shape.memory /= 2,
    });
    agreed
}

/// What was plugged into the machine, taken from it or resized.
fn changes(host: &Host) -> Vec<Did> {
    let mut did = did_of(&host.processes, &host.machine.0);
    did.retain(|did| !matches!(did, Did::Began { .. }));
    did
}

#[tokio::test]
async fn an_older_view_changes_no_machine_that_runs() {
    for thing in THINGS {
        for boot in [BEFORE, NOW] {
            let host = host(&format!("older-{thing}-{}", boot == NOW)).await;
            if boot == NOW {
                host.write(&host.record());
            }
            let had = changes(&host);
            let agreed = older(&host, thing);
            let working = host.work(boot);
            working.passes(6, &host).await;
            assert_eq!(changes(&host), had, "{thing}: the view is an older one");
            host.follows(agreed);
            working.passes(6, &host).await;
            assert_eq!(changes(&host), had, "{thing}: it has it already");
            working.end().await;
            host.end();
        }
    }
}

/// The view catches up as the worker asks for the `nth` time whether it does,
/// so what was read before can be an older state.
#[tokio::test]
async fn a_state_read_before_the_view_followed_changes_no_machine() {
    for nth in 1..=6 {
        let host = host(&format!("overtaken-{nth}")).await;
        let had = changes(&host);
        let agreed = older(&host, "net");
        catches_up(&host.local, nth, agreed);
        let working = host.work(BEFORE);
        working.passes(10, &host).await;
        let machine = host.local.state().machines[&host.machine].clone();
        assert_eq!(machine.shape.nets.len(), 1, "it was asked {nth} times");
        assert_eq!(changes(&host), had, "{nth}");
        working.end().await;
        host.end();
    }
}

/// The view follows, and is `agreed`, as it is asked for the `nth` time.
pub(super) fn catches_up(local: &Local, nth: usize, agreed: State) {
    match nth {
        1 => local.catches_up_when_asked(agreed),
        _ => local.when_asked(move |local| catches_up(local, nth - 1, agreed)),
    }
}

/// What waited for the view is done once it follows, though the state is the
/// same as before.
#[tokio::test]
async fn what_an_older_view_held_up_is_done_once_it_follows() {
    let host = host("held-up").await;
    host.local.behind(true);
    change(&host, |machine| {
        machine.disks.retain(|disk| disk.name != "data".into());
    });
    let had = changes(&host);
    let working = host.work(BEFORE);
    working.passes(6, &host).await;
    assert_eq!(changes(&host), had);
    host.local.behind(false);
    let unplugged = Did::Unplugged("data".into());
    until_did(&host.processes, "held-up", |did| did.contains(&unplugged)).await;
    working.end().await;
    host.end();
}

/// A server that keeps no machine over the end of its Linux does as virtax
/// does.
#[tokio::test]
async fn a_worker_without_the_folder_asks_nothing_of_its_view() {
    let host = host("without-folder").await;
    older(&host, "disk");
    let working = host.work_with(None, &host.local);
    let unplugged = Did::Unplugged("data".into());
    until_did(&host.processes, "without-folder", |did| {
        did.contains(&unplugged)
    })
    .await;
    working.end().await;
    host.end();
}
