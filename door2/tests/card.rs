// SPDX-License-Identifier: Apache-2.0
use door2::card::{Card, Fault, Gone, Lane, Local, Played, Region, Slot};

const A: Lane = Lane { writer: 1, boot: 7 };
const B: Lane = Lane { writer: 2, boot: 8 };
const VOTE: Region = Region {
    machine: 1,
    generation: 3,
    slot: Slot::Votes,
};
const RAM: Region = Region {
    slot: Slot::Memory,
    ..VOTE
};

fn card_contract(card: &mut dyn Card) {
    let original = b"promise";
    card.write(VOTE, A, 7, original).unwrap();
    assert_eq!(card.read(VOTE, A, 7, original.len()).unwrap(), original);
    for wrong in [
        Region {
            generation: 2,
            ..VOTE
        },
        Region { machine: 2, ..VOTE },
    ] {
        assert!(card.read(wrong, A, 7, 1).is_err());
        assert!(card.write(wrong, A, 7, b"x").is_err());
    }
    assert!(card.write(VOTE, Lane { boot: 6, ..A }, 7, b"x").is_err());
    assert!(card.read(VOTE, A, usize::MAX, 2).is_err());
    assert!(card.write(VOTE, A, 4095, b"no").is_err());
    for slot in [Slot::Memory, Slot::Disk] {
        let region = Region { slot, ..VOTE };
        assert!(card.write(region, A, 0, b"x").is_err());
        assert_eq!(card.read(region, A, 0, 4).unwrap(), b"kept");
    }
    for slot in [Slot::Log, Slot::Saves] {
        let region = Region { slot, ..VOTE };
        card.write(region, B, 0, b"kept").unwrap();
        assert_eq!(card.read(region, B, 0, 4).unwrap(), b"kept");
    }
    assert!(card.close(A.writer, B.boot).is_err());
    card.close(A.writer, A.boot).unwrap();
    card.close(A.writer, A.boot).unwrap();
    assert!(card.write(VOTE, A, 7, b"refused").is_err());
    assert_eq!(card.read(VOTE, B, 7, original.len()).unwrap(), original);
    card.write(VOTE, B, 7, b"accepted").unwrap();
    assert_eq!(card.read(VOTE, B, 7, 8).unwrap(), b"accepted");
}

fn fixture() -> Local {
    Local::new(1, 3, [A, B], b"kept", b"kept", 4096).unwrap()
}

#[test]
fn local_contract() {
    card_contract(&mut fixture())
}
#[test]
fn played_contract() {
    card_contract(&mut Played::new(fixture()))
}

#[test]
fn played_failures() {
    let mut c = Played::new(fixture());
    c.write(VOTE, A, 0, b"old!").unwrap();
    c.inject(Fault::LateWrite);
    assert_eq!(c.write(VOTE, A, 0, b"late"), Err(Gone::Uncertain));
    c.close(A.writer, A.boot).unwrap();
    assert!(c.release().is_err());
    assert_eq!(c.read(VOTE, B, 0, 4).unwrap(), b"old!");
    c.inject(Fault::LostCompletion);
    assert_eq!(c.write(VOTE, B, 0, b"new!"), Err(Gone::Uncertain));
    assert_eq!(c.read(VOTE, B, 0, 4).unwrap(), b"new!");
    c.inject(Fault::TornRead);
    let torn = c.read(VOTE, B, 0, 4).unwrap();
    assert_ne!(torn, b"old!");
    assert_ne!(torn, b"new!");
    assert_eq!(c.check_page(VOTE, B, 0, b"new!"), Ok(()));
    c.inject(Fault::TornRead);
    assert_eq!(c.check_page(VOTE, B, 0, b"new!"), Err(Gone::Changed));
    c.inject(Fault::WrongGeneration);
    assert!(c.read(RAM, B, 0, 4).is_err());
    c.inject(Fault::Reset);
    assert!(c.read(RAM, B, 0, 4).is_err());
    assert!(c.write(VOTE, B, 0, b"late").is_err());
}

#[cfg(feature = "rig")]
#[test]
#[ignore = "requires two isolated servers, run by tests/metal/card.sh"]
fn verbs_contract() {
    door2::card::Real::check_refusals().expect("unauthenticated or wrong spare");
    let mut real = door2::card::Real::connect_from_env().expect("card connection");
    real.check_replay(B).expect("spare reused");
    card_contract(&mut real);
    real.check_revoked(A).expect("ended grant was still usable");
    assert_eq!(real.read(VOTE, B, 7, 8).unwrap(), b"accepted");
    assert!(door2::card::Real::connect_from_env().is_err());
    let before = real.read(RAM, B, 0, 4096).unwrap();
    let signal = |s: &str| std::fs::write("/run/door2/ready", s).unwrap();
    let wait = || std::fs::read_to_string("/run/door2/continue").unwrap();
    signal("armed\n");
    assert_eq!(wait(), "changed\n");
    assert_eq!(real.read(RAM, B, 0, 4).unwrap(), b"bad!");
    assert_eq!(real.check_page(RAM, B, 0, &before), Err(Gone::Changed));
    assert_eq!(real.read(VOTE, B, 7, 8).unwrap(), b"accepted");
    signal("observed\n");
    assert_eq!(wait(), "reset\n");
    assert!(real.read(RAM, B, 0, 4).is_err());
    assert_eq!(real.read(RAM, B, 0, 4), Err(Gone::Reset));
    signal("retired\n");
}

#[test]
fn page_changes_only_on_second_read() {
    struct Changing(usize);
    impl Card for Changing {
        fn read(&mut self, r: Region, l: Lane, off: usize, n: usize) -> Result<Vec<u8>, Gone> {
            assert_eq!((r, l, off, n), (VOTE, A, 7, 4));
            self.0 += 1;
            Ok(if self.0 == 1 { b"same" } else { b"torn" }.to_vec())
        }
        fn write(&mut self, _: Region, _: Lane, _: usize, _: &[u8]) -> Result<(), Gone> {
            unreachable!()
        }
        fn close(&mut self, _: u64, _: u64) -> Result<(), Gone> {
            unreachable!()
        }
    }
    let mut c = Changing(0);
    assert_eq!(c.check_page(VOTE, A, 7, b"same"), Err(Gone::Changed));
    assert_eq!(c.0, 2);
}
