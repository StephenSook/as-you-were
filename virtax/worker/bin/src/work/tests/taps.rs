//! The taps of a machine that a worker found running, on a real network in a
//! namespace of the test's own. The worker decides here when it takes one: a
//! tap that it does not take stays without its program, and one that waits
//! behind a door lets nothing through.

use super::last::{on_a_real_network, opened, run};
use super::raised::{BEFORE, Host, NOW, Working, soon};
use super::*;

/// How long a worker that takes no tap is watched, in looks at its machines.
const LOOKS: usize = 6;

/// A server after a crash of its Linux: its machine was brought back, and the
/// workers have this network. A second machine did not come back, and stands
/// still until an operator decides about it: its route leads to a tap that is
/// not there.
async fn host(network: Arc<Mutex<virtax_network::Network>>, pins: &Path) -> (Host, Tap) {
    // The address of this worker, from which its host answers the machines.
    run("ip", &["address", "add", "10.50.0.1/32", "dev", "lo"]);
    let mut host = Host::new("m").await;
    let working = host.work(BEFORE);
    host.create("lost", "10.64.0.9").await;
    working.end().await;
    host.local.label_strict(&"lost".into(), true);
    host.lose_the_vmm_of("lost");
    let tap = came_back(&mut host, network, pins);
    (host, tap)
}

/// The machine of `host` was brought back, and its workers have this network.
fn came_back(host: &mut Host, network: Arc<Mutex<virtax_network::Network>>, pins: &Path) -> Tap {
    host.write(&host.record());
    host.network = Some(network);
    host.local.routed();
    let name = crate::vmm::tap_name("vx", &host.machine.0, "eth0");
    let pin = pins.join("taps").join(&name);
    Tap { name, pin }
}

struct Tap {
    name: String,
    pin: PathBuf,
}

impl Tap {
    fn made(&self) {
        run("ip", &["tuntap", "add", &self.name, "mode", "tap"]);
    }

    fn is_there(&self) -> bool {
        Path::new("/sys/class/net").join(&self.name).exists()
    }

    /// Whether the worker's program is on it.
    fn is_taken(&self) -> bool {
        self.pin.exists()
    }

    /// It has a program before the worker starts: the one that ended put it
    /// there, or whoever brought the network back after a crash. The worker
    /// opens the network anew over it.
    fn is_run_already(&self, host: &mut Host, address: [u8; 4], pins: &Path) {
        self.made();
        let network = host.network.take().expect("a network");
        let left = crate::work::lock(&network).take_the_taps(&[virtax_network::FoundTap {
            tap: self.name.parse().expect("a name"),
            scope: virtax_network::Scope::Cluster,
            address: address.into(),
        }]);
        assert!(left.is_empty() && self.is_taken(), "{left:?}");
        // Its pins are held for as long as it is open.
        drop(network);
        host.network = Some(opened(pins));
    }

    async fn is_left(&self, working: &Working, host: &Host, why: &str) {
        working.passes(LOOKS, host).await;
        assert!(!self.is_taken(), "{why}");
    }
}

/// Whether this server's Linux knows where a machine's address is.
fn has_a_way(address: &str) -> bool {
    let ways = std::process::Command::new("ip")
        .args(["route", "show", "table", "all", address])
        .output()
        .expect("ip runs");
    assert!(ways.status.success(), "{ways:?}");
    !ways.stdout.is_empty()
}

/// The view follows, and is `agreed`, as it is asked for the `nth` time. `early`
/// is told whether the tap is taken as it is asked the next time: no pass has
/// put the routes of the view that follows in before that.
fn catches_up(local: &Local, nth: usize, agreed: State, pin: PathBuf, early: Arc<AtomicBool>) {
    local.when_asked(move |local| {
        if nth > 1 {
            return catches_up(local, nth - 1, agreed, pin, early);
        }
        local.change(|state| *state = agreed).unwrap();
        local.behind(false);
        local.when_asked(move |_| early.store(pin.exists(), Ordering::SeqCst));
    });
}

/// Another machine of the server has no tap, so not every route is in.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_tap_is_taken_while_another_machine_has_none() {
    let _ = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        tap.made();
        let working = host.work(NOW);
        soon("the tap is taken", || tap.is_taken()).await;
        working.end().await;
        host.end();
    });
}

/// What the first pass could not take is asked for at a later one.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_tap_that_could_not_be_taken_is_asked_for_again() {
    let logged = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        let working = host.work(NOW);
        tap.is_left(&working, &host, "it is not there").await;
        tap.made();
        host.wake();
        soon("the tap is taken", || tap.is_taken()).await;
        working.end().await;
        host.end();
    });
    let said = logged
        .matches("does not have this worker's program")
        .count();
    assert_eq!(said, 1, "the reason is said once: {logged}");
}

/// The machine was moved away while its server was down, and the worker there
/// still has the state from before: it says that the machine is here, and its
/// routes lead to the tap. With it, two machines would have one address. A
/// server that comes back cut off from the others has that state for as long
/// as it is cut off.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_view_that_does_not_follow_opens_no_tap() {
    let logged = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        tap.made();
        let mut agreed = (*host.local.state()).clone();
        let machine = agreed.machines.get_mut(&host.machine).unwrap();
        machine.on = Some("worker-1".into());
        host.local.behind(true);
        let working = host.work(NOW);
        tap.is_left(&working, &host, "an older view has it here")
            .await;
        assert_eq!(host.processes.count(), 1, "it runs, without a network");
        host.follows(agreed);
        soon("it is ended here", || host.processes.count() == 0).await;
        soon("the tap is gone", || !tap.is_there() && !tap.is_taken()).await;
        working.end().await;
        host.end();
    });
    let tap = crate::vmm::tap_name("vx", "m", "eth0");
    assert!(!logged.contains(&format!("the tap carries its net tap={tap} ")));
    assert!(logged.contains("it is ended here"), "{logged}");
    let waits = format!(
        "this worker's program yet: {}",
        crate::work::raised::WAITS_FOR_VIEW
    );
    assert_eq!(logged.matches(&waits).count(), 1, "said once: {logged}");
}

/// The view catches up at one or another place in a pass, with the same as
/// before or with the machine that it lacked. No tap goes by the routes of the
/// older view: they lead to every other machine where it was then. The network
/// has each pass put the routes in until it has swept, and it sweeps once the
/// view follows. When that is between the two questions of `route`, the routes
/// are in, no tap may go by them yet, and the same ones are not put in again
/// before a look at the host. The machine gets its tap without one: the host
/// was looked at just now here. It is alone, because what is done for another
/// one once the view follows would change the routes.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_tap_is_taken_wherever_in_a_pass_the_view_catches_up() {
    for (lacks, nth) in [false, true]
        .into_iter()
        .flat_map(|lacks| (1..=7).map(move |nth| (lacks, nth)))
    {
        let _ = on_a_real_network(async |network, pins| {
            run("ip", &["address", "add", "10.50.0.1/32", "dev", "lo"]);
            let mut host = Host::new("m").await;
            let tap = came_back(&mut host, network, pins);
            tap.made();
            let agreed = (*host.local.state()).clone();
            host.local.behind(true);
            if lacks {
                host.local
                    .change(|state| drop(state.machines.remove(&host.machine)))
                    .unwrap();
            }
            let working = host.work(NOW);
            tap.is_left(&working, &host, "the view does not follow")
                .await;
            *crate::work::lock(&working.shared.outside_looked) = Some(std::time::Instant::now());
            let early = Arc::new(AtomicBool::new(true));
            catches_up(&host.local, nth, agreed, tap.pin.clone(), early.clone());
            host.wake();
            let what = format!("the tap is taken, and the view was asked {nth} times ({lacks})");
            soon(&what, || tap.is_taken()).await;
            assert!(
                !early.load(Ordering::SeqCst),
                "by the routes of the older view, asked {nth} times ({lacks})"
            );
            working.end().await;
            host.end();
        });
    }
}

/// The view followed, and then the worker was held up: from then on its view
/// stands still. A tap that comes later is not opened by it, since the machine
/// can be another server's by now.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_worker_that_is_held_up_later_opens_no_tap() {
    for is_here_still in [true, false] {
        let logged = on_a_real_network(async |network, pins| {
            let (host, tap) = host(network, pins).await;
            let working = host.work(NOW);
            tap.is_left(&working, &host, "it is not there").await;
            host.local.hold(Some("its rules are older"));
            // A pass that began before that may still take what comes.
            tap.is_left(&working, &host, "it is not there").await;
            tap.made();
            tap.is_left(&working, &host, "the worker is held up").await;
            assert_eq!(host.processes.count(), 1, "it runs, without a network");
            if !is_here_still {
                host.local
                    .change(|state| {
                        let machine = state.machines.get_mut(&host.machine).unwrap();
                        machine.on = Some("worker-1".into());
                    })
                    .unwrap();
            }
            host.local.hold(None);
            host.wake();
            // Virtax lets a machine run on that nothing moved away from here.
            match is_here_still {
                true => soon("the tap is taken", || tap.is_taken()).await,
                false => tap.is_left(&working, &host, "it is another's").await,
            }
            working.end().await;
            host.end();
        });
        let tap = crate::vmm::tap_name("vx", "m", "eth0");
        let taken = logged.contains(&format!("the tap carries its net tap={tap} "));
        assert_eq!(taken, is_here_still, "{logged}");
    }
}

/// Without the folder of what came back there is no crash behind it, and the
/// worker does as virtax does.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_worker_that_takes_no_machine_back_takes_the_tap_also_when_held_up() {
    let _ = on_a_real_network(async |network, pins| {
        run("ip", &["address", "add", "10.50.0.1/32", "dev", "lo"]);
        let mut host = Host::new("m").await;
        let tap = came_back(&mut host, network, pins);
        let working = host.work_with(None, &host.local);
        tap.is_left(&working, &host, "it is not there").await;
        host.local.hold(Some("its rules are older"));
        // Else a pass that began before that could take it.
        tap.is_left(&working, &host, "it is not there").await;
        tap.made();
        host.wake();
        soon("the tap is taken", || tap.is_taken()).await;
        working.end().await;
        host.end();
    });
}

/// What the test does stands in the log of the worker, to tell before from
/// after.
const FOLLOWS: &str = "the test lets the view follow";
const STRANGE: &str = "no machine found running has this tap";

/// A comeback with its network: the machine is reached at its tap from before
/// the worker starts, and that stays so for as long as the view does not
/// follow. The worker puts its own program there afterwards.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_tap_that_has_a_program_keeps_it_until_the_view_follows() {
    let logged = on_a_real_network(async |network, pins| {
        let (mut host, tap) = host(network, pins).await;
        tap.is_run_already(&mut host, [10, 64, 0, 3], pins);
        host.local.behind(true);
        let working = host.work(NOW);
        working.passes(LOOKS, &host).await;
        assert!(tap.is_taken(), "it has its program still");
        tracing::info!("{FOLLOWS}");
        host.local.behind(false);
        working.passes(LOOKS, &host).await;
        assert!(tap.is_taken(), "it has the worker's program");
        working.end().await;
        host.end();
    });
    let (before, after) = logged.split_once(FOLLOWS).expect("the test said so");
    let own = "the tap of a machine that ran on runs this worker's program";
    let count = |of: &str| (of.matches(own).count(), of.matches(STRANGE).count());
    assert_eq!((count(before), count(after)), ((0, 0), (1, 0)), "{logged}");
}

/// A tap whose machine is over is said to be there, once this can be known.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_tap_of_no_machine_is_said_once_the_view_follows() {
    let logged = on_a_real_network(async |network, pins| {
        let (mut host, tap) = host(network, pins).await;
        host.lose_the_vmms();
        tap.is_run_already(&mut host, [10, 64, 0, 3], pins);
        host.local.behind(true);
        let working = host.work(NOW);
        working.passes(LOOKS, &host).await;
        tracing::info!("{FOLLOWS}");
        host.local.behind(false);
        working.passes(LOOKS, &host).await;
        working.end().await;
        host.end();
    });
    let (before, after) = logged.split_once(FOLLOWS).expect("the test said so");
    let count = |of: &str| of.matches(STRANGE).count();
    assert_eq!((count(before), count(after)), (0, 1), "{logged}");
}

/// The view of a worker that was started again is from before the machine got
/// its net. Its monitor has it, and nothing would bring it to the worker's
/// mind later.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_net_that_an_older_view_lacks_is_not_given_up() {
    let logged = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        tap.made();
        let agreed = (*host.local.state()).clone();
        host.local.behind(true);
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                machine.shape.nets.clear();
            })
            .unwrap();
        let working = host.work(NOW);
        tap.is_left(&working, &host, "nothing says its net").await;
        host.follows(agreed);
        soon("the tap is taken", || tap.is_taken()).await;
        working.end().await;
        host.end();
    });
    assert!(!logged.contains("the net leaves the machine"), "{logged}");
}

/// The machine came to this server shortly before the crash, and the network
/// was brought back with the way to it. The worker's view is from before that:
/// it lacks the machine, or has it where it was.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_way_that_an_older_view_lacks_stays() {
    for lacks in [true, false] {
        let _ = on_a_real_network(async |network, pins| {
            run("ip", &["address", "add", "10.50.0.1/32", "dev", "lo"]);
            let mut host = Host::new("m").await;
            let tap = came_back(&mut host, network, pins);
            tap.made();
            let working = host.work(NOW);
            soon("the tap is taken", || tap.is_taken()).await;
            assert!(has_a_way("10.64.0.3") && !has_a_way("10.64.0.4"));
            working.end().await;
            // Its pins are held for as long as it is open.
            drop(host.network.take());
            host.network = Some(opened(pins));
            let agreed = (*host.local.state()).clone();
            host.local.behind(true);
            host.local
                .change(|state| match lacks {
                    true => drop(state.machines.remove(&host.machine)),
                    false => {
                        let machine = state.machines.get_mut(&host.machine).unwrap();
                        machine.on = Some("worker-1".into());
                    }
                })
                .unwrap();
            let working = host.work(NOW);
            working.passes(LOOKS, &host).await;
            let put_in = || crate::work::lock(&working.shared.routed).is_some();
            assert!(has_a_way("10.64.0.3"), "it stands as it was ({lacks})");
            assert!(tap.is_taken(), "it has its program still");
            assert!(!put_in(), "the ways of the older view ({lacks})");
            host.follows(agreed);
            soon("the ways are put in", put_in).await;
            assert!(has_a_way("10.64.0.3") && tap.is_taken());
            working.end().await;
            host.end();
        });
    }
}

/// The worker alone was started again, so nothing was brought back. The state
/// has the machine on another server, and it runs here: with its tap it would
/// have the address of a machine there.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_the_tap_of_a_machine_that_belongs_elsewhere_is_left() {
    let _ = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        tap.made();
        std::fs::remove_file(host.file()).unwrap();
        let on = |node: &str| {
            host.local
                .change(|state| {
                    let machine = state.machines.get_mut(&host.machine).unwrap();
                    machine.on = Some(node.into());
                })
                .unwrap();
        };
        on("worker-1");
        let working = host.work(BEFORE);
        tap.is_left(&working, &host, "it belongs elsewhere").await;
        // This Linux did not end, so the other machine was started again.
        soon("both machines run", || host.processes.count() == 2).await;
        on("worker-0");
        soon("the tap is taken", || tap.is_taken()).await;
        working.end().await;
        host.end();
    });
}

/// The machine was moved away while its server was down, and came back here
/// all the same: it is ended, and it never gets its network in between.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_machine_that_was_moved_away_gets_no_tap_before_it_is_ended() {
    let logged = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        tap.made();
        host.local
            .change(|state| {
                let machine = state.machines.get_mut(&host.machine).unwrap();
                machine.on = Some("worker-1".into());
            })
            .unwrap();
        let working = host.work(NOW);
        soon("it is ended here", || host.processes.count() == 0).await;
        soon("the tap is gone", || !tap.is_there() && !tap.is_taken()).await;
        working.end().await;
        host.end();
    });
    let tap = crate::vmm::tap_name("vx", "m", "eth0");
    assert!(!logged.contains(&format!("the tap carries its net tap={tap} ")));
    assert!(logged.contains("it is ended here"), "{logged}");
}

/// The view catches up as the worker asks whether it follows. What the maps
/// keep of connections is swept once, of every machine that the routes do not
/// name, so they have to be made of a view that followed before.
#[tokio::test]
async fn routes_that_may_sweep_name_every_machine_that_ran_here() {
    let host = Host::new("m").await;
    let working = host.work(BEFORE);
    working.passes(1, &host).await;
    let shared = working.shared.clone();
    working.end().await;
    host.local.routed();
    let agreed = (*host.local.state()).clone();
    host.local.behind(true);
    host.local
        .change(|state| drop(state.machines.remove(&host.machine)))
        .unwrap();
    host.local.catches_up_when_asked(agreed);
    let (routes, follows) = shared.routes_and_follows().expect("routes");
    assert_eq!((follows, routes.nets.len()), (true, 1));
    host.end();
}

/// What ends a machine takes all of its tap away again, and a device that comes
/// after that belongs to no machine.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_machine_that_is_stopped_leaves_nothing_of_its_tap() {
    let _ = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        let working = host.work(NOW);
        tap.is_left(&working, &host, "it is not there").await;
        tap.made();
        host.wake();
        soon("the tap is taken", || tap.is_taken()).await;
        host.wants(Phase::Stopped).await;
        soon("it is stopped", || host.processes.count() == 0).await;
        soon("the tap is gone", || !tap.is_there() && !tap.is_taken()).await;
        tap.made();
        tap.is_left(&working, &host, "its machine is over").await;
        working.end().await;
        host.end();
    });
}
