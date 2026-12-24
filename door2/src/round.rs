// SPDX-License-Identifier: Apache-2.0
//! Component trial only. The pool runs outside the guests. Its only
//! control channel is the rig's existing authenticated SSH stream.
use crate::{
    card::{Card, Gone, Lane, Local, Real, Region, Slot},
    keeper::Config,
    receiver::{Door, Host, Image, Name, Pool, Row, Segment},
    vote::*,
    wire::Client,
};
use std::{
    fs::{self, File},
    io::{self, Read, Write},
    path::Path,
    process::{Child, Command, Stdio},
};

const LANES: [Lane; 3] = [
    Lane { writer: 1, boot: 7 },
    Lane { writer: 2, boot: 8 },
    Lane { writer: 3, boot: 9 },
];
const DISK: Segment = Segment {
    machine: 1,
    volume: 1,
    index: 0,
    generation: 1,
};
const SAVE: Region = Region {
    machine: 1,
    generation: 3,
    slot: Slot::Saves,
};
const SIZE: usize = 4096;
fn row(bytes: Vec<u8>) -> Row {
    Row {
        segment: DISK,
        offset: 0,
        bytes,
    }
}
fn image(data: Vec<u8>) -> Image {
    Image {
        disk: vec![row(data.clone())],
        state: data,
        held: vec![],
    }
}
fn ping(b: u8) {
    let mut out = io::stdout().lock();
    out.write_all(&[b]).unwrap();
    out.flush().unwrap();
}
fn wait() {
    let mut b = [0];
    io::stdin().read_exact(&mut b).unwrap();
    assert_eq!(b, [1]);
}
fn request(i: usize) -> Request {
    Request {
        machine: 1,
        slot: i,
        destination: LANES[i].writer,
        boot: LANES[i].boot,
        expected_epoch: i as u64 + 1,
        empty: None,
        copy: Source::Save,
    }
}

struct Link<'a>(&'a [u8]);
impl Link<'_> {
    fn call(&self, action: u8, g: &Grant, h: Option<Head>) -> Result<(), Refused> {
        let mut out = io::stdout().lock();
        let o = g.owner();
        out.write_all(&[action, g.prepared, g.accepted]).unwrap();
        for n in [o.machine, o.epoch, o.lane.writer, o.lane.boot] {
            out.write_all(&n.to_le_bytes()).unwrap()
        }
        if let Some(h) = h {
            for n in [h.owner, h.save, h.sent] {
                out.write_all(&n.to_le_bytes()).unwrap()
            }
            out.write_all(&h.digest).unwrap();
            if action == 3 {
                out.write_all(self.0).unwrap();
            }
        }
        out.flush().unwrap();
        wait();
        Ok(())
    }
}
impl Receiver for Link<'_> {
    fn hush(&mut self, g: &Grant) -> Result<(), Refused> {
        self.call(1, g, None)
    }
    fn fence(&mut self, g: &Grant) -> Result<(), Refused> {
        self.call(2, g, None)
    }
    fn restore(&mut self, g: &Grant, s: Source, h: Head) -> Result<(), Refused> {
        assert_eq!(s, Source::Save);
        self.call(3, g, Some(h))
    }
    fn put_disk(&mut self, g: &Grant, h: Head) -> Result<(), Refused> {
        self.call(4, g, Some(h))
    }
    fn start(&mut self, g: &Grant, h: Head) -> Result<(), Refused> {
        self.call(5, g, Some(h))
    }
}

fn guest(old: bool) -> Result<(), Gone> {
    let cfg = Config::from_env()?;
    Real::prepare(&cfg)?;
    let mut remote = Real::connect_from_env()?;
    let mut local = Local::new(1, 3, LANES, &[], &[], SIZE)?;
    let mut data;
    if old {
        data = vec![0; SIZE];
        File::open("/dev/urandom")
            .unwrap()
            .read_exact(&mut data)
            .unwrap();
        remote.write(SAVE, LANES[0], 0, &data)?;
        remote.check_page(SAVE, LANES[0], 0, &data)?;
    } else {
        data = fs::read("/run/door2/saves").unwrap();
        assert_eq!(data.len(), SIZE);
    }
    let initial = image(data.clone()).head(1, 1, 1, 0);
    let book = Book::new(1, 3, LANES.to_vec(), LANES.len(), initial)?;
    if old {
        book.initialize(0, &mut local, LANES[0])?;
        book.initialize(1, &mut remote, LANES[0])?;
    } else {
        book.initialize(2, &mut remote, LANES[2])?;
    }
    ping(6);
    wait();
    let mut link = Link(&data);
    let won = if old {
        claim(
            &book,
            request(0),
            &mut [Some(&mut local), Some(&mut remote), None],
            &mut link,
        )
    } else {
        // The old owner wrote these bytes into this server before its reset.
        let region = Region {
            slot: Slot::Votes,
            ..SAVE
        };
        let bytes = fs::read("/run/door2/votes").unwrap();
        local.write(region, LANES[2], 0, &bytes)?;
        let one = claim(
            &book,
            request(1),
            &mut [None, Some(&mut local), None],
            &mut link,
        );
        assert_eq!(one, Err(Refused::CannotSay));
        ping(7);
        claim(
            &book,
            request(2),
            &mut [None, Some(&mut local), Some(&mut remote)],
            &mut link,
        )
    }
    .unwrap();
    assert_eq!(won.from.owner, if old { 1 } else { 2 });
    let mut client = Client::new(won.grant.owner(), 1, |packet: &[u8]| {
        let mut out = io::stdout().lock();
        out.write_all(&(packet.len() as u32).to_le_bytes())?;
        out.write_all(packet)?;
        out.flush()?;
        wait();
        Ok(())
    });
    let marker = if old { 0x47 } else { 0x93 };
    client.write(row(vec![marker; SIZE])).unwrap();
    Ok(())
}

// The rig's caller is a single stream. While detached it must see silence.
#[derive(Default)]
struct Caller {
    hushed: u64,
    attached: Option<Owner>,
    data: std::rc::Rc<std::cell::RefCell<Vec<u8>>>,
}
impl Host for Caller {
    fn hush(&mut self, o: Owner) -> Result<(), Refused> {
        self.hushed = self.hushed.max(o.epoch);
        Ok(())
    }
    fn drain(&mut self, o: Owner) -> Result<(), Refused> {
        if self.hushed < o.epoch {
            return Err(Refused::CannotSay);
        }
        self.attached = None;
        Ok(())
    }
    fn read(&mut self, _: Source, _: Head) -> Result<Image, Refused> {
        Ok(image(self.data.borrow().clone()))
    }
    fn attach(&mut self, o: Owner) -> Result<(), Refused> {
        self.attached = Some(o);
        if self.hushed <= o.epoch {
            self.hushed = 0
        }
        Ok(())
    }
}
fn server() -> Command {
    let mut c = Command::new("bash");
    c.arg("tests/qemu/server.sh");
    c
}
fn start(n: &str, role: &str, peer: &str) -> Child {
    let mut child=server().args(["ssh",n,&format!("ulimit -l unlimited && DOOR2_CONFIG=/opt/door2/{peer}.toml exec /opt/door2/keeper round {role}")])
        .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap();
    assert_eq!(read::<1>(&mut child), [6]);
    child
}
fn read<const N: usize>(c: &mut Child) -> [u8; N] {
    let mut b = [0; N];
    c.stdout
        .as_mut()
        .unwrap()
        .read_exact(&mut b)
        .expect("guest stream");
    b
}
fn number(c: &mut Child) -> u64 {
    u64::from_le_bytes(read(c))
}
fn go(c: &mut Child) {
    c.stdin.as_mut().unwrap().write_all(&[1]).unwrap()
}
fn open(c: &mut Child, p: &Pool, caller: &mut Caller, old: bool) -> (Grant, Vec<u8>) {
    go(c);
    if !old {
        assert_eq!(read::<1>(c), [7]);
        assert_eq!(p.floor(1).unwrap(), 2);
        eprintln!("control: one vote refused, floor unchanged");
    }
    let mut grant = None;
    let mut chosen = None;
    let state = caller.data.clone();
    let mut gate = Door::new(p, caller);
    // Keep the same Door through all calls, including the final check.

    let mut stages = Vec::new();
    for action in 1..=5 {
        let [got, prepared, accepted] = read(c);
        assert_eq!(action, got);
        let owner = Owner {
            machine: number(c),
            epoch: number(c),
            lane: Lane {
                writer: number(c),
                boot: number(c),
            },
        };
        let g = Grant {
            owner,
            prepared,
            accepted,
        };
        assert_eq!(owner.lane, LANES[if old { 0 } else { 2 }]);
        assert_eq!(owner.epoch, if old { 2 } else { 4 });
        assert_eq!(prepared, if old { 3 } else { 6 });
        if action == 5 {
            assert_eq!(accepted, prepared)
        }
        let mut head = None;
        if action >= 3 {
            head = Some(Head {
                owner: number(c),
                save: number(c),
                sent: number(c),
                digest: read(c),
            });
        }
        stages.push(action);
        match action {
            1 => gate.hush(&g).unwrap(),
            2 => gate.fence(&g).unwrap(),
            3 => {
                let data = read::<SIZE>(c).to_vec();
                if !old {
                    assert!(*state.borrow() == data, "saved bytes changed")
                }
                chosen = Some(data.clone());
                *state.borrow_mut() = data;
                gate.restore(&g, Source::Save, head.unwrap()).unwrap()
            }
            4 => gate.put_disk(&g, head.unwrap()).unwrap(),
            _ => {
                gate.start(&g, head.unwrap()).unwrap();
                grant = Some(g)
            }
        }
        go(c);
    }
    assert!(p.read(DISK, 0, SIZE).unwrap() == chosen.unwrap());
    let len = u32::from_le_bytes(read(c)) as usize;
    assert!(len > SIZE && len < SIZE + 256);
    let mut b = vec![0; len];
    c.stdout.as_mut().unwrap().read_exact(&mut b).unwrap();
    let g = grant.unwrap();
    assert_eq!(caller.attached, Some(g.owner()));
    eprintln!(
        "owner {} opened after actions {:?}, disk agrees",
        g.owner().epoch,
        stages
    );
    (g, b)
}
fn host(dir: &Path, seed: u32) {
    let p = Pool::create(dir, SIZE as u64, 1).unwrap();
    p.assign(DISK).unwrap();
    let mut old = start("64", "old", "65");
    let mut new = start("65", "next", "66");
    let mut caller = Caller::default();
    let (g, b) = open(&mut old, &p, &mut caller, true);
    let s = p.session(&g).unwrap();
    let mut sink = |_: Name, _: &[u8]| panic!("unexpected frame");
    s.accept(&b, &mut sink).unwrap();
    assert_eq!(p.read(DISK, 0, SIZE).unwrap(), vec![0x47; SIZE]);
    std::thread::sleep(std::time::Duration::from_millis(u64::from(seed % 901)));
    assert!(
        server()
            .args(["faults", "64"])
            .stdout(Stdio::null())
            .status()
            .unwrap()
            .success()
    );
    assert!(
        server()
            .args(["down", "64", "--hard"])
            .stdout(Stdio::null())
            .status()
            .unwrap()
            .success()
    );
    assert!(!old.wait().unwrap().success());
    eprintln!("old stream ended on planted hard reset");
    let (next, packet) = open(&mut new, &p, &mut caller, false);
    let live = p.session(&next).unwrap();
    live.accept(&packet, &mut sink).unwrap();
    assert_eq!(s.accept(&b, &mut sink), Err(crate::wire::Error::Stale));
    assert!(p.session(&g).is_err());
    assert_eq!(p.read(DISK, 0, SIZE).unwrap(), vec![0x93; SIZE]);
    go(&mut new);
    assert!(new.wait().unwrap().success());
    eprintln!(
        "both live writes landed, old wire replay and old session refused, replacement bytes intact"
    );
}
pub fn run() -> Result<(), Gone> {
    let mut args = std::env::args().skip(2);
    match args.next().as_deref() {
        Some("check") => Ok(()),
        Some("old") => guest(true),
        Some("next") => guest(false),
        Some("host") => {
            let dir = args.next().ok_or(Gone::Configuration)?;
            let seed = args
                .next()
                .ok_or(Gone::Configuration)?
                .trim()
                .parse()
                .map_err(|_| Gone::Configuration)?;
            host(Path::new(&dir), seed);
            Ok(())
        }
        _ => Err(Gone::Configuration),
    }
}
