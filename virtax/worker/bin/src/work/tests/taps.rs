//! The taps of a machine that a worker found running, on a real network in a
//! namespace of the test's own. The worker decides here when it takes one: a
//! tap that it does not take stays without its program, and one that waits
//! behind a door lets nothing through.

use super::last::{on_a_real_network, run};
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
    host.write(&host.record());
    host.network = Some(network);
    host.local.routed();
    let name = crate::vmm::tap_name("vx", &host.machine.0, "eth0");
    let pin = pins.join("taps").join(&name);
    (host, Tap { name, pin })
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

    async fn is_left(&self, working: &Working, host: &Host, why: &str) {
        working.passes(LOOKS, host).await;
        assert!(!self.is_taken(), "{why}");
    }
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

/// The view moves on while the worker is held up, and no pass puts the new
/// routes in: what the last one put in has none to this tap.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_no_tap_is_taken_before_its_own_route_is_in() {
    let _ = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        tap.made();
        let agreed = (*host.local.state()).clone();
        host.local.behind(true);
        host.local
            .change(|state| drop(state.machines.remove(&host.machine)))
            .unwrap();
        let working = host.work(NOW);
        working.passes(LOOKS, &host).await;
        host.local.hold(Some("its rules are older"));
        host.follows(agreed);
        tap.is_left(&working, &host, "its route is not in").await;
        host.local.hold(None);
        soon("the tap is taken", || tap.is_taken()).await;
        working.end().await;
        host.end();
    });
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

/// A machine that is over has no tap to ask for, also when it never got one.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_machine_that_ended_without_its_tap_is_spoken_of_no_more() {
    let logged = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        let working = host.work(NOW);
        tap.is_left(&working, &host, "it is not there").await;
        host.wants(Phase::Stopped).await;
        soon("it is stopped", || host.processes.count() == 0).await;
        tap.made();
        tap.is_left(&working, &host, "its machine is over").await;
        working.end().await;
        host.end();
    });
    assert!(logged.contains("does not have this worker's program: "));
    assert!(!logged.contains("on another worker"), "{logged}");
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

/// A machine that is to stop gets its tap: its guest may need it until it is
/// down. What ends the machine takes all of it away again, and a device that
/// comes after that belongs to no machine.
#[test]
#[ignore = "needs root: ./check runs it with sudo"]
fn as_root_a_machine_that_is_stopped_leaves_nothing_of_its_tap() {
    let _ = on_a_real_network(async |network, pins| {
        let (host, tap) = host(network, pins).await;
        let working = host.work(NOW);
        tap.is_left(&working, &host, "it is not there").await;
        host.local.hold(Some("its rules are older"));
        host.wants(Phase::Stopped).await;
        tap.made();
        host.wake();
        soon("the tap is taken", || tap.is_taken()).await;
        assert_eq!(host.processes.count(), 1, "its machine still runs");
        host.local.hold(None);
        soon("it is stopped", || host.processes.count() == 0).await;
        soon("the tap is gone", || !tap.is_there() && !tap.is_taken()).await;
        tap.made();
        tap.is_left(&working, &host, "its machine is over").await;
        working.end().await;
        host.end();
    });
}
