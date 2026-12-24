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

fn prepare() -> proto::PrepareRequest {
    proto::PrepareRequest {
        machine: Some(virtax_machine::proto::Machine {
            id: String::from("kept"),
            blocks: vec![block("boot"), block("on-its-way")],
            ..Default::default()
        }),
        fittings: Some(proto::Fittings {
            files: vec![proto::File {
                block: String::from("on-its-way"),
                file: String::from("/nowhere"),
            }],
            ..Default::default()
        }),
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
fn running(directory: &Path) -> Keep {
    running_on(directory, None, Ok("armed\n".into()))
}

/// The same on the memory `memory`, where the host module says `region`.
fn running_on(directory: &Path, memory: Option<u64>, region: std::io::Result<String>) -> Keep {
    let keep = Keep::begin_told(directory, prepare(), memory, region).unwrap();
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
    let keep = Keep::take_up(directory.path(), Vec::new()).unwrap();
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

    // The file is gone.
    std::fs::remove_file(directory.path().join(SENT)).unwrap();
    let keep = Keep::take_up(directory.path(), Vec::new()).unwrap();
    let gone = keep.words("eth0", 1).map(drop).unwrap_err();
    assert!(format!("{gone:#}").contains("is not there"), "{gone:#}");
    assert!(
        !directory.path().join(SENT).exists(),
        "and it is not made anew, as if nothing had been sent"
    );
    keep.end();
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
    let keep = Keep::take_up(directory.path(), Vec::new()).unwrap();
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
    let keep = Keep::take_up(directory.path(), Vec::new()).unwrap();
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
    let keep = Keep::begin_told(directory.path(), prepare(), None, Ok("off\n".into())).unwrap();
    let order = &keep.order.lock().unwrap().order;
    assert!(order.unprotected.iter().all(|lack| lack.by_panic));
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

    // The one that comes back is another run, and its processors are too.
    drop(keep);
    let keep = Keep::take_up(directory.path(), Vec::new()).unwrap();
    keep.order(|order| order.set_phase(kept::Phase::Running));
    let (again, since) = times();
    assert!(again > second && since == 0);
    assert!(keep.write_down(null, 2, |_, _, _| Ok(())));
    assert!(times().1 > second);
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
        let keep = Keep::take_up(directory.path(), vec![exit]).unwrap();
        keep.again().unwrap().remove(0).1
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
    let begun = Keep::begin(directory.path(), prepare(), None);
    let why = format!("{:#}", begun.unwrap_err());
    assert!(why.contains("another vmm that lives keeps"), "{why}");
    let taken = Keep::take_up(directory.path(), Vec::new());
    assert!(matches!(taken, Err(Refused::Held(..))), "{taken:?}");
    assert_eq!(read(), before);
    drop(keep);
    // Its own next start is not another vmm's.
    let first = Keep::take_up(directory.path(), Vec::new()).unwrap();
    let second = Keep::begin(directory.path(), prepare(), None).unwrap();
    drop((first, second));
}

/// The life of a strict machine's gate is written down with the machine: the
/// gate of the vmm that takes the machine up begins above it, whatever that
/// vmm's clock says.
#[test]
fn the_life_of_a_gate_is_kept_with_the_machine_and_the_gate_after_begins_above_it() {
    use super::access::Word;
    use crate::hold::Gate;
    let directory = tempfile::tempdir().unwrap();
    let keep = running(directory.path());
    assert_eq!(
        keep.word(Word::GateLife).get(),
        0,
        "a machine without a gate"
    );
    let first = Gate::closed(1);
    keep.gate_lives(&first).unwrap();
    let by_the_clock = first.life();
    assert_eq!(keep.word(Word::GateLife).get(), by_the_clock);
    let last = (0..3).map(|_| first.begin_instant()).next_back().unwrap();
    // The clock of that vmm was far ahead of the one that comes after it.
    keep.word(Word::GateLife).set(by_the_clock + 1000);
    let last = last + (1000 << 40);
    drop(keep);

    let after = Keep::take_up(directory.path(), Vec::new()).unwrap();
    let gate = Gate::closed(1);
    after.gate_lives(&gate).unwrap();
    assert_eq!(gate.life(), by_the_clock + 1001);
    assert_eq!(after.word(Word::GateLife).get(), by_the_clock + 1001);
    assert!(gate.instant() > last, "{} and {last}", gate.instant());

    // A gate that has taken an instant in a life that is not above the written one is refused.
    after.word(Word::GateLife).set(by_the_clock + 5000);
    gate.begin_instant();
    let why = format!("{:#}", after.gate_lives(&gate).unwrap_err());
    assert!(why.contains("cannot be set above"), "{why}");
    assert_eq!(after.word(Word::GateLife).get(), by_the_clock + 5000);
}
