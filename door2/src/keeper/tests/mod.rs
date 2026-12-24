// SPDX-License-Identifier: Apache-2.0
use super::*;
use std::sync::atomic::{AtomicUsize, Ordering};

// Only the device boundary is played. Exercise the keeper's actual RPC handler.
thread_local! {
    static MADE: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}
pub(super) struct Link {
    pub endpoint: [u8; 128],
    fail_close: bool,
}
impl Link {
    pub fn pci(&self) -> Result<(String, String), Gone> {
        Ok(("0000:01:00.0".into(), "8086:159b".into()))
    }
    pub fn make(_: &Config, _: Option<&[File]>) -> Result<Self, Gone> {
        MADE.set(MADE.get() + 1);
        static NEXT: AtomicUsize = AtomicUsize::new(1);
        Ok(Self {
            endpoint: [NEXT.fetch_add(1, Ordering::Relaxed) as u8; 128],
            fail_close: false,
        })
    }
    pub fn pair(&mut self, wire: &[u8; 128], _: &[usize; 5]) -> Result<(), Gone> {
        if wire[0] == 0 {
            return Err(Gone::Transport(22));
        }
        self.fail_close = wire[0] == 2;
        Ok(())
    }
    pub fn revoke(&mut self) -> Result<(), Gone> {
        if std::mem::take(&mut self.fail_close) {
            return Err(Gone::Transport(16));
        }
        Ok(())
    }
}
const LANE: Lane = Lane { writer: 1, boot: 1 };
struct Fixture(Config);
impl Fixture {
    fn new() -> Self {
        use std::os::unix::fs::DirBuilderExt;
        static NEXT: AtomicUsize = AtomicUsize::new(1);
        let state = std::env::temp_dir().join(format!(
            "door2-keeper-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        std::fs::DirBuilder::new()
            .mode(0o700)
            .create(&state)
            .unwrap();
        let files = std::array::from_fn(|i| {
            let path = state.join(i.to_string());
            File::create_new(&path).unwrap().set_len(4096).unwrap();
            path
        });
        let local = Ipv4Addr::LOCALHOST;
        Self(Config {
            machine: 1,
            generation: 1,
            lengths: [4096; 5],
            local,
            storage: SocketAddrV4::new(local, 1),
            state,
            lanes: vec![LANE],
            files: Some(files),
            strict_note: None,
            #[cfg(feature = "rig")]
            ssh_control: false,
            common: toml::from_str("controls=[]").unwrap(),
        })
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        std::fs::remove_dir_all(&self.0.state).unwrap();
    }
}
fn ask(k: &Keeper, action: Action, ticket: &[u8], pair: u8) -> Result<CardAnswer, tonic::Code> {
    let q = CardRequest {
        machine: k.layout.machine,
        generation: k.layout.generation,
        writer: 1,
        boot: 1,
        action: action as i32,
        ticket: ticket.to_vec(),
        endpoint: if action == Action::Attach {
            vec![pair; 128]
        } else {
            vec![]
        },
    };
    runtime()
        .unwrap()
        .block_on(k.card(Request::new(q)))
        .map(Response::into_inner)
        .map_err(|e| e.code())
}
#[test]
fn pair_failure_retires_the_ticket_and_keeps_a_spare() {
    let f = Fixture::new();
    let k = Keeper::new(&f.0).unwrap();
    let first = ask(&k, Action::Prepare, &[], 0).unwrap();
    let spare = ask(&k, Action::Prepare, &first.ticket, 0);
    assert!(ask(&k, Action::Attach, &first.ticket, 0).is_err());
    let replacement = ask(&k, Action::Prepare, &[], 0).expect("failed pair left no lane");
    assert!(replacement.ticket != first.ticket && replacement.endpoint != first.endpoint);
    assert!(ask(&k, Action::Attach, &first.ticket, 1).is_err());
    let spare = spare.expect("second spare");
    assert!(spare.ticket != replacement.ticket && spare.ticket != first.ticket);
    ask(&k, Action::Attach, &spare.ticket, 1).expect("spare failed");
    assert!(ask(&k, Action::Attach, &spare.ticket, 1).is_err());
    assert!(ask(&k, Action::Attach, &replacement.ticket, 1).is_err());
}
#[test]
fn two_readers_cannot_take_the_same_spare() {
    let f = Fixture::new();
    f.0.save("ready", LANE, &[1; 160]).unwrap();
    f.0.save("ready-next", LANE, &[2; 160]).unwrap();
    std::thread::scope(|scope| {
        let a = scope.spawn(|| f.0.consume(LANE));
        let b = scope.spawn(|| f.0.consume(LANE));
        let a = a.join().unwrap().expect("a spare");
        let b = b.join().unwrap().expect("another spare");
        assert!(a != b);
    });
    assert!(f.0.consume(LANE).is_err());
}

#[test]
fn old_ticket_cannot_reopen_or_cross_a_restart() {
    let mut f = Fixture::new();
    let k = Keeper::new(&f.0).unwrap();
    let old = ask(&k, Action::Prepare, &[], 0).unwrap();
    ask(&k, Action::Attach, &old.ticket, 1).unwrap();
    ask(&k, Action::Close, &old.ticket, 0).unwrap();
    assert!(ask(&k, Action::Attach, &old.ticket, 1).is_err());
    drop(k);
    let before = MADE.get();
    assert!(Keeper::new(&f.0).is_err());
    let registered = MADE.get() - before;
    f.0.generation += 1;
    let k = Keeper::new(&f.0).unwrap();
    let fresh = ask(&k, Action::Prepare, &[], 0).unwrap();
    assert!(fresh.endpoint != old.endpoint && fresh.ticket != old.ticket);
    assert!(ask(&k, Action::Attach, &old.ticket, 1).is_err());
    assert!(ask(&k, Action::Close, &old.ticket, 0).is_err());
    ask(&k, Action::Attach, &fresh.ticket, 1).unwrap();
    assert_eq!(registered, 0, "spent generation touched the card");
}

#[test]
fn close_is_not_complete_until_revoke_succeeds() {
    let f = Fixture::new();
    let k = Keeper::new(&f.0).unwrap();
    let a = ask(&k, Action::Prepare, &[], 0).unwrap();
    ask(&k, Action::Attach, &a.ticket, 2).unwrap();
    assert!(ask(&k, Action::Close, &a.ticket, 0).is_err());
    assert!(
        !k.grants.lock().unwrap()[&LANE].closed,
        "failed revoke marked closed"
    );
    assert!(ask(&k, Action::Prepare, &[], 0).is_err());
    ask(&k, Action::Close, &a.ticket, 0).unwrap();
    assert!(k.grants.lock().unwrap()[&LANE].closed);
}

#[test]
fn strict_note_is_shared_until_last_revoke() {
    let mut f = Fixture::new();
    let mut second = Fixture::new();
    let path = f.0.state.join("kept");
    let file = File::options()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&path)
        .unwrap();
    file.set_len(crate::note::Note::SIZE as u64).unwrap();
    let read = || std::fs::read(&path).unwrap();
    let empty = read();
    for cfg in [&mut f.0, &mut second.0] {
        cfg.strict_note = Some(StrictNote {
            path: path.clone(),
            run: 7,
            recovery: Strict::Strict,
        });
    }
    second.0.machine += 1;
    let a = Keeper::new(&f.0).unwrap();
    let b = Keeper::new(&second.0).unwrap();
    let ta = ask(&a, Action::Prepare, &[], 0).unwrap().ticket;
    let tb = ask(&b, Action::Prepare, &[], 0).unwrap().ticket;
    assert_eq!(read(), empty);
    ask(&a, Action::Attach, &ta, 1).unwrap();
    let single = read();
    assert_ne!(single, empty, "armed strict lane without a note");
    let boot = std::fs::read_to_string("/proc/sys/kernel/random/boot_id").unwrap();
    let parse = || crate::note::Note::read(&read(), boot.trim(), 7, 1).unwrap();
    assert!(parse().spare("0000:01:00.0", "8086:159b", |_| true));
    ask(&b, Action::Attach, &tb, 2).unwrap();
    assert_ne!(read(), single);
    ask(&a, Action::Close, &ta, 0).unwrap();
    ask(&a, Action::Close, &ta, 0).unwrap();
    assert_eq!(read(), single);
    assert!(ask(&b, Action::Close, &tb, 0).is_err());
    assert_eq!(read(), single);
    ask(&b, Action::Close, &tb, 0).unwrap();
    assert_eq!(read(), empty);
}

#[test]
fn strict_note_refuses_a_bad_record_and_keep() {
    assert!(toml::from_str::<StrictNote>("recovery='keep'\npath='x'\nrun=1").is_err());
    let mut f = Fixture::new();
    let path = f.0.state.join("bad");
    let bad = [1; crate::note::Note::SIZE];
    File::options()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&path)
        .unwrap()
        .write_all(&bad)
        .unwrap();
    f.0.strict_note = Some(StrictNote {
        path: path.clone(),
        run: 7,
        recovery: Strict::Strict,
    });
    let k = Keeper::new(&f.0).unwrap();
    let t = ask(&k, Action::Prepare, &[], 0).unwrap().ticket;
    assert!(ask(&k, Action::Attach, &t, 1).is_err());
    assert_ne!(ask(&k, Action::Prepare, &[], 0).unwrap().ticket, t);
    assert_eq!(std::fs::read(path).unwrap(), bad);
}

#[cfg(feature = "rig")]
#[test]
fn ssh_control_is_loopback_only_and_keeps_the_card_address() {
    let mut fixture = Fixture::new();
    let cfg = &mut fixture.0;
    let card = Ipv4Addr::new(192, 0, 2, 1);
    let addr = SocketAddrV4::new(card, 5507);
    cfg.local = card;
    cfg.storage = addr;
    assert_eq!(cfg.control(), addr);
    cfg.ssh_control = true;
    assert_eq!(
        cfg.control(),
        SocketAddrV4::new(Ipv4Addr::LOCALHOST, addr.port())
    );
    assert_eq!(cfg.local, card);
    assert_eq!(cfg.storage, addr);
}
