//! How fast this program works. Most calls do all at once. What is looked at once a day though nothing has changed has the
//! whole day (watch.rs), so there it works in small pieces behind all others, and rests after each one.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::{Duration, Instant};

use sha2::{Digest, Sha256};

static SLOW: AtomicBool = AtomicBool::new(false);
/// How many bytes are read or hashed in one piece.
pub const PIECE: usize = 4 << 20;
/// A piece takes this server for a sixth of the time at most, however slow it is.
const REST: u32 = 5;
/// All rests together, so that one part of the look comes to its end before the next look is missed.
const LONGEST: Duration = Duration::from_secs(60);

static RESTED: AtomicU64 = AtomicU64::new(0);

/// From now on this program works that way.
pub fn slowly() {
    SLOW.store(true, Ordering::Relaxed);
}

pub fn is_slow() -> bool {
    SLOW.load(Ordering::Relaxed)
}

/// Does one piece of the work, and rests after it if there is time.
pub fn piece<T>(work: impl FnOnce() -> T) -> T {
    let began = Instant::now();
    let done = work();
    if is_slow() {
        let rest = rest(began.elapsed(), Duration::from_micros(RESTED.load(Ordering::Relaxed)));
        RESTED.fetch_add(rest.as_micros() as u64, Ordering::Relaxed);
        thread::sleep(rest);
    }
    done
}

fn rest(took: Duration, before: Duration) -> Duration {
    (took * REST).min(LONGEST.saturating_sub(before))
}

pub fn sha256(bytes: &[u8]) -> String {
    let mut hash = Sha256::new();
    bytes.chunks(PIECE).for_each(|part| piece(|| hash.update(part)));
    hex(hash)
}

pub fn hex(hash: Sha256) -> String {
    hash.finalize().iter().map(|byte| format!("{byte:02x}")).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_hash_in_pieces_is_the_same_one() {
        let long: Vec<u8> = (0..2 * PIECE + 7).map(|at| at as u8).collect();
        let whole: String = Sha256::digest(&long).iter().map(|byte| format!("{byte:02x}")).collect();
        assert_eq!(sha256(&long), whole);
        assert_eq!(sha256(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    }

    #[test]
    fn a_rest_is_longer_than_the_piece_and_has_an_end() {
        assert_eq!(rest(Duration::from_millis(10), Duration::ZERO), Duration::from_millis(50));
        assert_eq!(rest(Duration::from_secs(60), Duration::ZERO), LONGEST);
        assert_eq!(rest(Duration::from_secs(1), LONGEST - Duration::from_secs(2)), Duration::from_secs(2));
        assert_eq!(rest(Duration::from_secs(1), LONGEST), Duration::ZERO);
    }
}
