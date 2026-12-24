// SPDX-License-Identifier: Apache-2.0
use door2::vote::*;

#[test]
fn raw_reply_does_not_cross_two_takeovers() {
    let held = Held {
        made: 1,
        identifiable: false,
    };
    assert!(held.may_release(1, 1));
    assert!(held.may_release(2, 1));
    assert!(!held.may_release(3, 2));
    assert!(
        Held {
            identifiable: true,
            ..held
        }
        .may_release(3, 2)
    );
}

#[test]
fn directory_bound_and_owner_exhaustion() {
    use door2::card::Lane;
    let lanes = |n| (1..=n).map(|writer| Lane { writer, boot: 1 }).collect();
    let h = Head {
        owner: 1,
        save: 0,
        sent: 0,
        digest: [1; 32],
    };
    assert!(Book::new(1, 1, lanes(341), h).is_err());
    let b = Book::new(1, 1, lanes(340), h).unwrap();
    let mut req = Request {
        machine: 1,
        expected_epoch: u64::MAX,
        slot: 339,
        destination: 340,
        boot: 1,
        copy: Source::Save,
        empty: None,
    };
    assert!(Attempt::new(&b, req, [0, 1, 2]).is_err());
    req.expected_epoch -= 1;
    assert!(Attempt::new(&b, req, [0, 1, 2]).is_ok());
    assert!(Attempt::new(&b, req, [0, 0, 2]).is_err());
}

#[test]
fn spent_directory_names_the_limit_and_the_next_step() {
    use door2::card::Lane;
    let lanes = (1..=340).map(|writer| Lane { writer, boot: 1 }).collect();
    let b = Book::new(
        1,
        1,
        lanes,
        Head {
            owner: 1,
            save: 0,
            sent: 0,
            digest: [1; 32],
        },
    )
    .unwrap();
    assert_eq!(b.bytes(), 65376);
    let req = Request {
        machine: 1,
        expected_epoch: 341,
        slot: 340,
        destination: 341,
        boot: 1,
        copy: Source::Save,
        empty: None,
    };
    let e = Attempt::new(&b, req, [0, 1, 2]).err().expect("slot reused");
    let why = e.to_string();
    assert!(
        why.contains("340") && why.contains("new generation"),
        "{why}"
    );
}
