//! vhost-user's inflight I/O tracking for split rings: a region of memory
//! the vmm keeps for as long as the machine runs, in which the storage
//! server marks each request it takes in flight and clears it once its
//! answer is in the used ring. A session that joins with the region does
//! again exactly what is marked in flight, in the order it was taken.
//!
//! Each queue has a region of its own, one after the other, each aligned to
//! 64 bytes: a header (features: u64, version: u16, desc_num: u16,
//! last_batch_head: u16, used_idx: u16) and `desc_num` entries of 16 bytes
//! (inflight: u8, padding: [u8; 5], next: u16, counter: u64).

use std::collections::BTreeSet;
use std::fs::{self, File};
use std::io::Write as _;
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::unix::fs::MetadataExt;
use std::os::unix::fs::OpenOptionsExt as _;
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicU16, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use vhost::vhost_user::message::VhostUserInflight;

use super::Owed;
use super::queue::locked;

const HEADER: usize = 16;
const ENTRY: usize = 16;
const ALIGN: usize = 64;
const VERSION: u16 = 1;

/// The bytes one queue's region takes.
fn queue_bytes(size: u16) -> usize {
    (HEADER + ENTRY * usize::from(size)).next_multiple_of(ALIGN)
}

/// Why a region given is not taken.
#[derive(Debug, thiserror::Error)]
pub enum Refused {
    #[error("{0} queues of {1} descriptors cannot be tracked")]
    Shape(u16, u16),
    #[error("the region's size {given} is not the {wanted} bytes its queues take")]
    Size { given: u64, wanted: u64 },
    #[error("the region starts {0} bytes into its file; only a region at its start is taken")]
    Offset(u64),
    #[error("queue {queue}'s region is of version {version}, not {VERSION}")]
    Version { queue: u16, version: u16 },
    #[error("queue {queue}'s region tracks {given} descriptors, not {wanted}")]
    Descriptors { queue: u16, given: u16, wanted: u16 },
    #[error(
        "the region's file can still be shrunk (it has no shrink seal): a vmm could take it from under the storage server"
    )]
    Unsealed,
    #[error("this is not the disk's kept request table")]
    Foreign,
    #[error("the region cannot be made or mapped: {0}")]
    Io(#[from] std::io::Error),
}

/// A new region for `queues` queues of `size` descriptors: a memfd of the
/// size they take, all zeroes, as the vmm asks with GET_INFLIGHT_FD.
pub fn make(queues: u16, size: u16, most: u16) -> Result<(VhostUserInflight, File), Refused> {
    if queues == 0 || queues > most || size == 0 || !size.is_power_of_two() {
        return Err(Refused::Shape(queues, size));
    }
    let bytes = usize::from(queues) * queue_bytes(size);
    // SAFETY: memfd_create takes a nul-terminated name and flags and returns a new descriptor.
    let fd = unsafe {
        libc::memfd_create(
            c"virtax-inflight".as_ptr(),
            libc::MFD_CLOEXEC | libc::MFD_ALLOW_SEALING,
        )
    };
    if fd < 0 {
        return Err(std::io::Error::last_os_error().into());
    }
    // SAFETY: the descriptor was just created and nothing else owns it.
    let file = unsafe { File::from_raw_fd(fd) };
    file.set_len(bytes as u64)?;
    // Sealed as it is: no one can grow it, shrink it from under a mapping
    // of it, or take the seals off.
    // SAFETY: fcntl on a descriptor this function owns, with an integer argument.
    let sealed = unsafe {
        libc::fcntl(
            file.as_raw_fd(),
            libc::F_ADD_SEALS,
            libc::F_SEAL_GROW | libc::F_SEAL_SHRINK | libc::F_SEAL_SEAL,
        )
    };
    if sealed < 0 {
        return Err(std::io::Error::last_os_error().into());
    }
    Ok((
        VhostUserInflight {
            mmap_size: bytes as u64,
            mmap_offset: 0,
            num_queues: queues,
            queue_size: size,
        },
        file,
    ))
}

/// A new table in `dir`, a disk's folder, in place of the one there: an inode
/// of its own, so that a ring that still has the one before harms nothing.
pub fn create(
    dir: &Path,
    queues: u16,
    size: u16,
    most: u16,
) -> Result<(VhostUserInflight, File), Refused> {
    if queues == 0 || queues > most || !size.is_power_of_two() || size > super::QUEUE_SIZE {
        return Err(Refused::Shape(queues, size));
    }
    if !dir.exists() {
        fs::create_dir(dir)?;
        File::open(dir.parent().ok_or(Refused::Foreign)?)?.sync_all()?;
    }
    let aside = dir.join("inflight.next");
    match fs::remove_file(&aside) {
        Err(error) if error.kind() != std::io::ErrorKind::NotFound => return Err(error.into()),
        _ => {}
    }
    let mut file = File::options()
        .read(true)
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&aside)?;
    let stride = queue_bytes(size);
    let mut row = vec![0; stride];
    row[8..10].copy_from_slice(&VERSION.to_le_bytes());
    row[10..12].copy_from_slice(&size.to_le_bytes());
    for _ in 0..queues {
        file.write_all(&row)?;
    }
    file.sync_all()?;
    fs::rename(&aside, dir.join("inflight"))?;
    File::open(dir)?.sync_all()?;
    let bytes = u64::from(queues) * stride as u64;
    Ok((VhostUserInflight::new(bytes, 0, queues, size), file))
}

/// A region taken for a session: mapped while the session holds it.
pub struct Region {
    base: *mut u8,
    bytes: usize,
    queues: u16,
    size: u16,
    /// The file's device and inode: a SET of the region already held is
    /// taken as nothing.
    identity: (u64, u64),
    _file: File,
    left: Option<Left>,
}

/// The requests that were open in a kept table when it was taken, and are not
/// answered yet. No new table takes its place before they are: another crash
/// has to find them.
struct Left {
    heads: Mutex<BTreeSet<(u16, u16)>>,
    done: AtomicBool,
    owed: Arc<Mutex<Owed>>,
}

// SAFETY: the mapping is shared memory the region owns until dropped; every
// access to it goes through atomics.
unsafe impl Send for Region {}
// SAFETY: as above.
unsafe impl Sync for Region {}

impl Drop for Region {
    fn drop(&mut self) {
        // SAFETY: base and bytes are those mmap returned.
        unsafe { libc::munmap(self.base.cast(), self.bytes) };
    }
}

/// The identity of a file: its device and inode.
pub fn identity(file: &File) -> std::io::Result<(u64, u64)> {
    let metadata = file.metadata()?;
    Ok((metadata.dev(), metadata.ino()))
}

impl Region {
    /// Takes the region the vmm gives with SET_INFLIGHT_FD: one whose queues
    /// are of version 0 (never used) is made version 1 and cleared; one of
    /// version 1 is taken as it is, its descriptors as many as `size` says.
    pub fn take(given: &VhostUserInflight, file: File, most: u16) -> Result<Self, Refused> {
        Self::take_for(given, file, most, None)
    }

    pub fn take_for(
        given: &VhostUserInflight,
        file: File,
        most: u16,
        kept: Option<&super::Table>,
    ) -> Result<Self, Refused> {
        let (queues, size) = (given.num_queues, given.queue_size);
        if queues == 0 || queues > most || size == 0 || !size.is_power_of_two() {
            return Err(Refused::Shape(queues, size));
        }
        if given.mmap_offset != 0 {
            return Err(Refused::Offset(given.mmap_offset));
        }
        let bytes = usize::from(queues) * queue_bytes(size);
        if given.mmap_size != bytes as u64 || file.metadata()?.len() < bytes as u64 {
            return Err(Refused::Size {
                given: given.mmap_size,
                wanted: bytes as u64,
            });
        }
        let identity = identity(&file)?;
        if let Some(table) = kept {
            let expected = fs::symlink_metadata(table.dir.join("inflight"))?;
            if !expected.is_file()
                || expected.len() != bytes as u64
                || identity != (expected.dev(), expected.ino())
            {
                return Err(Refused::Foreign);
            }
        } else {
            // SAFETY: fcntl on the supplied file, asking its seals.
            let seals = unsafe { libc::fcntl(file.as_raw_fd(), libc::F_GET_SEALS) };
            if seals < 0 || seals & libc::F_SEAL_SHRINK == 0 {
                return Err(Refused::Unsealed);
            }
        }
        // SAFETY: a shared mapping of `bytes` of a file at least that long, kept until drop.
        let base = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                bytes,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                file.as_raw_fd(),
                0,
            )
        };
        if base == libc::MAP_FAILED {
            return Err(std::io::Error::last_os_error().into());
        }
        let mut region = Self {
            base: base.cast(),
            bytes,
            queues,
            size,
            identity,
            _file: file,
            left: None,
        };
        for queue in 0..queues {
            let at = region.queue_at(queue);
            match at.version().load(Ordering::Acquire) {
                0 if kept.is_none() => at.clear(size),
                VERSION => {
                    let given = at.desc_num().load(Ordering::Acquire);
                    if given != size {
                        return Err(Refused::Descriptors {
                            queue,
                            given,
                            wanted: size,
                        });
                    }
                }
                version => return Err(Refused::Version { queue, version }),
            }
        }
        if let Some(table) = kept
            && let mut owed = locked(&table.owed)
            && *owed != Owed::Nothing
        {
            let heads: BTreeSet<_> = (0..queues)
                .flat_map(|queue| (0..size).map(move |head| (queue, head)))
                .filter(|(queue, head)| region.marks(*queue, *head))
                .collect();
            if heads.is_empty() {
                *owed = Owed::Nothing;
            } else {
                *owed = Owed::Open;
                region.left = Some(Left {
                    heads: Mutex::new(heads),
                    done: AtomicBool::new(false),
                    owed: table.owed.clone(),
                });
            }
        }
        Ok(region)
    }

    fn marks(&self, queue: u16, head: u16) -> bool {
        self.queue_at(queue).inflight(head).load(Ordering::Acquire) != 0
    }

    /// Request `head` of `queue` is in the used ring.
    fn answered(&self, queue: u16, head: u16) {
        if let Some(left) = &self.left
            && !left.done.load(Ordering::Relaxed)
        {
            let mut heads = locked(&left.heads);
            if heads.remove(&(queue, head)) && heads.is_empty() {
                *locked(&left.owed) = Owed::Nothing;
                left.done.store(true, Ordering::Relaxed);
            }
        }
    }

    /// What it was given as.
    #[cfg(test)]
    pub fn given(&self) -> VhostUserInflight {
        VhostUserInflight::new(self.bytes as u64, 0, self.queues, self.size)
    }

    pub fn matches(&self, given: &VhostUserInflight, file: &File) -> bool {
        given.num_queues == self.queues
            && given.queue_size == self.size
            && given.mmap_size == self.bytes as u64
            && given.mmap_offset == 0
            && identity(file).is_ok_and(|id| id == self.identity)
    }

    fn queue_at(&self, queue: u16) -> QueueAt {
        let offset = usize::from(queue) * queue_bytes(self.size);
        QueueAt {
            // SAFETY: the offset lies within the mapping: queue < self.queues.
            base: unsafe { self.base.add(offset) },
        }
    }

    /// The queues with requests marked in flight.
    pub fn left_open(&self) -> impl Iterator<Item = usize> {
        (0..self.queues)
            .filter(|queue| (0..self.size).any(|head| self.marks(*queue, head)))
            .map(usize::from)
    }

    /// The last turn of the disk that a request marked in flight was taken in.
    pub fn last_taken(&self) -> u64 {
        (0..self.queues)
            .flat_map(|queue| (0..self.size).map(move |head| (queue, head)))
            .filter(|(queue, head)| self.marks(*queue, *head))
            .map(|(queue, head)| self.queue_at(queue).counter(head).load(Ordering::Acquire))
            .max()
            .unwrap_or(0)
    }

    /// Queue `index`'s part of the region, for a ring of `size` descriptors:
    /// none when the region does not track such a ring.
    pub fn queue(self: &Arc<Self>, index: usize, size: u16) -> Option<Tracked> {
        let queue = u16::try_from(index).ok()?;
        if queue >= self.queues || !size.is_power_of_two() || size > self.size {
            return None;
        }
        let at = self.queue_at(queue);
        if (size..self.size).any(|head| self.marks(queue, head)) {
            return None;
        }
        Some(Tracked {
            region: Arc::clone(self),
            queue,
            at,
            size,
        })
    }
}

#[derive(Clone, Copy)]
struct QueueAt {
    base: *mut u8,
}

// SAFETY: a pointer into the region's mapping, which a Tracked keeps alive.
unsafe impl Send for QueueAt {}
// SAFETY: as above.
unsafe impl Sync for QueueAt {}

impl QueueAt {
    fn u16_at(&self, offset: usize) -> &AtomicU16 {
        // SAFETY: the offset is within the queue's region and two-byte aligned, as the region is
        // 64-byte aligned and every u16 field sits at an even offset.
        unsafe { &*self.base.add(offset).cast::<AtomicU16>() }
    }

    fn version(&self) -> &AtomicU16 {
        self.u16_at(8)
    }

    fn desc_num(&self) -> &AtomicU16 {
        self.u16_at(10)
    }

    fn last_batch_head(&self) -> &AtomicU16 {
        self.u16_at(12)
    }

    fn used_idx(&self) -> &AtomicU16 {
        self.u16_at(14)
    }

    fn inflight(&self, head: u16) -> &AtomicU8 {
        // SAFETY: head < desc_num, checked by every caller through Tracked; the entry lies within
        // the queue's region.
        unsafe {
            &*self
                .base
                .add(HEADER + ENTRY * usize::from(head))
                .cast::<AtomicU8>()
        }
    }

    fn counter(&self, head: u16) -> &AtomicU64 {
        // SAFETY: as for inflight; the counter sits at byte 8 of an entry that starts at a
        // multiple of 16 from a 64-byte aligned base, so it is eight-byte aligned.
        unsafe {
            &*self
                .base
                .add(HEADER + ENTRY * usize::from(head) + 8)
                .cast::<AtomicU64>()
        }
    }

    fn clear(&self, size: u16) {
        for head in 0..size {
            self.counter(head).store(0, Ordering::Relaxed);
            self.inflight(head).store(0, Ordering::Relaxed);
        }
        self.last_batch_head().store(0, Ordering::Relaxed);
        self.used_idx().store(0, Ordering::Relaxed);
        self.desc_num().store(size, Ordering::Relaxed);
        self.version().store(VERSION, Ordering::Release);
    }
}

/// One queue's part of a region a session holds.
pub struct Tracked {
    /// Keeps the region mapped while the ring uses it.
    region: Arc<Region>,
    queue: u16,
    at: QueueAt,
    size: u16,
}

/// What a ring's region says, as the ring is enabled: the heads marked in
/// flight, in the order they were taken, and where the ring's next request
/// to take is.
#[derive(Debug, PartialEq, Eq)]
pub struct Recovered {
    pub heads: Vec<u16>,
    pub next_avail: u16,
    /// The counter the next request taken is marked with.
    pub counter: u64,
}

impl Tracked {
    /// Reads the region against the ring's used index in the machine's
    /// memory: an answer whose clearing was cut (the used index moved, the
    /// region's not) is cleared, and what is still marked in flight is to be
    /// taken again, in the order of its counter.
    pub fn recover(&self, ring_used: u16) -> Recovered {
        let at = self.at;
        if at.used_idx().load(Ordering::Acquire) != ring_used {
            let head = at.last_batch_head().load(Ordering::Acquire);
            if head < self.size {
                at.inflight(head).store(0, Ordering::Release);
                self.region.answered(self.queue, head);
            }
            at.used_idx().store(ring_used, Ordering::Release);
        }
        let mut marked: Vec<(u64, u16)> = (0..self.size)
            .filter(|head| at.inflight(*head).load(Ordering::Acquire) == 1)
            .map(|head| (at.counter(head).load(Ordering::Acquire), head))
            .collect();
        marked.sort_unstable();
        let counter = marked.last().map_or(1, |(counter, _)| counter + 1);
        let heads: Vec<u16> = marked.into_iter().map(|(_, head)| head).collect();
        Recovered {
            next_avail: ring_used.wrapping_add(heads.len() as u16),
            heads,
            counter,
        }
    }

    /// Marks `head` in flight, taken as the `counter`th.
    pub fn taken(&self, head: u16, counter: u64) {
        if head >= self.size {
            return;
        }
        self.at.counter(head).store(counter, Ordering::Relaxed);
        self.at.inflight(head).store(1, Ordering::Release);
    }

    /// As which of the disk's requests `head` was taken.
    pub fn when(&self, head: u16) -> u64 {
        match head < self.size {
            true => self.at.counter(head).load(Ordering::Acquire),
            false => u64::MAX,
        }
    }

    /// Before `head`'s answer goes into the used ring.
    pub fn answering(&self, head: u16) {
        self.at.last_batch_head().store(head, Ordering::Release);
    }

    /// Once `head`'s answer is in the used ring, whose index is now `used`.
    pub fn answered(&self, head: u16, used: u16) {
        if head < self.size {
            self.at.inflight(head).store(0, Ordering::Release);
        }
        self.at.used_idx().store(used, Ordering::Release);
        self.region.answered(self.queue, head);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mixed_queue_sizes_recover_an_out_of_order_completion() {
        let (region, ..) = region(2, 256);
        let wide = region.queue(0, 256).unwrap();
        let narrow = region.queue(1, 128).expect("smaller queue covered");
        assert!(region.queue(2, 128).is_none());
        assert!(region.queue(1, 512).is_none());
        for i in 0..128 {
            narrow.taken(i, u64::from(i));
            wide.taken(255 - i, u64::from(i));
        }
        for i in (0..64).rev() {
            narrow.answering(2 * i + 1);
            narrow.answered(2 * i + 1, 64 - i);
        }
        // Using only used.idx as the next head would skip open head 0
        // and repeat already answered head 127.
        let recovered = narrow.recover(64);
        assert_eq!(recovered.heads, (0..128).step_by(2).collect::<Vec<_>>());
        assert_eq!(recovered.next_avail, 128);
        assert_ne!(recovered.next_avail, 64);
        assert_eq!(wide.recover(0).heads.len(), 128);
    }

    #[test]
    fn only_the_kept_inode_can_resume_a_protected_disk() {
        let root = tempfile::tempdir().unwrap();
        let dir = root.path().join("volume");
        let (given, file) = create(&dir, 2, 256, 2).unwrap();
        let table = super::super::Table {
            dir: dir.clone(),
            owed: Arc::new(Mutex::new(Owed::Nothing)),
        };
        let region = Arc::new(Region::take_for(&given, file, 2, Some(&table)).unwrap());
        let queue = region.queue(1, 128).unwrap();
        queue.taken(5, 1);
        queue.taken(6, 2);
        queue.answering(6);
        drop(queue);
        drop(region);
        let reopened = File::options()
            .read(true)
            .write(true)
            .open(dir.join("inflight"))
            .unwrap();
        let again = Arc::new(Region::take_for(&given, reopened, 2, Some(&table)).unwrap());
        assert_eq!(again.queue(1, 128).unwrap().recover(1).heads, [5]);
        let (_, other) = make(2, 256, 2).unwrap();
        assert!(matches!(
            Region::take_for(&given, other, 2, Some(&table)),
            Err(Refused::Foreign)
        ));
        let (_, other) = create(&root.path().join("other"), 2, 256, 2).unwrap();
        assert!(matches!(
            Region::take_for(&given, other, 2, Some(&table)),
            Err(Refused::Foreign)
        ));
    }

    fn region(queues: u16, size: u16) -> (Arc<Region>, VhostUserInflight, File) {
        let (given, file) = make(queues, size, 4).unwrap();
        let kept = file.try_clone().unwrap();
        (
            Arc::new(Region::take(&given, file, 4).unwrap()),
            given,
            kept,
        )
    }

    #[test]
    fn what_is_marked_in_flight_is_recovered_in_the_order_it_was_taken() {
        let (region, given, kept) = region(2, 16);
        let ring = region.queue(1, 16).unwrap();
        for (counter, head) in [(1, 9), (2, 3), (3, 12)] {
            ring.taken(head, counter);
        }
        ring.answering(3);
        ring.answered(3, 1);
        drop(ring);
        drop(region);
        let again = Arc::new(Region::take(&given, kept, 4).unwrap());
        let recovered = again.queue(1, 16).unwrap().recover(1);
        assert_eq!(
            recovered,
            Recovered {
                heads: vec![9, 12],
                next_avail: 3,
                counter: 4,
            }
        );
        assert!(again.queue(0, 16).unwrap().recover(0).heads.is_empty());
    }

    #[test]
    fn an_answer_whose_clearing_was_cut_is_not_taken_again() {
        let (region, ..) = region(1, 16);
        let ring = region.queue(0, 16).unwrap();
        ring.taken(5, 1);
        ring.taken(6, 2);
        ring.answering(6);
        let recovered = ring.recover(1);
        assert_eq!(recovered.heads, vec![5], "6 is in the used ring already");
        assert_eq!(recovered.next_avail, 2);
    }

    #[test]
    fn an_answer_cut_before_the_used_ring_is_taken_again() {
        let (region, ..) = region(1, 16);
        let ring = region.queue(0, 16).unwrap();
        ring.taken(5, 1);
        ring.answering(5);
        assert_eq!(ring.recover(0).heads, vec![5]);
    }

    #[test]
    fn a_region_of_another_shape_or_version_is_refused() {
        assert!(matches!(make(0, 16, 4), Err(Refused::Shape(0, 16))));
        assert!(matches!(make(1, 12, 4), Err(Refused::Shape(1, 12))));
        let (given, file) = make(1, 16, 4).unwrap();
        let wrong = VhostUserInflight {
            queue_size: 32,
            ..given
        };
        assert!(Region::take(&wrong, file.try_clone().unwrap(), 4).is_err());
        let held = Region::take(&given, file.try_clone().unwrap(), 4).unwrap();
        held.queue_at(0).version().store(7, Ordering::Release);
        assert!(matches!(
            Region::take(&given, file, 4),
            Err(Refused::Version {
                queue: 0,
                version: 7
            })
        ));
    }

    #[test]
    fn a_region_whose_file_could_be_shrunk_is_refused() {
        let (given, made) = make(1, 16, 4).unwrap();
        // SAFETY: memfd_create takes a nul-terminated name and flags and returns a new descriptor.
        let fd = unsafe { libc::memfd_create(c"virtax-unsealed".as_ptr(), libc::MFD_CLOEXEC) };
        assert!(fd >= 0);
        // SAFETY: the descriptor was just created and nothing else owns it.
        let unsealed = unsafe { File::from_raw_fd(fd) };
        unsealed.set_len(given.mmap_size).unwrap();
        assert!(matches!(
            Region::take(&given, unsealed, 4),
            Err(Refused::Unsealed)
        ));
        assert!(made.set_len(0).is_err(), "the region made cannot be shrunk");
        assert!(Region::take(&given, made, 4).is_ok());
    }
}
