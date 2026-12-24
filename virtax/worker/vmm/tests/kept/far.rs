//! The far end of the machine's connection: it sends as the machine sends,
//! and checks each frame by its number and its sum.

use std::collections::BTreeMap;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const LOAD: u32 = 0;
const CHECK: u32 = 1;
const CHECKED: u32 = 2;
const STATUS: u32 = 4;
const BODY: usize = 8192;

/// What the machine last said of itself, by name.
#[derive(Clone, Default)]
pub struct Says(BTreeMap<String, String>);

impl Says {
    fn read(line: &[u8]) -> Self {
        let line = String::from_utf8_lossy(line);
        let words = line.split(' ').filter_map(|word| word.split_once('='));
        Self(
            words
                .map(|(name, is)| (name.to_owned(), is.to_owned()))
                .collect(),
        )
    }

    pub fn text(&self, name: &str) -> &str {
        self.0.get(name).map_or("", String::as_str)
    }

    pub fn number(&self, name: &str) -> u64 {
        self.text(name).parse().unwrap_or(0)
    }
}

#[derive(Default)]
pub struct Seen {
    pub connections: AtomicU64,
    pub frames: AtomicU64,
    pub wrong: AtomicU64,
    /// When the last of the frames came.
    pub last: Mutex<Option<Instant>>,
    pub says: Mutex<Says>,
    pub checked: Mutex<Option<Says>>,
    check: AtomicU64,
    /// The newest connection, and how many frames were given to it.
    given: Mutex<(u64, u64)>,
    /// How many connections before the machine's own were cut off by its
    /// restarts, which is no fault of theirs.
    pub cut_off: AtomicU64,
}

impl Seen {
    pub fn says(&self) -> Says {
        self.says.lock().unwrap().clone()
    }

    /// How many frames the machine can have received by now. A word of it that
    /// tells of more was not said before now.
    pub fn given(&self) -> u64 {
        self.given.lock().unwrap().1 + 1
    }

    /// Asks the machine to read everything it has again.
    pub fn ask(&self) {
        *self.checked.lock().unwrap() = None;
        self.check.fetch_add(1, Ordering::Release);
    }
}

fn mix(mut x: u64) -> u64 {
    x = (x ^ (x >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
    x ^ (x >> 31)
}

fn sum(body: &[u8], salt: u64) -> u64 {
    let mut hash = mix(salt ^ body.len() as u64);
    let (words, rest) = body.as_chunks::<8>();
    for word in words {
        hash = mix(hash ^ u64::from_le_bytes(*word));
    }
    rest.iter()
        .fold(hash, |hash, byte| mix(hash ^ u64::from(*byte)))
}

fn receive(mut from: TcpStream, seen: &Seen, _: u64) -> std::io::Result<()> {
    let mut body = [0; BODY];
    for wanted in 0u64.. {
        let mut head = [0; 24];
        from.read_exact(&mut head)?;
        let word = |at: usize| u64::from_le_bytes(head[at..at + 8].try_into().unwrap());
        let (number, bytes, kind) = (word(0), word(8) & 0xffff_ffff, (word(8) >> 32) as u32);
        let body = body
            .get_mut(..usize::try_from(bytes).unwrap())
            .ok_or_else(|| std::io::Error::other("a frame that is too long"))?;
        from.read_exact(body)?;
        if number != wanted || word(16) != sum(body, number ^ u64::from(kind)) {
            return Err(std::io::Error::other(format!(
                "frame {number} came for {wanted}"
            )));
        }
        seen.frames.fetch_add(1, Ordering::Relaxed);
        *seen.last.lock().unwrap() = Some(Instant::now());
        match kind {
            STATUS => *seen.says.lock().unwrap() = Says::read(body),
            CHECKED => *seen.checked.lock().unwrap() = Some(Says::read(body)),
            _ => {}
        }
    }
    Ok(())
}

fn send(mut to: TcpStream, seen: &Seen, connection: u64) -> std::io::Result<()> {
    let mut asked = 0;
    for number in 0u64.. {
        let check = seen.check.load(Ordering::Acquire) > asked;
        let (kind, body) = if check {
            asked += 1;
            (CHECK, Vec::new())
        } else {
            let pick = mix(number);
            let length = 16 + usize::try_from(pick % 8000).unwrap();
            (LOAD, vec![pick.to_le_bytes()[0]; length])
        };
        let mut frame = number.to_le_bytes().to_vec();
        frame.extend_from_slice(&u32::try_from(body.len()).unwrap().to_le_bytes());
        frame.extend_from_slice(&kind.to_le_bytes());
        frame.extend_from_slice(&sum(&body, number ^ u64::from(kind)).to_le_bytes());
        frame.extend_from_slice(&body);
        to.write_all(&frame)?;
        let mut given = seen.given.lock().unwrap();
        if given.0 <= connection {
            *given = (connection, number + 1);
        }
        drop(given);
        if number % 16 == 15 {
            std::thread::sleep(Duration::from_micros(500));
        }
    }
    Ok(())
}

/// Listens at `address` for one machine, and says at which port.
pub fn listen(address: &str) -> (u16, Arc<Seen>) {
    let door = TcpListener::bind((address, 0)).expect("the far end's address is this computer's");
    let port = door.local_addr().unwrap().port();
    let seen = Arc::new(Seen::default());
    let taken = seen.clone();
    std::thread::spawn(move || {
        while let Ok((stream, _)) = door.accept() {
            let before = taken.connections.fetch_add(1, Ordering::Relaxed);
            for way in [receive, send] {
                let (stream, seen) = (stream.try_clone().unwrap(), taken.clone());
                std::thread::spawn(move || {
                    if let Err(error) = way(stream, &seen, before) {
                        println!("far: {error}");
                        if before >= seen.cut_off.load(Ordering::Relaxed) {
                            seen.wrong.fetch_add(1, Ordering::Relaxed);
                        }
                    }
                });
            }
        }
    });
    (port, seen)
}
