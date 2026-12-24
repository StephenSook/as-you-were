//! A machine is written here as its devices write it, and read as a new vmm
//! reads it.

use std::os::fd::AsRawFd;

use super::access::{Answers, numbered};
use super::*;

fn device(kind: saved::Kind, slot: u32, name: &str) -> saved::Device {
    saved::Device {
        kind: kind.into(),
        name: name.to_owned(),
        slot,
        transport: Some(saved::Transport {
            queues: vec![saved::Queue::default(); 2],
            ..Default::default()
        }),
        device_config: vec![0; 64],
        ..Default::default()
    }
}

fn block(name: &str) -> virtax_machine::proto::Block {
    virtax_machine::proto::Block {
        name: name.to_owned(),
        volume: format!("volume-of-{name}"),
    }
}

pub fn prepare() -> proto::PrepareRequest {
    proto::PrepareRequest {
        machine: Some(virtax_machine::proto::Machine {
            id: String::from("kept"),
            blocks: vec![block("boot"), block("on-its-way")],
            ..Default::default()
        }),
        fittings: Some(proto::Fittings::default()),
        built: Some(proto::AsBuilt {
            memory: 1 << 30,
            queues: 2,
            room_cpus: 4,
            room_memory: 1 << 30,
            ..Default::default()
        }),
    }
}

/// A machine that runs, kept in `directory` as its devices write it.
pub fn running(directory: &Path) -> Keep {
    running_on(directory, None, Ok("armed\n".into()))
}

/// The same on the memory `memory`, where the host module says `region`.
fn running_on(directory: &Path, memory: Option<u64>, region: std::io::Result<String>) -> Keep {
    let mut prepare = prepare();
    let built = prepare.built.as_mut().unwrap();
    if let Some(bytes) = memory {
        (built.memory, built.room_memory) = (bytes / 2, bytes / 2);
    }
    let owned = own(directory).unwrap();
    let keep = Keep::begin_told(directory, owned, prepare, memory, region).unwrap();
    let mut devices = keep.answers(Part::Devices).unwrap();
    devices.changed(
        &kept::Devices {
            devices: vec![
                device(saved::Kind::Block, 1, "boot"),
                device(saved::Kind::Vsock, 2, "vsock"),
                device(saved::Kind::Memory, 3, "memory"),
            ],
            owed: vec![7],
            disks: vec![kept::Disk {
                slot: 1,
                ..Default::default()
            }],
            ..Default::default()
        },
        None,
    );
    keep.answers(Part::Serial).unwrap().changed(
        &kept::SerialPort {
            serial: Some(saved::Serial {
                in_buffer: b"typed".to_vec(),
                ..Default::default()
            }),
            ..Default::default()
        },
        None,
    );
    keep.answers(Part::Processors).unwrap().changed(
        &kept::Processors {
            flags: vec![PRESENT, 0, PRESENT, 0],
            ..Default::default()
        },
        None,
    );
    keep.answers(Part::Hotplug)
        .unwrap()
        .changed(&kept::Hotplug::default(), None);
    keep.plugged().unwrap().changed(saved::Plugged {
        requested: 3 * crate::vm::virtio::mem::BLOCK,
        blocks: vec![0b11],
    });
    keep.word(Word::VsockPort).set(1025);
    keep.word(Word::ClockIndex).set(0x0b);
    keep.word(Word::PciAddress).set(0x8000_0800);
    keep.order(|order| order.set_phase(kept::Phase::Running));
    keep
}

/// How the processors of the machine in `directory` left the run it is in:
/// none in an access.
fn left(directory: &Path) -> kept::ComeBack {
    let exit = |processor| Exit {
        processor,
        ..Default::default()
    };
    kept::ComeBack {
        exits: (0..4).map(exit).collect(),
        run: standing(directory, After::Vmm, false).map_or(0, |standing| standing.run),
    }
}

fn taken_up(directory: &Path) -> Result<Keep, Refused> {
    Keep::take_up(directory, left(directory))
}

#[test]
fn a_machine_is_read_as_its_devices_wrote_it() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    // Its vmm is gone without a word: nothing is closed or handed over.
    std::mem::forget(keep);
    let read = load(directory.path(), After::Vmm).unwrap();
    let state = read.state;
    assert!(!read.paused);
    assert_eq!((state.cpus, state.present), (2, vec![0, 2]));
    assert_eq!((state.memory, state.possible), (1 << 30, 4));
    let legacy = state.legacy.unwrap();
    assert_eq!(legacy.serial.unwrap().in_buffer, b"typed");
    assert_eq!(
        (legacy.clock_index, legacy.pci_address),
        (0x0b, 0x8000_0800)
    );
    assert_eq!(state.owed, [7]);
    assert_eq!(state.devices[1].next_port, 1025);
    let memory = &state.devices[2];
    let block = crate::vm::virtio::mem::BLOCK;
    assert_eq!(
        memory.device_config[PLUGGED_SIZE],
        (2 * block).to_le_bytes()
    );
    assert_eq!(
        memory.device_config[REQUESTED_SIZE],
        (3 * block).to_le_bytes()
    );
    assert_eq!(memory.plugged.as_ref().unwrap().blocks, [0b11]);
    // The block that was still being plugged in is not the machine's.
    let machine = read.prepare.machine.unwrap();
    assert_eq!(machine.blocks, [self::block("boot")]);
    assert!(read.prepare.fittings.unwrap().files.is_empty());
    let built = read.prepare.built.unwrap();
    assert_eq!(built.present, [0, 2]);
    assert_eq!((built.blocks.len(), built.blocks[0].queues), (1, 2));
}

/// Every field is named here, none by `..`: one that a device gains later
/// does not go past this test.
#[test]
fn a_device_comes_back_with_everything_it_had() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    let queue = saved::Queue {
        size: 256,
        vector: 1,
        enabled: true,
        desc: 0x1000,
        avail: 0x2000,
        used: 0x3000,
        position: Some(saved::Position {
            next_avail: 7,
            next_used: 6,
        }),
    };
    let net = saved::Device {
        kind: saved::Kind::Net.into(),
        name: String::from("eth0"),
        config: vec![1, 2, 3],
        transport: Some(saved::Transport {
            device_feature_select: 1,
            driver_feature_select: 1,
            driver_features: 1 << 32,
            config_vector: 0,
            status: 15,
            generation: 3,
            queue_select: 1,
            queues: vec![queue; 2],
            started_again: true,
        }),
        msix: Some(saved::Msix {
            enabled: true,
            masked: true,
            vectors: vec![saved::Vector {
                address_lo: 0xfee0_0000,
                address_hi: 1,
                data: 33,
                control: 1,
                pending: true,
            }],
        }),
        slot: 4,
        device_config: vec![9; 64],
        plugged: Some(saved::Plugged {
            requested: 1,
            blocks: vec![1],
        }),
        next_port: 1024,
        held: Some(saved::Held {
            owner: 7,
            before: 6,
            instant: 11,
            queues: vec![saved::HeldQueue {
                next: 5,
                skip: 2,
                began: 1,
                end: 9,
                queue: 0,
            }],
        }),
    };
    let mut devices = keep.answers(Part::Devices).unwrap();
    devices.changed(
        &kept::Devices {
            devices: vec![net.clone()],
            ..Default::default()
        },
        None,
    );
    std::mem::forget(keep);
    let read = load(directory.path(), After::Vmm).unwrap();
    assert_eq!(read.state.devices, [net]);
}

/// A strict machine comes back only with the words of the vmm before: a
/// file that is gone, or one that says nothing of the net, is not begun anew.
#[test]
fn a_strict_net_does_not_come_back_without_what_says_how_far_it_had_sent() {
    let net = |keep: &Keep| {
        keep.order(|order| {
            let machine = order.prepare.as_mut().unwrap().machine.as_mut().unwrap();
            machine.nets = vec![virtax_machine::proto::Net {
                name: "eth0".into(),
                ..Default::default()
            }];
            order.set_phase(kept::Phase::Running);
        });
    };
    // A first run: the words are made, and the net writes one.
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    net(&keep);
    let words = keep.words("eth0", 1).unwrap().expect("words");
    words.set(0, 7, 3);
    drop(keep);

    // It comes back with them.
    let keep = taken_up(directory.path()).unwrap();
    let words = keep.words("eth0", 1).unwrap().expect("its words again");
    let stood = words.stood(0).unwrap();
    assert_eq!((stood.place, stood.used), (7, 3));
    // A net of which the file says nothing: under the vmm before it had no words.
    let other = keep.words("eth1", 1).map(drop).unwrap_err();
    assert!(
        format!("{other:#}").contains("nothing says how far"),
        "{other:#}"
    );
    drop(keep);

    // The file is gone: the machine is not taken up at all, because its order says that its vmm sent
    // frames itself.
    std::fs::remove_file(directory.path().join(SENT)).unwrap();
    let gone = taken_up(directory.path()).map(drop).unwrap_err();
    assert!(
        matches!(&gone, Refused::Unreadable { file, .. } if *file == SENT),
        "{gone:?}"
    );
    assert!(
        !directory.path().join(SENT).exists(),
        "and it is not made anew, as if nothing had been sent"
    );
}

/// A refused gate is written down before the refusal is answered, and the
/// vmm that takes the machine up reads it: also when the vmm that refused it
/// ended at once after.
#[test]
fn a_refused_gate_is_known_to_the_vmm_that_takes_the_machine_up() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    assert_eq!(keep.gate_was_refused(), None);
    keep.order(|order| order.set_phase(kept::Phase::Paused));
    keep.gate_refused("owner 4 was seen");
    drop(keep);

    let read = super::order(directory.path()).unwrap();
    assert_eq!(read.gate_refused, "owner 4 was seen", "it is in the file");
    let keep = taken_up(directory.path()).unwrap();
    assert_eq!(keep.gate_was_refused().as_deref(), Some("owner 4 was seen"));
    keep.end();

    // A refusal without a reason is a refusal all the same.
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    keep.gate_refused("");
    assert!(keep.gate_was_refused().is_some());
    keep.end();
}

/// What its nets have sent is had again by the vmm that takes the machine
/// up, and a machine with more nets or queues than are kept says so.
#[test]
fn what_a_net_sent_is_kept_or_the_machine_is_not_protected() {
    let with = |nets: usize| {
        let directory = tempfile::tempdir().unwrap();
        let keep = running(directory.path());
        keep.order(|order| {
            let machine = order.prepare.as_mut().unwrap().machine.as_mut().unwrap();
            let net = |at| virtax_machine::proto::Net {
                name: format!("eth{at}"),
                ..Default::default()
            };
            machine.nets = (0..nets).map(net).collect();
        });
        (directory, keep)
    };
    let why = |directory: &tempfile::TempDir| match load(directory.path(), After::Vmm) {
        Err(Refused::NotProtected(why)) => why.join("; "),
        other => panic!("{other:?}"),
    };

    let (directory, keep) = with(sent::NETS);
    for at in 0..sent::NETS {
        let words = keep.sent(&format!("eth{at}"), sent::QUEUES).unwrap();
        words.set(sent::QUEUES - 1, 70_000, at as u16);
    }
    drop(keep);
    load(directory.path(), After::Vmm).unwrap();
    let keep = taken_up(directory.path()).unwrap();
    for at in 0..sent::NETS {
        let words = keep.sent(&format!("eth{at}"), sent::QUEUES).unwrap();
        let stood = words.stood(sent::QUEUES - 1).unwrap();
        assert_eq!((stood.place, usize::from(stood.used)), (70_000, at));
    }
    keep.end();
    assert!(!directory.path().join(SENT).exists());

    let (directory, keep) = with(sent::NETS + 1);
    let kept = (0..=sent::NETS).map(|at| keep.sent(&format!("eth{at}"), 1).is_some());
    assert_eq!(kept.filter(|kept| *kept).count(), sent::NETS);
    let more = why(&directory);
    assert!(more.contains("more than 8 nets"), "{more}");
    let (directory, keep) = with(1);
    assert!(keep.sent("eth0", sent::QUEUES + 1).is_none());
    let more = why(&directory);
    assert!(
        more.contains("eth0 has 65 transmit queues, and 64 are kept"),
        "{more}"
    );
}

#[test]
fn a_machine_that_cannot_go_on_is_refused_by_name() {
    let refused = |change: &dyn Fn(&Keep), after| {
        let directory = tempfile::tempdir().unwrap();
        change(&running(directory.path()));
        load(directory.path(), after).map(|_| ()).unwrap_err()
    };
    let nothing = tempfile::tempdir().unwrap();
    assert!(matches!(
        load(nothing.path(), After::Vmm),
        Err(Refused::Nothing(_))
    ));
    let phase = |phase| move |keep: &Keep| keep.order(|order| order.set_phase(phase));
    assert!(matches!(
        refused(&phase(kept::Phase::Starting), After::Vmm),
        Refused::Starting
    ));
    assert!(matches!(
        refused(&phase(kept::Phase::HandedOut), After::Vmm),
        Refused::HandedOut
    ));
    assert!(matches!(
        refused(&|keep| keep.ending(&Ending::PowerOff), After::Vmm),
        Refused::Ended(Ending::PowerOff)
    ));
    let not_served = |keep: &Keep| keep.ending(&Ending::NotServed("elsewhere".into()));
    assert!(matches!(
        refused(&not_served, After::Panic),
        Refused::Ended(Ending::NotServed(_))
    ));
    assert!(matches!(
        refused(&Keep::end, After::Vmm),
        Refused::Nothing(_)
    ));
    let why = |refused: Refused| match refused {
        Refused::NotProtected(why) => why.join(";"),
        other => panic!("{other}"),
    };
    assert_eq!(
        why(refused(
            &|keep| keep.unprotected("a new device", false),
            After::Vmm
        )),
        "a new device"
    );
    let lacking = |keep: &Keep| {
        keep.answers(Part::Devices).unwrap().changed(
            &kept::Devices {
                disks: vec![kept::Disk {
                    lack: String::from("no table"),
                    ..Default::default()
                }],
                ..Default::default()
            },
            None,
        );
    };
    assert_eq!(why(refused(&lacking, After::Vmm)), "no table");
    // The folder of a test lies in no memory that outlives a kernel, and
    // nothing was asked to write its processors down.
    assert_eq!(
        why(refused(&|_| {}, After::Panic)),
        format!("{NOT_KEPT};{NOT_WRITTEN}")
    );
}

/// A disk that its driver has started has a table of what it has in flight, or
/// says why not. A record that says neither is not taken for a disk with
/// nothing open.
#[test]
fn a_started_disk_of_which_nothing_is_said_is_not_protected() {
    let read = |change: &dyn Fn(&mut kept::Devices)| {
        let directory = tempfile::tempdir().unwrap();
        let mut disk = device(saved::Kind::Block, 1, "boot");
        disk.transport.as_mut().unwrap().status = 15;
        let mut devices = kept::Devices {
            devices: vec![disk],
            disks: vec![kept::Disk {
                slot: 1,
                ..Default::default()
            }],
            ..Default::default()
        };
        change(&mut devices);
        let keep = running(directory.path());
        let mut answers = keep.answers(Part::Devices).unwrap();
        answers.changed(&devices, None);
        match load(directory.path(), After::Vmm) {
            Ok(_) => String::new(),
            Err(Refused::NotProtected(why)) => why.join("; "),
            Err(other) => panic!("{other}"),
        }
    };
    let why = "block boot: nothing says which of its requests are in flight";
    assert_eq!(read(&|_| {}), why);
    assert_eq!(read(&|devices| devices.disks[0].slot = 2), why);
    assert_eq!(read(&|devices| devices.disks.clear()), why);
    let lacks = |devices: &mut kept::Devices| devices.disks[0].lack = "no table".into();
    assert_eq!(read(&lacks), "no table");
    // Nothing is open in a disk since its driver reset it, or before its
    // driver has started it.
    assert_eq!(read(&|devices| devices.disks[0].spent = true), "");
    let status = |devices: &mut kept::Devices, status| {
        devices.devices[0].transport.as_mut().unwrap().status = status;
    };
    assert_eq!(read(&|devices| status(devices, 11)), "");
}

/// A machine whose memory the host module has is not protected when that
/// module does not say that the memory outlives the kernel, whatever the
/// reason. One whose memory is a file of its own asks no module.
#[test]
fn memory_that_ends_with_the_kernel_is_no_protection() {
    use std::io::{Error, ErrorKind};
    let lacks = |memory: Option<u64>, region: std::io::Result<String>| {
        let directory = tempfile::tempdir().unwrap();
        let _keep = running_on(directory.path(), memory, region);
        let mut lacks = protection(directory.path()).unwrap().lacks;
        lacks.retain(|why| why != NOT_KEPT && !why.starts_with(NOT_WRITTEN));
        lacks
    };
    let off = "4096 bytes at 0x100000000 are not used: there is too little memory";
    for said in ["off", off, "", "armed no more"] {
        assert_eq!(
            lacks(None, Ok(format!("{said}\n"))),
            [format!("{ENDS}: the host module's kept region: {said}")]
        );
    }
    let none = lacks(None, Err(ErrorKind::NotFound.into()));
    assert_eq!(none.len(), 1, "{none:?}");
    assert!(none[0].starts_with(ENDS), "{none:?}");
    let unknown = lacks(None, Err(Error::other("no answer")));
    assert_eq!(unknown.len(), 1, "{unknown:?}");
    assert!(unknown[0].contains("no answer"), "{unknown:?}");
    assert_eq!(lacks(None, Ok("armed\n".into())), Vec::<String>::new());
    assert_eq!(lacks(Some(4096), Ok("off\n".into())), Vec::<String>::new());
    // A new vmm on the same kernel finds the memory all the same.
    let directory = tempfile::tempdir().unwrap();
    let owned = own(directory.path()).unwrap();
    let region = Ok("off\n".into());
    let keep = Keep::begin_told(directory.path(), owned, prepare(), None, region).unwrap();
    let order = &keep.order.lock().unwrap().order;
    assert!(order.unprotected.iter().all(|lack| lack.by_panic));
}

/// The exits a machine came back with are refused once its processors are
/// handed over, and until then what was carried out for them is known.
#[test]
fn what_was_carried_out_again_is_known_until_the_processors_are_handed_over() {
    let directory = tempfile::tempdir().unwrap();
    drop(running(directory.path()));
    let mut back = left(directory.path());
    back.exits[1] = Exit {
        processor: 1,
        reason: 2,
        port: true,
        write: true,
        place: 0x3f8,
        size: 1,
        count: 2,
        data: b"AB".to_vec(),
        ..Default::default()
    };
    let what = |keep: &Keep| keep.again().unwrap().remove(1);
    let keep = Keep::take_up(directory.path(), back.clone()).unwrap();
    let (exit, again) = what(&keep);
    assert_eq!(again, Again::Make(0));
    access::numbered_again(keep.numbers(), &exit, true, &mut b"AB".to_vec(), 0, |_| {});
    access::finish_again(keep.numbers(), 1);
    drop(keep);

    let keep = Keep::take_up(directory.path(), back.clone()).unwrap();
    assert_eq!(what(&keep).1, Again::Done);
    keep.order(|order| order.set_phase(kept::Phase::Running));
    assert!(keep.write_down(Path::new("/dev/null"), 2, |_, _, _| Ok(())));
    assert_eq!(keep.numbers().read(1), Some([1, 1, 0]));
    drop(keep);
    let late = Keep::take_up(directory.path(), back);
    assert!(matches!(late, Err(Refused::RanOn)));
}

/// Two starters read the machine. The vmm of the first one answers a device's
/// request and ends before its processors were handed over: what the other one
/// read would take that change back.
#[test]
fn what_was_read_before_another_vmm_wrote_is_not_gone_on_with() {
    type Writes = fn(&Keep);
    let writes: [(&str, Writes); 4] = [
        ("memory", |keep| {
            let plugged = saved::Plugged {
                requested: 3 * crate::vm::virtio::mem::BLOCK,
                blocks: vec![0b111],
            };
            keep.plugged()
                .unwrap()
                .answered(plugged, kept::MemoryRequest::default());
        }),
        ("the serial port", |keep| {
            let ports = saved::Serial::default();
            let port = kept::SerialPort {
                serial: Some(ports),
                ..Default::default()
            };
            keep.answers(Part::Serial).unwrap().changed(&port, None);
        }),
        ("a connection", |keep| keep.word(Word::VsockPort).set(1026)),
        ("an order to hold it", |keep| {
            keep.order(|order| order.set_phase(kept::Phase::Paused));
        }),
    ];
    for (what, writes) in writes {
        let directory = tempfile::tempdir().unwrap();
        drop(running(directory.path()));
        let (one, other) = (left(directory.path()), left(directory.path()));
        // One that only looks at it changes nothing.
        drop(Keep::take_up(directory.path(), one.clone()).unwrap());
        let keep = Keep::take_up(directory.path(), one).unwrap();
        writes(&keep);
        drop(keep);
        let late = Keep::take_up(directory.path(), other);
        assert!(matches!(late, Err(Refused::RanOn)), "{what}");
    }
}

/// A vmm writes on in the files it opened, whatever has their names since:
/// a machine whose files are gone, or others, could not come back.
#[test]
fn a_running_machine_whose_files_are_gone_or_others_is_not_protected() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running_on(directory.path(), Some(8192), Ok(String::new()));
    keep.order(|order| order.unprotected.clear());
    assert!(keep.write_down(Path::new("/dev/null"), 2, |_, _, _| Ok(())));
    let lacks = || keep.protection().lacks;
    assert_eq!(lacks(), [""; 0]);
    let parts = Part::ALL.map(Part::file);
    for file in parts.into_iter().chain([ORDER, ACCESS, PLUGGED, MEMORY]) {
        let (at, aside) = (directory.path().join(file), directory.path().join("aside"));
        std::fs::rename(&at, &aside).unwrap();
        assert!(
            lacks().iter().any(|why| why.contains(file)),
            "{:?}",
            lacks()
        );
        std::fs::copy(&aside, &at).unwrap();
        assert_eq!(
            lacks(),
            [format!("{file} is not the file its vmm writes any more")]
        );
        std::fs::rename(&aside, &at).unwrap();
        assert_eq!(lacks(), [""; 0]);
    }
}

/// Whether a crash would find the machine's processors is asked of what is
/// written while it runs, and follows each time the host module is asked.
#[test]
fn a_running_machine_says_whether_a_crash_finds_its_processors() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    let now = || {
        let mut now = protection(directory.path()).unwrap();
        now.lacks.retain(|why| why != NOT_KEPT);
        (now.lacks, now.written, now.processors)
    };
    // Not asked yet is no protection either.
    assert_eq!(now(), (vec![NOT_WRITTEN.to_owned()], 0, 0));

    let null = Path::new("/dev/null");
    let takes = |most: usize| {
        move |_: &File, name: u64, id: usize| match id < most && name != 0 {
            true => Ok(()),
            false => Err(String::from("no room")),
        }
    };
    let none = directory.path().join("none");
    assert!(!keep.write_down(&none, 2, takes(2)));
    let why = |why: &str| vec![format!("{NOT_WRITTEN}: {why}")];
    let no_device = why("the host module has no device for it");
    assert_eq!(now(), (no_device.clone(), 0, 2));
    assert!(!keep.write_down(null, 2, takes(1)));
    let one = why("it takes 1 of 2 processors, and not processor 1: no room");
    assert_eq!(now(), (one, 0, 2));
    let read = load(directory.path(), After::Vmm).unwrap();
    assert_eq!(read.crash, 0);
    let refused = load(directory.path(), After::Panic).unwrap_err();
    assert!(refused.to_string().contains(NOT_WRITTEN), "{refused}");

    assert!(keep.write_down(null, 2, takes(2)));
    assert_eq!(now(), (Vec::new(), 2, 2));
    let named = load(directory.path(), After::Vmm).unwrap().crash;
    assert_ne!(named, 0);
    // It comes back where the device is not there.
    assert!(!keep.write_down(&none, 2, takes(2)));
    assert_eq!(now(), (no_device, 0, 2));

    let nothing = tempfile::tempdir().unwrap();
    assert!(matches!(
        protection(nothing.path()),
        Err(Refused::Nothing(_))
    ));
}

/// A machine runs before it is protected, and may lose that again: since when
/// it is so is said beside when it was started.
#[test]
fn a_running_machine_says_since_when_it_is_protected() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    let times = || {
        std::thread::sleep(std::time::Duration::from_millis(3));
        let now = protection(directory.path()).unwrap();
        (now.started, now.since)
    };
    keep.order(|order| order.unprotected.clear());
    let (started, since) = times();
    assert!(started > 0 && since == 0);
    let null = Path::new("/dev/null");
    assert!(keep.write_down(null, 2, |_, _, _| Ok(())));
    let (same, first) = times();
    assert!(same == started && first > started);
    assert_eq!(times(), (started, first));

    keep.unprotected("something is missing", true);
    assert_eq!(times(), (started, 0));
    keep.order(|order| order.unprotected.clear());
    let (_, second) = times();
    assert!(second > first);

    // A disk that lacked something until later than that.
    let mut disks = kept::Devices {
        since: second + 5,
        ..Default::default()
    };
    let mut devices = keep.answers(Part::Devices).unwrap();
    devices.changed(&disks, None);
    assert_eq!(times(), (started, second + 5));
    disks.disks.push(kept::Disk {
        lack: String::from("no table"),
        ..Default::default()
    });
    devices.changed(&disks, None);
    assert_eq!(times(), (started, 0));
    devices.changed(&kept::Devices::default(), None);

    // The one that comes back is in the same run until its processors are
    // handed over, and then in another one.
    drop(keep);
    let keep = taken_up(directory.path()).unwrap();
    keep.order(|order| order.set_phase(kept::Phase::Running));
    assert_eq!(times(), (started, 0));
    for _ in 0..2 {
        assert!(keep.write_down(null, 2, |_, _, _| Ok(())));
        let (again, since) = times();
        assert!(again > second && since >= again);
        std::thread::sleep(std::time::Duration::from_millis(3));
        assert_eq!(times(), (again, since));
    }
}

/// The call to the host module, made on a file that does not know it.
#[test]
fn a_device_that_is_none_takes_no_processor() {
    let null = crash::open(Path::new("/dev/null")).unwrap();
    let other = std::io::Error::from_raw_os_error(libc::ENOTTY).to_string();
    assert_eq!(
        crash::keep(&null, 1, null.as_raw_fd()),
        Err(crash::Not::Why(other))
    );
}

/// Every write of a record is torn in turn, as a crash in it leaves it: what
/// is read is the machine before the write or after it, never between.
#[test]
fn a_record_torn_in_its_write_reads_as_the_one_before() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    let file = directory.path().join("serial");
    let typed = |bytes: &[u8]| kept::SerialPort {
        serial: Some(saved::Serial {
            in_buffer: bytes.to_vec(),
            ..Default::default()
        }),
        ..Default::default()
    };
    let mut answers = keep.answers(Part::Serial).unwrap();
    answers.changed(&typed(b"before"), None);
    let before = std::fs::read(&file).unwrap();
    answers.changed(&typed(b"after!"), None);
    let after = std::fs::read(&file).unwrap();
    let differs: Vec<usize> = (0..before.len())
        .filter(|at| before[*at] != after[*at])
        .collect();
    assert!(differs.len() > 32, "the write is seen: {}", differs.len());
    let mut seen = std::collections::BTreeSet::new();
    for cut in 0..=differs.len() {
        let mut torn = before.clone();
        for at in &differs[..cut] {
            torn[*at] = after[*at];
        }
        std::fs::write(&file, &torn).unwrap();
        let read = load(directory.path(), After::Vmm).unwrap();
        let typed = read.state.legacy.unwrap().serial.unwrap().in_buffer;
        assert!(typed == b"before" || typed == b"after!", "cut {cut}");
        seen.insert(typed);
    }
    assert_eq!(seen.len(), 2, "both are read");
}

/// The last access of a processor is found in whichever device's record it
/// stands.
#[test]
fn a_processors_last_access_is_found_in_any_devices_record() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    let access = |place| kept::Access {
        processor: 2,
        port: true,
        place,
        size: 1,
        count: 1,
        instruction: 0x1000,
        ..Default::default()
    };
    let give = |part, place, value: u8| {
        let mut answers: Answers = keep.answers(part).unwrap();
        numbered(
            keep.numbers(),
            access(place),
            || {},
            &mut [0],
            |data: &mut [u8]| {
                data[0] = value;
                answers.always(&kept::SerialPort::default(), Some(data));
            },
        );
    };
    give(Part::Serial, 0x3f8, b'A');
    give(Part::Hotplug, 0x500, b'B');
    std::mem::forget(keep);
    let exit = |place| Exit {
        processor: 2,
        reason: 2 | access::BEGUN,
        port: true,
        place,
        size: 1,
        count: 1,
        open: true,
        instruction: 0x1000,
        ..Default::default()
    };
    let again = |exit: Exit| {
        let mut back = left(directory.path());
        back.exits[2] = exit;
        let keep = Keep::take_up(directory.path(), back).unwrap();
        keep.again().unwrap().remove(2).1
    };
    assert_eq!(again(exit(0x500)), Again::Recorded(b"B".to_vec()));
    // An older one that stands in another record is not taken for it.
    assert!(matches!(again(exit(0x3f8)), Again::Refuse(_)));
}

#[test]
fn a_machine_whose_assets_are_not_there_is_not_protected() {
    let machines = tempfile::tempdir().unwrap();
    let directory = machines.path().join("one");
    std::fs::create_dir(&directory).unwrap();
    let keep = running(&directory);
    let from = machines.path().join("kernel");
    std::fs::write(&from, b"kernel").unwrap();
    let asset = assets::keep(&directory, &from, None).unwrap();
    keep.assets(prepare(), vec![asset.clone()], None);
    assert_eq!(
        load(&directory, After::Vmm).unwrap().assets,
        std::slice::from_ref(&asset)
    );

    let lacks = || protection(&directory).unwrap().lacks;
    keep.assets(
        prepare(),
        vec![asset.clone()],
        Some(String::from("no room")),
    );
    let lack = format!("{NOT_BESIDE}: no room");
    assert!(lacks().contains(&lack), "{:?}", lacks());
    // Its vmm alone may end: it holds what it could not keep elsewhere.
    assert!(load(&directory, After::Vmm).is_ok());
    keep.assets(prepare(), vec![asset.clone()], None);
    assert!(!lacks().contains(&lack), "{:?}", lacks());

    std::fs::remove_file(&asset.file).unwrap();
    let refused = load(&directory, After::Vmm).unwrap_err().to_string();
    assert!(refused.contains(&asset.file), "{refused}");
    assert!(lacks().iter().any(|lack| lack.contains(&asset.file)));
}

/// A record that does not fit takes the protection away while the machine
/// runs, and says so; the next one that fits gives it back, from then on.
#[test]
fn a_machine_whose_state_does_not_fit_is_not_protected_until_it_does() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    keep.order(|order| order.unprotected.clear());
    assert!(keep.write_down(Path::new("/dev/null"), 2, |_, _, _| Ok(())));
    let before = protection(directory.path()).unwrap();
    assert!(before.lacks.is_empty() && before.since > 0, "{before:?}");
    std::thread::sleep(std::time::Duration::from_millis(3));

    let serial = |unread: usize| kept::SerialPort {
        serial: Some(saved::Serial {
            in_buffer: vec![7; unread],
            ..Default::default()
        }),
        ..Default::default()
    };
    let mut answers = keep.answers(Part::Serial).unwrap();
    let mut plugged = keep.plugged().unwrap();
    let blocks = |bytes| saved::Plugged {
        requested: 0,
        blocks: vec![1; bytes],
    };
    let name = |id: usize| {
        keep.order(|order| {
            let machine = order.prepare.as_mut().unwrap().machine.as_mut();
            machine.unwrap().id = "a".repeat(id);
        });
    };
    let mut last = before.since;
    for file in ["serial", PLUGGED, ORDER] {
        let mut put = |bytes| match file {
            "serial" => answers.changed(&serial(bytes), None),
            PLUGGED => plugged.changed(blocks(bytes)),
            _ => name(bytes),
        };
        put(LARGE);
        let now = protection(directory.path()).unwrap();
        let [why] = &now.lacks[..] else {
            panic!("{:?}", now.lacks);
        };
        assert!(
            why.starts_with(&format!("{file} cannot be read: ")),
            "{why}"
        );
        assert!(why.ends_with("bytes and does not fit"), "{why}");
        assert_eq!(now.since, 0);
        assert!(load(directory.path(), After::Vmm).is_err());

        put(5);
        let now = protection(directory.path()).unwrap();
        assert!(now.lacks.is_empty(), "{:?}", now.lacks);
        assert!(now.since > last, "{} and {last}", now.since);
        last = now.since;
        std::thread::sleep(std::time::Duration::from_millis(3));
    }
}

/// A block that is a file here is written through the page cache, which ends
/// with the kernel. The machine is not protected from the moment the order
/// names one until it names none, and comes back after its vmm's end alone.
#[test]
fn a_machine_with_a_block_that_is_a_file_here_is_not_protected() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    keep.order(|order| order.unprotected.clear());
    assert!(keep.write_down(Path::new("/dev/null"), 2, |_, _, _| Ok(())));
    let now = || protection(directory.path()).unwrap();
    let before = now();
    assert!(before.lacks.is_empty() && before.since > 0, "{before:?}");
    let files = |files: &[&str]| {
        let files = files.iter().map(|block| proto::File {
            block: String::from(*block),
            file: String::from("/nowhere"),
        });
        keep.order(|order| {
            let fittings = order.prepare.as_mut().unwrap().fittings.as_mut();
            fittings.unwrap().files = files.collect();
        });
    };
    std::thread::sleep(std::time::Duration::from_millis(3));
    files(&["on-its-way"]);
    let said = now();
    let why = "its block on-its-way is a file its vmm writes by itself";
    assert_eq!((&said.lacks[..], said.since), (&[why.to_owned()][..], 0));
    let read = load(directory.path(), After::Vmm).unwrap().prepare;
    assert_eq!(read.fittings.unwrap().files, [], "it has no such device");
    files(&[]);
    let after = now();
    assert!(after.lacks.is_empty() && after.since > before.since);
}

/// What a vmm keeps is its own while it lives: another one neither begins
/// there nor takes the machine up, and leaves it as it is.
#[test]
fn a_directory_whose_vmm_lives_is_refused_to_another() {
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    let read = || load(directory.path(), After::Vmm).unwrap().state;
    let before = read();
    // From here on this is another vmm.
    held::forget(directory.path());
    let owned = own(directory.path());
    assert!(matches!(owned, Err(NotHeld::ByAnother)), "{owned:?}");
    let taken = taken_up(directory.path());
    assert!(matches!(taken, Err(Refused::Held(..))), "{taken:?}");
    assert_eq!(read(), before);
    drop(keep);
    // Its own next start is not another vmm's.
    let first = taken_up(directory.path()).unwrap();
    let owned = own(directory.path()).unwrap();
    let second = Keep::begin(directory.path(), owned, prepare(), None).unwrap();
    drop((first, second));
}

/// Who has no vmm for a machine that is over takes it away as its vmm would,
/// and leaves one alone that a vmm has.
#[test]
fn a_machine_that_no_vmm_has_is_taken_away_whole() {
    let machines = tempfile::tempdir().unwrap();
    let directory = machines.path().join("one");
    let unasked = |of: Option<&Whose>| panic!("asked of {of:?}");
    assert!(remove(&directory, unasked).unwrap());
    std::fs::create_dir(&directory).unwrap();
    let kernel = machines.path().join("kernel");
    std::fs::write(&kernel, "a kernel").unwrap();
    let keep = running(&directory);
    let asset = assets::keep(&directory, &kernel, None).unwrap();
    keep.assets(prepare(), vec![asset.clone()], None);
    // It is this vmm's, or another one's.
    for other in [false, true] {
        if other {
            held::forget(&directory);
        }
        assert!(!remove(&directory, unasked).unwrap());
        let left = load(&directory, After::Vmm).unwrap();
        assert_eq!(left.assets, std::slice::from_ref(&asset));
    }
    let started = keep.protection().started;
    drop(keep);
    let kept = Some(Whose {
        machine: String::from("kept"),
        started,
    });
    assert!(started > 0);
    // No other vmm can have it while its caller looks whether it is over, and when
    // it is not, all of it is there and another one can.
    let not_over = |of: Option<&Whose>| {
        assert_eq!(of, kept.as_ref());
        let held = held::free(&directory);
        assert!(matches!(held, Err(NotHeld::ByAnother)), "{held:?}");
        false
    };
    assert!(!remove(&directory, not_over).unwrap());
    drop(held::free(&directory).unwrap());
    let left = load(&directory, After::Vmm).unwrap();
    assert_eq!(left.assets, std::slice::from_ref(&asset));

    let over = |of: Option<&Whose>| of == kept.as_ref();
    assert!(remove(&directory, over).unwrap());
    assert!(!directory.exists());
    let shared = machines.path().join(".assets");
    assert_eq!(std::fs::read_dir(shared).unwrap().count(), 0);

    // What nobody here has written is not taken away, and there is no machine.
    std::fs::create_dir(&directory).unwrap();
    drop(running(&directory));
    std::fs::write(directory.join("a letter"), "").unwrap();
    let why = remove(&directory, |_| true).unwrap_err().to_string();
    assert!(why.contains("a letter"), "{why}");
    assert!(matches!(
        load(&directory, After::Vmm),
        Err(Refused::Nothing(_))
    ));
    assert_eq!(std::fs::read_dir(&directory).unwrap().count(), 1);
}

/// A machine whose order is gone, or was never written, is none: what is left
/// of it goes when the caller says so. An order that is there and cannot be
/// read is told, and nothing is touched.
#[test]
fn what_is_left_of_a_machine_is_taken_away_as_of_none() {
    let machines = tempfile::tempdir().unwrap();
    let directory = machines.path().join("one");
    let order = directory.join(ORDER);
    let files = || std::fs::read_dir(&directory).unwrap().count();
    let of_none = |of: Option<&Whose>| {
        assert_eq!(of, None);
        true
    };
    let ways: [&dyn Fn(); 4] = [
        &|| std::fs::remove_file(&order).unwrap(),
        &|| std::fs::write(&order, "").unwrap(),
        &|| std::fs::write(&order, [0; 3 * 4096]).unwrap(),
        &|| drop(Record::create(&order, LARGE).unwrap()),
    ];
    for left in ways {
        std::fs::create_dir(&directory).unwrap();
        drop(running(&directory));
        left();
        let before = files();
        assert!(!remove(&directory, |of| !of_none(of)).unwrap());
        assert_eq!(files(), before);
        assert!(remove(&directory, of_none).unwrap());
        assert!(!directory.exists());
    }

    std::fs::create_dir(&directory).unwrap();
    drop(running(&directory));
    std::fs::write(&order, "another program's").unwrap();
    let before = files();
    let why = remove(&directory, |of| panic!("asked of {of:?}")).unwrap_err();
    assert!(why.to_string().contains("order cannot be read"), "{why}");
    assert_eq!(files(), before);
}

/// Who reads a machine and starts a vmm for it does so before that vmm holds
/// the directory: another vmm may have gone on with the machine by then.
#[test]
fn a_machine_that_went_on_meanwhile_is_not_taken_up() {
    let then = |change: &dyn Fn(&Keep)| {
        let directory = tempfile::tempdir().unwrap();
        let keep = running(directory.path());
        let said = left(directory.path());
        load(directory.path(), After::Vmm).unwrap();
        change(&keep);
        drop(keep);
        Keep::take_up(directory.path(), said).map(|_| ())
    };
    then(&|_| {}).unwrap();
    let phase = |phase| move |keep: &Keep| keep.order(|order| order.set_phase(phase));
    assert!(matches!(
        then(&phase(kept::Phase::HandedOut)),
        Err(Refused::HandedOut)
    ));
    assert!(matches!(
        then(&|keep| keep.ending(&Ending::PowerOff)),
        Err(Refused::Ended(Ending::PowerOff))
    ));
    assert!(matches!(
        then(&|keep| keep.unprotected("a new device", false)),
        Err(Refused::NotProtected(_))
    ));
    assert!(matches!(then(&Keep::end), Err(Refused::Nothing(_))));
    let ran = |keep: &Keep| keep.order(|order| order.started += 1);
    assert!(matches!(then(&ran), Err(Refused::RanOn)));
}

/// A processor that is said twice would make its access twice, and one that
/// is missing not at all.
#[test]
fn exits_that_a_machine_cannot_have_left_are_refused() {
    let directory = tempfile::tempdir().unwrap();
    drop(running(directory.path()));
    let write = Exit {
        processor: 1,
        reason: 2,
        port: true,
        write: true,
        place: 0x3f8,
        size: 1,
        count: 3,
        data: b"abc".to_vec(),
        ..Default::default()
    };
    let taken = |change: &dyn Fn(&mut Vec<Exit>)| {
        let mut back = left(directory.path());
        back.exits[1] = write.clone();
        change(&mut back.exits);
        match Keep::take_up(directory.path(), back) {
            Ok(_) => String::new(),
            Err(Refused::NotItsExits(why)) => why,
            Err(other) => panic!("{other}"),
        }
    };
    assert_eq!(taken(&|_| {}), "");
    assert_eq!(taken(&|exits| exits.reverse()), "");
    let of = |change: fn(&mut Exit)| taken(&move |exits| change(&mut exits[1]));
    for (why, said) in [
        (
            "nothing is said of processor 3",
            taken(&|exits| drop(exits.pop())),
        ),
        (
            "processor 1 is said twice",
            taken(&|exits| exits.push(exits[1].clone())),
        ),
        (
            "the machine has no processor 4",
            of(|exit| exit.processor = 4),
        ),
        ("a size", of(|exit| exit.size = 3)),
        ("a size", of(|exit| exit.count = 0)),
        ("a size", of(|exit| exit.place = 0x1_0000)),
        ("without all", of(|exit| exit.data.truncate(2))),
        ("without all", of(|exit| exit.write = false)),
        ("does not name", of(|exit| exit.port = false)),
        ("does not name", of(|exit| exit.reason = 6)),
        ("no such part", of(|exit| exit.parts = 2)),
    ] {
        assert!(said.contains(why), "{why}: {said}");
    }
}

/// What a comeback opens is what protects the machine: without any of it the
/// machine is not protected and is not taken up, and nothing is made anew in
/// its place.
#[test]
fn a_machine_without_a_file_it_needs_is_not_protected_and_not_taken_up() {
    use std::os::unix::fs::MetadataExt;

    let machine = || {
        let directory = tempfile::tempdir().unwrap();
        let keep = running_on(directory.path(), Some(8192), Ok("armed".into()));
        let table = directory.path().join("table");
        std::fs::write(&table, [0; 64]).unwrap();
        keep.answers(Part::Devices).unwrap().changed(
            &kept::Devices {
                devices: vec![
                    device(saved::Kind::Block, 1, "boot"),
                    device(saved::Kind::Memory, 3, "memory"),
                ],
                disks: vec![kept::Disk {
                    slot: 1,
                    table: Some(kept::Table {
                        file: table.display().to_string(),
                        inode: std::fs::metadata(&table).unwrap().ino(),
                        bytes: 64,
                        ..Default::default()
                    }),
                    ..Default::default()
                }],
                ..Default::default()
            },
            None,
        );
        keep.sent("eth0", 1).unwrap();
        directory
    };
    let refused = |directory: &Path| {
        let lacks = protection(directory).unwrap().lacks.join("; ");
        let taken = taken_up(directory).err().map(|why| why.to_string());
        let known = |lack: &&str| !lack.contains(NOT_KEPT) && !lack.contains(NOT_WRITTEN);
        let lacks: Vec<&str> = lacks.split("; ").filter(known).collect();
        (lacks.join("; "), taken.unwrap_or_default())
    };
    let whole = machine();
    assert_eq!(refused(whole.path()), (String::new(), String::new()));
    let files = [
        ACCESS,
        "devices",
        "serial",
        "hotplug",
        "processors",
        PLUGGED,
        SENT,
        MEMORY,
        "table",
    ];
    for file in files {
        let directory = machine();
        let path = directory.path().join(file);
        std::fs::remove_file(&path).unwrap();
        let (lacks, taken) = refused(directory.path());
        assert!(lacks.contains(file), "{file}: {lacks}");
        assert!(taken.contains(file), "{file}: {taken}");
        assert!(!path.exists(), "{file} is made anew");
    }
    // Another one in its place, or not all of it.
    let directory = machine();
    let other = directory.path().join("other");
    std::fs::write(&other, [0; 64]).unwrap();
    std::fs::rename(other, directory.path().join("table")).unwrap();
    let (lacks, taken) = refused(directory.path());
    let why = "block boot: ";
    assert!(
        lacks.contains(why) && taken.contains(why),
        "{lacks} {taken}"
    );
    let directory = machine();
    let memory = File::options()
        .write(true)
        .open(directory.path().join(MEMORY))
        .unwrap();
    memory.set_len(4096).unwrap();
    let (lacks, taken) = refused(directory.path());
    let why = "it has 4096 bytes, and the machine 8192";
    assert!(
        lacks.contains(why) && taken.contains(why),
        "{lacks} {taken}"
    );
}

/// The life of a strict machine's gate is written down with the machine: the
/// gate of the vmm that takes the machine up begins above it, whatever that
/// vmm's clock says.
#[test]
fn the_life_of_a_gate_is_kept_with_the_machine_and_the_gate_after_begins_above_it() {
    use super::access::Word;
    use crate::hold::Gate;
    // As the orders do it before they build a machine: the gate is told what the machine's kept memory
    // says of its life, and how to write the next one there.
    let before_a_machine =
        |gate: &Gate, keep: &Keep| crate::orders::before_a_machine(Some(gate), Some(keep));
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    assert_eq!(
        keep.word(Word::GateLife).get(),
        0,
        "a machine without a gate"
    );
    // Kept memory that is fresh gives a life only to a number that is said to be new.
    let first = Gate::closed(1);
    first.given_a_machine("m");
    before_a_machine(&first, &keep);
    assert!(first.begin_life().is_err());
    assert_eq!(keep.word(Word::GateLife).get(), 0);
    first.owner_is_new();
    assert_eq!(first.begin_life(), Ok(1));
    assert_eq!(keep.word(Word::GateLife).get(), 1);
    let last = (0..3)
        .map(|_| first.begin_instant().unwrap())
        .next_back()
        .unwrap();
    drop(keep);

    // The vmm after it reads what stands there, and writes its own before it takes a frame.
    let after = taken_up(directory.path()).unwrap();
    let gate = Gate::closed(1);
    gate.given_a_machine("m");
    before_a_machine(&gate, &after);
    assert_eq!(
        after.word(Word::GateLife).get(),
        1,
        "nothing is written yet"
    );
    assert_eq!(gate.begin_life(), Ok(2));
    assert_eq!(after.word(Word::GateLife).get(), 2);
    assert!(gate.instant() > last, "{} and {last}", gate.instant());
}
