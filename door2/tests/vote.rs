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
