//! A strict machine has no way out beside its gate: its console, the calls
//! into it but the two that start and end it, and a file shared with it later
//! are refused by name. A machine that is not strict is refused none of this.

use tonic::Code;
use virtax_machine::proto as machine;
use virtax_program::testing::{Running, unix};
use virtax_vmm::proto::gate::gate_client::GateClient;
use virtax_vmm::proto::gate::{
    CloseRequest, GoOnRequest, LookRequest, OpenRequest, RefuseRequest, StillRequest, WaitRequest,
};
use virtax_vmm::vmm_client::VmmClient;
use virtax_vmm::*;

const STRICT: &str = "the machine is strict";

/// The id of the machine that these tests give a vmm: each word to its gate names it.
const MACHINE: &str = "one";

fn a_machine() -> machine::Machine {
    machine::Machine {
        id: MACHINE.into(),
        cpus: 1,
        memory: 256 << 20,
        most: Some(machine::Most {
            cpus: 1,
            memory: 256 << 20,
        }),
        blocks: vec![machine::Block {
            name: "root".into(),
            volume: "root".into(),
        }],
        boot: Some(machine::Boot {
            by: machine::boot::By::Kernel.into(),
            block: "root".into(),
        }),
        nets: vec![machine::Net {
            name: "eth0".into(),
            address: "10.0.0.2".into(),
        }],
    }
}

fn its_fittings() -> Fittings {
    Fittings {
        interrupt_controller: virtax_vmm::proto::saved::InterruptController::GicV3.into(),
        seen: None,
        boot: Some(fittings::Boot::Kernel(KernelBoot {
            kernel: "/nowhere/kernel".into(),
            command_line: "console=ttyS0".into(),
            initramfs: None,
        })),
        taps: vec![Tap {
            net: "eth0".into(),
            tap: "virtax-tap0".into(),
            largest: None,
        }],
        memory: None,
        assets: None,
        // No block is a file of the server: a strict machine takes none (see the test for it below).
        files: Vec::new(),
        state: None,
    }
}

type Channel = tonic::transport::Channel;

/// A monitor that has taken a machine, strict when `owner` is given, and the
/// folder its sockets lie in.
async fn with_a_machine(
    owner: Option<&str>,
) -> (
    tempfile::TempDir,
    Running,
    VmmClient<Channel>,
    GateClient<Channel>,
) {
    match owner {
        Some(owner) => with_a_machine_in(owner, None).await,
        None => with_a_machine_in("", None).await,
    }
}

/// The same, with the folder in which the owner numbers given out are
/// written down. No owner is "".
async fn with_a_machine_in(
    owner: &str,
    owners: Option<&str>,
) -> (
    tempfile::TempDir,
    Running,
    VmmClient<Channel>,
    GateClient<Channel>,
) {
    let owner = Some(owner).filter(|owner| !owner.is_empty());
    let directory = tempfile::tempdir().expect("a folder");
    let orders = directory.path().join("vmm.sock");
    let blocks = directory.path().join("blocks.sock");
    let cache = directory.path().join("cache");
    let arguments = [
        "--orders",
        orders.to_str().expect("a path in words"),
        "--storage",
        blocks.to_str().expect("a path in words"),
        "--assets",
        cache.to_str().expect("a path in words"),
    ];
    let environment: Vec<(&str, &str)> = owner
        .iter()
        .map(|owner| (virtax_vmm::hold::STRICT_OWNER, *owner))
        .chain(
            owners
                .iter()
                .map(|owners| (virtax_vmm::hold::given::OWNERS, *owners)),
        )
        .collect();
    let mut running =
        Running::start_with(env!("CARGO_BIN_EXE_virtax-vmm"), &arguments, &environment);
    let channel = unix(&mut running, &orders).await;
    let mut vmm = VmmClient::new(channel.clone());
    vmm.take(TakeRequest {
        machine: Some(a_machine()),
        fittings: Some(its_fittings()),
    })
    .await
    .expect("the machine is taken");
    (directory, running, vmm, GateClient::new(channel))
}

fn said(method: &str) -> tokio_stream::Iter<std::vec::IntoIter<CallRequest>> {
    tokio_stream::iter(vec![CallRequest {
        method: method.into(),
        said: None,
    }])
}

fn refusal<T>(answer: Result<T, tonic::Status>) -> tonic::Status {
    match answer {
        Err(status) => status,
        Ok(_) => panic!("it was not refused"),
    }
}

#[tokio::test]
async fn a_strict_machine_refuses_its_console_calls_into_it_and_shared_files_by_name() {
    let (directory, _running, mut vmm, mut gate) = with_a_machine(Some("1")).await;

    let standing = gate.look(LookRequest {}).await.unwrap().into_inner();
    assert_eq!(
        standing.owner, 1,
        "its gate is closed under the owner of the setting"
    );

    let console = refusal(
        vmm.console(tokio_stream::iter(vec![ConsoleRequest::default()]))
            .await,
    );
    assert_eq!(console.code(), Code::FailedPrecondition);
    assert!(
        console.message().contains(STRICT) && console.message().contains("its console"),
        "{console:?}"
    );

    for method in [
        "/virtax.init.Init/Call",
        "/virtax.init.Root/Replace",
        "/anything/Else",
    ] {
        let call = refusal(vmm.call(said(method)).await);
        assert_eq!(call.code(), Code::FailedPrecondition);
        assert!(
            call.message().contains(STRICT) && call.message().contains(method),
            "{method}: {call:?}"
        );
    }
    for method in ["/virtax.init.Init/Begin", "/virtax.init.Init/Stop"] {
        // These two pass the gate's filter: what refuses them here is only that the machine does not run yet.
        let call = refusal(vmm.call(said(method)).await);
        assert!(!call.message().contains(STRICT), "{method}: {call:?}");
    }

    let library = directory.path().join("library");
    std::fs::write(&library, b"a library").unwrap();
    let gain = refusal(
        vmm.gain(GainRequest {
            file: library.to_str().unwrap().into(),
            at: "init/library".into(),
        })
        .await,
    );
    assert_eq!(gain.code(), Code::FailedPrecondition);
    assert!(
        gain.message().contains(STRICT) && gain.message().contains("a file shared with it"),
        "{gain:?}"
    );

    let late = refusal(
        gate.close(CloseRequest {
            owner: 2,
            owner_is_new: false,
        })
        .await,
    );
    assert!(
        late.message().contains("has a machine already"),
        "a gate is not closed behind a machine that is there: {late:?}"
    );
}

#[tokio::test]
async fn a_machine_that_is_not_strict_is_refused_none_of_this() {
    let (_directory, _running, mut vmm, mut gate) = with_a_machine(None).await;

    let no_gate = refusal(gate.look(LookRequest {}).await);
    assert!(no_gate.message().contains("not strict"), "{no_gate:?}");

    match vmm
        .console(tokio_stream::iter(vec![ConsoleRequest::default()]))
        .await
    {
        Ok(_) => {}
        Err(status) => assert!(!status.message().contains(STRICT), "{status:?}"),
    }
    // Refused, but for the old reason: the machine does not run yet.
    let call = refusal(vmm.call(said("/virtax.init.Init/Call")).await);
    assert!(!call.message().contains(STRICT), "{call:?}");
}

#[tokio::test]
async fn only_the_owner_makes_a_strict_machine_stand_still_and_a_newer_owners_word_refuses_the_gate()
 {
    let (_directory, _running, _vmm, mut gate) = with_a_machine(Some("3")).await;

    // The owner's own word is taken, and then only the machine's phase speaks: it does not run yet.
    let early = refusal(
        gate.still(StillRequest {
            owner: 3,
            machine: MACHINE.into(),
        })
        .await,
    );
    assert!(early.message().contains("phase"), "{early:?}");
    let not_still = refusal(
        gate.go_on(GoOnRequest {
            owner: 3,
            instant: 1,
            machine: MACHINE.into(),
        })
        .await,
    );
    assert!(
        not_still
            .message()
            .contains("does not stand still for a save"),
        "{not_still:?}"
    );

    // A word for another machine, or for none, changes nothing here: it is no word of this machine's
    // owner and none of a newer one, whatever number it carries, and the gate is not refused by it.
    for (machine, owner) in [("another", 3), ("", 3), ("another", 9)] {
        let still = StillRequest {
            owner,
            machine: machine.into(),
        };
        let go_on = GoOnRequest {
            owner,
            instant: 1,
            machine: machine.into(),
        };
        let open = OpenRequest {
            owner,
            instant: 1,
            machine: machine.into(),
        };
        for other in [
            refusal(gate.still(still).await),
            refusal(gate.go_on(go_on).await),
            refusal(gate.open(open).await),
        ] {
            assert!(
                other.message().contains("changes nothing here"),
                "{machine:?} under {owner}: {other:?}"
            );
        }
    }
    let standing = gate.look(LookRequest {}).await.expect("a look");
    let standing = standing.into_inner();
    assert_eq!(
        (standing.machine.as_str(), standing.is_refused),
        (MACHINE, false),
        "{standing:?}"
    );

    // An old owner's word that arrives late changes nothing.
    for old in [
        refusal(
            gate.still(StillRequest {
                owner: 2,
                machine: MACHINE.into(),
            })
            .await,
        ),
        refusal(
            gate.go_on(GoOnRequest {
                owner: 2,
                instant: 1,
                machine: MACHINE.into(),
            })
            .await,
        ),
    ] {
        assert!(old.message().contains("belongs to owner 3"), "{old:?}");
    }
    let standing = gate.look(LookRequest {}).await.unwrap().into_inner();
    assert_eq!(standing.refused, "", "an old word does not refuse the gate");

    // A newer owner's word says that this monitor is not the owner any more: the gate is refused for good.
    let newer = refusal(
        gate.still(StillRequest {
            owner: 4,
            machine: MACHINE.into(),
        })
        .await,
    );
    assert!(newer.message().contains("owner 4 was seen"), "{newer:?}");
    let standing = gate.look(LookRequest {}).await.unwrap().into_inner();
    assert!(standing.refused.contains("owner 4"), "{standing:?}");
    for after in [
        refusal(
            gate.still(StillRequest {
                owner: 3,
                machine: MACHINE.into(),
            })
            .await,
        ),
        refusal(
            gate.go_on(GoOnRequest {
                owner: 3,
                instant: 1,
                machine: MACHINE.into(),
            })
            .await,
        ),
    ] {
        assert!(
            after.message().contains("refused and stays so"),
            "{after:?}"
        );
    }
}

#[tokio::test]
async fn a_machine_whose_gate_is_refused_is_not_set_going_by_any_order() {
    let (_directory, _running, mut vmm, mut gate) = with_a_machine(Some("3")).await;
    // A word under a higher owner number: a newer owner has the machine.
    refusal(
        gate.still(StillRequest {
            owner: 4,
            machine: MACHINE.into(),
        })
        .await,
    );

    // The machine was never started here. Its start would set it going.
    let start = refusal(vmm.start(StartRequest::default()).await);
    assert_eq!(start.code(), Code::FailedPrecondition, "{start:?}");
    assert!(
        start.message().contains("gate is refused"),
        "the start is refused for the gate, before anything of the machine is made: {start:?}"
    );
    let paused = refusal(vmm.start(StartRequest { paused: Some(true) }).await);
    assert!(paused.message().contains("gate is refused"), "{paused:?}");
}

#[tokio::test]
async fn a_machine_that_is_not_strict_starts_as_before() {
    let (_directory, _running, mut vmm, _gate) = with_a_machine(None).await;
    // The control: without a gate the start goes as far as the kernel that is not there.
    let start = refusal(vmm.start(StartRequest::default()).await);
    assert!(!start.message().contains("gate"), "{start:?}");
}

#[tokio::test]
async fn a_strict_machine_takes_no_block_that_is_a_file_of_the_server() {
    let directory = tempfile::tempdir().expect("a folder");
    let orders = directory.path().join("vmm.sock");
    let blocks = directory.path().join("blocks.sock");
    let arguments = [
        "--orders",
        orders.to_str().expect("a path in words"),
        "--storage",
        blocks.to_str().expect("a path in words"),
    ];
    let with_a_file = || Fittings {
        files: vec![File {
            block: "root".into(),
            file: "/nowhere/root".into(),
        }],
        ..its_fittings()
    };
    let take = |fittings| TakeRequest {
        machine: Some(a_machine()),
        fittings: Some(fittings),
    };
    let a_file = "a block that is a file of the server";

    // At admission.
    let mut running = Running::start_with(
        env!("CARGO_BIN_EXE_virtax-vmm"),
        &arguments,
        &[(virtax_vmm::hold::STRICT_OWNER, "1")],
    );
    let mut vmm = VmmClient::new(unix(&mut running, &orders).await);
    let refused = refusal(vmm.take(take(with_a_file())).await);
    assert!(
        refused.message().contains(STRICT) && refused.message().contains(a_file),
        "{refused:?}"
    );
    // And when it is plugged later into a machine that was taken without one.
    vmm.take(take(its_fittings()))
        .await
        .expect("taken without a file");
    let plug = PlugRequest {
        plug: Some(plug_request::Plug::Block(PlugBlock {
            block: Some(machine::Block {
                name: "more".into(),
                volume: "more".into(),
            }),
            file: Some("/nowhere/more".into()),
        })),
    };
    let plugged = refusal(vmm.plug(plug.clone()).await);
    assert!(
        plugged.message().contains(STRICT) && plugged.message().contains(a_file),
        "{plugged:?}"
    );
    drop(running);

    // The control: a machine that is not strict takes both.
    let directory = tempfile::tempdir().expect("a folder");
    let orders = directory.path().join("vmm.sock");
    let blocks = directory.path().join("blocks.sock");
    let arguments = [
        "--orders",
        orders.to_str().expect("a path in words"),
        "--storage",
        blocks.to_str().expect("a path in words"),
    ];
    let mut running = Running::start(env!("CARGO_BIN_EXE_virtax-vmm"), &arguments);
    let mut vmm = VmmClient::new(unix(&mut running, &orders).await);
    vmm.take(take(with_a_file()))
        .await
        .expect("taken with a file");
    vmm.plug(plug).await.expect("plugged with a file");
}

#[tokio::test]
async fn a_closed_gate_is_not_given_to_a_lower_owner_and_every_order_asks_whose_word_it_is() {
    let directory = tempfile::tempdir().expect("a folder");
    let orders = directory.path().join("vmm.sock");
    let blocks = directory.path().join("blocks.sock");
    let arguments = [
        "--orders",
        orders.to_str().expect("a path in words"),
        "--storage",
        blocks.to_str().expect("a path in words"),
    ];
    let mut running = Running::start(env!("CARGO_BIN_EXE_virtax-vmm"), &arguments);
    let mut gate = GateClient::new(unix(&mut running, &orders).await);

    let none = refusal(
        gate.close(CloseRequest {
            owner: 0,
            owner_is_new: false,
        })
        .await,
    );
    assert!(none.message().contains("above 0"), "{none:?}");
    let first = gate
        .close(CloseRequest {
            owner: 5,
            owner_is_new: false,
        })
        .await
        .expect("closed");
    let first = first.into_inner();
    assert_eq!((first.owner, first.is_refused), (5, false));
    // The order comes twice: the gate stays the one it is.
    let again = gate
        .close(CloseRequest {
            owner: 5,
            owner_is_new: false,
        })
        .await
        .expect("the same");
    assert_eq!(again.into_inner().instant, first.instant);
    // A lower number does not take a gate that a higher one closed.
    let lower = refusal(
        gate.close(CloseRequest {
            owner: 4,
            owner_is_new: false,
        })
        .await,
    );
    assert!(lower.message().contains("under owner 5"), "{lower:?}");
    let standing = gate
        .look(LookRequest {})
        .await
        .expect("a look")
        .into_inner();
    assert_eq!(standing.owner, 5);
    // No machine was given yet, so nothing is written down from which the gate's instants could begin:
    // it has no life, says so, and opens for no word of its own owner either.
    assert_eq!(standing.instant, 0, "0 is no instant");
    assert!(
        standing.no_life.contains("nothing is written down"),
        "{standing:?}"
    );
    for instant in [0, 1, u64::MAX] {
        let open = OpenRequest {
            owner: 5,
            instant,
            machine: String::new(),
        };
        let lifeless = refusal(gate.open(open).await);
        assert!(
            lifeless.message().contains("changes nothing here"),
            "a word that names no machine: {lifeless:?}"
        );
    }

    // A word that names a machine is for that machine. This vmm has none yet: such a word changes nothing
    // here, also under a higher owner number, and the gate is not refused by it.
    let other = refusal(
        gate.open(OpenRequest {
            owner: 6,
            instant: 0,
            machine: MACHINE.into(),
        })
        .await,
    );
    assert!(
        other.message().contains("changes nothing here"),
        "{other:?}"
    );
    let standing = gate
        .look(LookRequest {})
        .await
        .expect("a look")
        .into_inner();
    assert!(!standing.is_refused, "{standing:?}");
    // A word about the owner number alone is somebody's word whatever it reaches: an old owner's changes
    // nothing,
    let old = refusal(
        gate.wait(WaitRequest {
            owner: 4,
            why: "an old word".into(),
        })
        .await,
    );
    assert!(old.message().contains("belongs to owner 5"), "{old:?}");
    // and a newer owner's refuses the gate.
    let newer = refusal(
        gate.wait(WaitRequest {
            owner: 6,
            why: "a newer owner".into(),
        })
        .await,
    );
    assert!(newer.message().contains("owner 6 was seen"), "{newer:?}");
    let standing = gate
        .look(LookRequest {})
        .await
        .expect("a look")
        .into_inner();
    assert!(
        standing.is_refused && !standing.refused.is_empty(),
        "{standing:?}"
    );
    // A refused gate is not said to wait.
    let waits = refusal(
        gate.wait(WaitRequest {
            owner: 5,
            why: "it only waits".into(),
        })
        .await,
    );
    assert!(
        waits.message().contains("refused and stays so"),
        "{waits:?}"
    );
}

#[tokio::test]
async fn a_refused_gate_is_followed_only_by_an_owner_above_every_number_seen_at_it() {
    let directory = tempfile::tempdir().expect("a folder");
    let orders = directory.path().join("vmm.sock");
    let blocks = directory.path().join("blocks.sock");
    let arguments = [
        "--orders",
        orders.to_str().expect("a path in words"),
        "--storage",
        blocks.to_str().expect("a path in words"),
    ];
    let mut running = Running::start(env!("CARGO_BIN_EXE_virtax-vmm"), &arguments);
    let mut gate = GateClient::new(unix(&mut running, &orders).await);

    gate.close(CloseRequest {
        owner: 5,
        owner_is_new: false,
    })
    .await
    .expect("closed");
    let refused = gate
        .refuse(RefuseRequest {
            seen: 9,
            why: "owner 9 has the machine".into(),
        })
        .await
        .expect("refused")
        .into_inner();
    assert!(refused.is_refused);

    // Owner 6 is older than what was seen: the gate is refused and stays so.
    let six = refusal(
        gate.close(CloseRequest {
            owner: 6,
            owner_is_new: false,
        })
        .await,
    );
    assert!(six.message().contains("owner 9 was seen"), "{six:?}");
    // Owner 9 is the one that the refusal was about: it has the machine elsewhere, not here.
    let nine = refusal(
        gate.close(CloseRequest {
            owner: 9,
            owner_is_new: false,
        })
        .await,
    );
    assert!(nine.message().contains("owner 9 was seen"), "{nine:?}");
    let still = gate
        .look(LookRequest {})
        .await
        .expect("a look")
        .into_inner();
    assert!(still.is_refused && still.owner == 5, "{still:?}");
    // An owner above every number seen may take this monitor for its machine.
    let ten = gate
        .close(CloseRequest {
            owner: 10,
            owner_is_new: false,
        })
        .await
        .expect("taken");
    let ten = ten.into_inner();
    assert!(ten.owner == 10 && !ten.is_refused, "{ten:?}");
}

#[tokio::test]
async fn a_console_opened_before_the_gate_is_closed_ends_when_it_is() {
    let directory = tempfile::tempdir().expect("a folder");
    let orders = directory.path().join("vmm.sock");
    let blocks = directory.path().join("blocks.sock");
    let arguments = [
        "--orders",
        orders.to_str().expect("a path in words"),
        "--storage",
        blocks.to_str().expect("a path in words"),
    ];
    let mut running = Running::start(env!("CARGO_BIN_EXE_virtax-vmm"), &arguments);
    let channel = unix(&mut running, &orders).await;
    let (mut vmm, mut gate) = (VmmClient::new(channel.clone()), GateClient::new(channel));

    // The vmm has no machine and no gate: a console may be opened, and waits for what a machine writes.
    let mut console = vmm
        .console(tokio_stream::pending())
        .await
        .expect("a console while nothing is strict")
        .into_inner();
    let waits = tokio::time::timeout(std::time::Duration::from_millis(300), console.message());
    assert!(waits.await.is_err(), "it is open and nothing is written");

    gate.close(CloseRequest {
        owner: 1,
        owner_is_new: false,
    })
    .await
    .expect("closed");

    // The machine that comes is strict: what it writes to its console must not reach this one.
    let ended = tokio::time::timeout(std::time::Duration::from_secs(5), console.message())
        .await
        .expect("the console ends when the gate is closed");
    assert!(matches!(ended, Ok(None)), "{ended:?}");
}

/// `Vmm.Save` answers a state for a move that is planned. A strict machine's
/// monitor holds frames that the machine was told are sent, and they would
/// not leave before the machine is given away: the order is refused by name.
/// For a machine that is not strict the same order gets as far as it always
/// did, which here is that the machine does not run.
#[tokio::test]
async fn a_strict_machine_s_state_is_not_given_out_for_a_move() {
    let (_directory, _running, mut vmm, _gate) = with_a_machine(Some("1")).await;
    let strict = refusal(vmm.save(SaveRequest {}).await);
    assert_eq!(strict.code(), Code::FailedPrecondition);
    assert!(
        strict
            .message()
            .contains("a move that is planned would lose them"),
        "{strict:?}"
    );

    let (_directory, _running, mut vmm, _gate) = with_a_machine(None).await;
    let plain = refusal(vmm.save(SaveRequest {}).await);
    assert!(!plain.message().contains("strict"), "{plain:?}");
}

#[tokio::test]
async fn a_machine_that_is_not_strict_stands_still_for_no_save() {
    let (_directory, _running, _vmm, mut gate) = with_a_machine(None).await;
    for answer in [
        refusal(
            gate.still(StillRequest {
                owner: 1,
                machine: MACHINE.into(),
            })
            .await,
        ),
        refusal(
            gate.go_on(GoOnRequest {
                owner: 1,
                instant: 1,
                machine: MACHINE.into(),
            })
            .await,
        ),
    ] {
        assert!(answer.message().contains("not strict"), "{answer:?}");
    }
}

/// A setting in a unit file says "new" at every start of the monitor. The
/// word is taken once for a machine: the number is written down first, and a
/// monitor that comes with the same setting later, for the same machine,
/// is told by name that the number is not new. Its gate has no life then
/// unless something is kept of the machine.
#[tokio::test]
async fn a_setting_that_says_new_at_every_start_is_believed_once_for_a_machine() {
    let owners = tempfile::tempdir().expect("a folder");
    let folder = owners.path().join("owners");
    let folder = folder.to_str().expect("a path in words");
    let said = |standing: virtax_vmm::proto::gate::Standing| standing.no_life;

    let (_directory, running, _vmm, mut gate) = with_a_machine_in("1:new", Some(folder)).await;
    let first = said(
        gate.look(LookRequest {})
            .await
            .expect("a look")
            .into_inner(),
    );
    assert!(first.contains("its life begins when one is"), "{first}");
    let open = OpenRequest {
        owner: 1,
        instant: 1,
        machine: MACHINE.into(),
    };
    let lifeless = refusal(gate.open(open).await);
    assert!(lifeless.message().contains("has no life"), "{lifeless:?}");
    let written: Vec<_> = std::fs::read_dir(folder)
        .expect("the folder is made")
        .map(|entry| entry.expect("an entry").path())
        .filter(|path| path.extension().is_some_and(|kind| kind == "owner"))
        .map(|path| std::fs::read_to_string(path).expect("a number"))
        .collect();
    assert_eq!(
        written,
        ["1\n"],
        "the number is written down when it is taken as new"
    );
    drop(running);

    // The server was started again: the same setting, the same machine.
    let (_directory, _running, _vmm, mut gate) = with_a_machine_in("1:new", Some(folder)).await;
    let again = said(
        gate.look(LookRequest {})
            .await
            .expect("a look")
            .into_inner(),
    );
    assert!(
        again.contains("is never new") && again.contains("1 is written down"),
        "{again}"
    );
    // A number above the last one is new.
    let (_directory, _running, _vmm, mut gate) = with_a_machine_in("2:new", Some(folder)).await;
    let higher = said(
        gate.look(LookRequest {})
            .await
            .expect("a look")
            .into_inner(),
    );
    assert!(higher.contains("its life begins when one is"), "{higher}");
}

/// Another process has the record of a machine at the moment at which a
/// monitor with the setting "1:new" is given that machine: it holds the lock
/// of the machine's record, as a second monitor does that came first. The
/// monitor waits for it and takes no number meanwhile. The other one writes
/// 1 down and lets go; the monitor then finds 1 given out, and is told by
/// name that its 1 is not new.
#[tokio::test(flavor = "multi_thread")]
async fn a_monitor_waits_for_who_has_the_machine_s_record_and_its_number_is_not_new_after() {
    use std::os::fd::AsRawFd;
    let directory = tempfile::tempdir().expect("a folder");
    let path = |name: &str| directory.path().join(name);
    let (orders, owners) = (path("vmm.sock"), path("owners"));
    std::fs::create_dir(&owners).expect("a folder");
    let given = virtax_vmm::hold::given::Given::written_in(&owners);
    let held = std::fs::File::create(given.lock_of(MACHINE)).expect("the lock's file");
    // SAFETY: the file is open until the lock is let go of below.
    assert_eq!(unsafe { libc::flock(held.as_raw_fd(), libc::LOCK_EX) }, 0);

    let (blocks, cache) = (path("blocks.sock"), path("cache"));
    let words = |path: &std::path::Path| path.to_str().expect("a path in words").to_owned();
    let (at, blocks, cache, folder) = (
        words(&orders),
        words(&blocks),
        words(&cache),
        words(&owners),
    );
    let arguments = ["--orders", &at, "--storage", &blocks, "--assets", &cache];
    let environment = [
        (virtax_vmm::hold::STRICT_OWNER, "1:new"),
        (virtax_vmm::hold::given::OWNERS, folder.as_str()),
    ];
    let mut running =
        Running::start_with(env!("CARGO_BIN_EXE_virtax-vmm"), &arguments, &environment);
    let channel = unix(&mut running, &orders).await;
    let mut vmm = VmmClient::new(channel.clone());
    let taking = tokio::spawn(async move {
        vmm.take(TakeRequest {
            machine: Some(a_machine()),
            fittings: Some(its_fittings()),
        })
        .await
    });
    tokio::time::sleep(std::time::Duration::from_millis(700)).await;
    assert!(
        !taking.is_finished(),
        "the monitor took a number while another process had the machine's record"
    );
    assert!(
        !owners.join(format!("{MACHINE}.owner")).exists(),
        "and wrote it down"
    );

    // Who came first gives 1 out for the machine, and lets go.
    std::fs::write(owners.join(format!("{MACHINE}.owner")), "1\n").expect("the record");
    drop(held);
    taking
        .await
        .expect("the order ends")
        .expect("the machine is taken");
    let standing = GateClient::new(channel)
        .look(LookRequest {})
        .await
        .expect("a look");
    let said = standing.into_inner().no_life;
    assert!(
        said.contains("is never new") && said.contains("1 is written down"),
        "{said}"
    );
}

/// Two monitors are given the same machine at the same moment, both with a
/// setting that says that owner 1 is new. The number is new once: one of the
/// two is told by name that it is not, whichever comes second to the
/// machine's record.
#[tokio::test(flavor = "multi_thread")]
async fn a_number_that_two_monitors_say_is_new_at_the_same_moment_is_new_for_one() {
    for _ in 0..5 {
        let owners = tempfile::tempdir().expect("a folder");
        let folder = owners.path().join("owners");
        let folder = folder.to_str().expect("a path in words");
        let (one, other) = tokio::join!(
            with_a_machine_in("1:new", Some(folder)),
            with_a_machine_in("1:new", Some(folder))
        );
        let mut said = Vec::new();
        for (_directory, _running, _vmm, mut gate) in [one, other] {
            let standing = gate.look(LookRequest {}).await.expect("a look");
            said.push(standing.into_inner().no_life);
        }
        let new = said
            .iter()
            .filter(|said| said.contains("its life begins when one is"))
            .count();
        let not_new = said
            .iter()
            .filter(|said| said.contains("is never new"))
            .count();
        assert_eq!((new, not_new), (1, 1), "{said:?}");
    }
}

/// Has one call of the kernel fail with an error in the program that is
/// started next, and in nothing else: a filter of that program's own
/// (seccomp), set between its fork and its start.
fn failing(call: libc::c_long) -> impl FnMut() -> std::io::Result<()> + Send + Sync + 'static {
    let number = u32::try_from(call).expect("a call's number");
    let error = 0x0005_0000 | u32::try_from(libc::EIO).expect("an error's number");
    move || {
        let step = |code: u16, jt: u8, jf: u8, k: u32| libc::sock_filter { code, jt, jf, k };
        // The call's number is the first word of what the filter is shown. Equal: the error. Else: let it go.
        let filter = [
            step(0x20, 0, 0, 0),
            step(0x15, 0, 1, number),
            step(0x06, 0, 0, error),
            step(0x06, 0, 0, 0x7fff_0000),
        ];
        let program = libc::sock_fprog {
            len: 4,
            filter: filter.as_ptr().cast_mut(),
        };
        // SAFETY: both calls change only this process, which is the child between fork and exec; the
        // program and its filter live until the second call returns.
        let set = unsafe {
            libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0
                && libc::prctl(
                    libc::PR_SET_SECCOMP,
                    libc::SECCOMP_MODE_FILTER,
                    std::ptr::from_ref(&program),
                ) == 0
        };
        if set {
            Ok(())
        } else {
            Err(std::io::Error::last_os_error())
        }
    }
}

/// A monitor whose setting says that owner 1 is new, started so that one
/// call of the kernel fails in it, and given a machine. The folder for the
/// records is there already when `made` says so. What the monitor's gate
/// says of its life, the record of the machine if there is one, and the
/// names of the files in the folder.
async fn with_a_sync_that_fails(
    call: Option<libc::c_long>,
    made: bool,
) -> (String, Option<String>, Vec<String>) {
    use std::os::unix::process::CommandExt;
    let directory = tempfile::tempdir().expect("a folder");
    let path = |name: &str| directory.path().join(name);
    let (orders, owners) = (path("vmm.sock"), path("owners"));
    if made {
        std::fs::create_dir(&owners).expect("a folder");
    }
    let mut command = std::process::Command::new(env!("CARGO_BIN_EXE_virtax-vmm"));
    command
        .arg("--orders")
        .arg(&orders)
        .arg("--storage")
        .arg(path("blocks.sock"))
        .arg("--assets")
        .arg(path("cache"))
        .env(virtax_vmm::hold::STRICT_OWNER, "1:new")
        .env(virtax_vmm::hold::given::OWNERS, &owners);
    if let Some(call) = call {
        // SAFETY: the closure makes two calls of the kernel and touches no memory of the parent.
        unsafe { command.pre_exec(failing(call)) };
    }
    let mut monitor = command.spawn().expect("the monitor starts");
    for _ in 0..200 {
        if orders.exists() {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(50)).await;
    }
    let channel = virtax_program::unix_channel(orders.to_str().expect("a path in words"));
    let taken = VmmClient::new(channel.clone())
        .take(TakeRequest {
            machine: Some(a_machine()),
            fittings: Some(its_fittings()),
        })
        .await;
    let standing = GateClient::new(channel).look(LookRequest {}).await;
    monitor.kill().expect("the monitor is ended");
    monitor.wait().expect("and waited for");
    taken.expect("the machine is taken");
    let record = std::fs::read_to_string(owners.join(format!("{MACHINE}.owner"))).ok();
    let mut files: Vec<String> = std::fs::read_dir(&owners)
        .map(|files| {
            files
                .map(|file| {
                    file.expect("an entry")
                        .file_name()
                        .to_string_lossy()
                        .into_owned()
                })
                .collect()
        })
        .unwrap_or_default();
    files.sort();
    (
        standing.expect("a look").into_inner().no_life,
        record,
        files,
    )
}

/// A number is new only when it is written down and synced: the bytes of
/// its file, then the folder that has the file's name, and before both the
/// folder above when the folder for the records had to be made. The monitor
/// asks the kernel for each of the three, and when one fails, the number is
/// not new and the gate gets no life from it. What a sync is for shows only
/// when the power goes, which no test here cuts; what is seen here is that
/// each sync is asked for, in the monitor as it is built, and that its
/// failing is not passed over. Without a failing call the same monitor takes
/// the number as new: the control.
///
/// The bytes are synced with one call of the kernel (`fdatasync`) and the
/// folders with another (`fsync`); where the record stands afterwards says
/// which of the two folder syncs it was.
#[tokio::test]
async fn a_number_whose_file_or_folder_cannot_be_synced_is_not_new() {
    for made in [true, false] {
        let (whole, record, files) = with_a_sync_that_fails(None, made).await;
        assert!(whole.contains("its life begins when one is"), "{whole}");
        assert_eq!(record.as_deref(), Some("1\n"));
        assert_eq!(files, ["one.owner", "one.owner.lock"]);
    }

    // The bytes of the file: it has not taken the record's place.
    let (no_bytes, record, files) = with_a_sync_that_fails(Some(libc::SYS_fdatasync), true).await;
    assert!(!no_bytes.contains("its life begins"), "{no_bytes}");
    assert!(no_bytes.contains("was not said to be new"), "{no_bytes}");
    assert_eq!(
        record, None,
        "no record takes its place before its bytes are synced"
    );
    assert_eq!(
        files,
        ["one.owner.lock"],
        "and what was begun is not left lying about"
    );

    // The folder of the records, which was there: the record has its place in it, and the number is used up
    // without having been new.
    let (no_name, record, _) = with_a_sync_that_fails(Some(libc::SYS_fsync), true).await;
    assert!(!no_name.contains("its life begins"), "{no_name}");
    assert!(no_name.contains("was not said to be new"), "{no_name}");
    assert_eq!(record.as_deref(), Some("1\n"));

    // The folder above, when the folder of the records is made: nothing is written into a folder whose own
    // name is not synced.
    let (no_folder, record, _) = with_a_sync_that_fails(Some(libc::SYS_fsync), false).await;
    assert!(!no_folder.contains("its life begins"), "{no_folder}");
    assert!(no_folder.contains("was not said to be new"), "{no_folder}");
    assert_eq!(
        record, None,
        "no record in a folder whose own name is not synced"
    );
}

#[test]
fn a_strict_setting_written_wrong_stops_the_monitor_at_its_start() {
    // The last one says that the number is new, and nothing names the folder in which the numbers given
    // out are written down: a setting says "new" at every start, and is believed only against that record.
    for wrong in ["", "0", "one", "1:new"] {
        let directory = tempfile::tempdir().unwrap();
        let orders = directory.path().join("vmm.sock");
        let blocks = directory.path().join("blocks.sock");
        let mut monitor = std::process::Command::new(env!("CARGO_BIN_EXE_virtax-vmm"))
            .args(["--orders", orders.to_str().unwrap()])
            .args(["--storage", blocks.to_str().unwrap()])
            .env(virtax_vmm::hold::STRICT_OWNER, wrong)
            .env_remove(virtax_vmm::hold::given::OWNERS)
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::piped())
            .spawn()
            .unwrap();
        let started = std::time::Instant::now();
        let ended = loop {
            if let Some(ended) = monitor.try_wait().unwrap() {
                break Some(ended);
            }
            if started.elapsed() > std::time::Duration::from_secs(20) {
                break None;
            }
            std::thread::sleep(std::time::Duration::from_millis(50));
        };
        let Some(ended) = ended else {
            let _ = monitor.kill();
            panic!(
                "with the setting {wrong:?} the monitor runs on, perhaps with machines that are not strict"
            );
        };
        assert!(
            !ended.success(),
            "with the setting {wrong:?} the monitor ended as if all were well"
        );
        let mut words = String::new();
        for mut pipe in [
            Box::new(monitor.stdout.take().unwrap()) as Box<dyn std::io::Read>,
            Box::new(monitor.stderr.take().unwrap()),
        ] {
            pipe.read_to_string(&mut words).unwrap();
        }
        assert!(
            words.contains(virtax_vmm::hold::STRICT_OWNER),
            "{wrong:?}: {words}"
        );
        if wrong == "1:new" {
            assert!(
                words.contains(virtax_vmm::hold::given::OWNERS),
                "{wrong:?}: {words}"
            );
        }
    }
}
