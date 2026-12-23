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
    let keep = Keep::begin(directory, prepare(), None).unwrap();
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
