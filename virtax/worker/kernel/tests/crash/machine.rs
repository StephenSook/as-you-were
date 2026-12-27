use std::fs::File;
use std::os::fd::{AsRawFd, FromRawFd};
use std::sync::atomic::{AtomicU64, Ordering};

use virtax_host_module::{
    Control, Incoming, Memory, MemoryLayerName, MemoryName, PAGE, RegionName, Storage,
};
use virtax_machine::Bytes;

pub(crate) fn layer(name: &str) -> MemoryLayerName {
    MemoryLayerName::try_from(name).expect("a layer's name")
}

/// What page `index` has once it was written the `time`th time, of the
/// machine or layer `of`: every byte of it depends on all three, so that no
/// page passes for another.
pub(crate) fn bytes(of: &str, index: u64, time: u64) -> Vec<u8> {
    let mut state = of.bytes().fold(
        0xcbf2_9ce4_8422_2325_u64 ^ index.rotate_left(17) ^ time.rotate_left(43),
        |hash, byte| (hash ^ u64::from(byte)).wrapping_mul(0x0100_0000_01b3),
    );
    let mut page = Vec::with_capacity(PAGE as usize);
    while page.len() < PAGE as usize {
        state = state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut mixed = (state ^ (state >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        mixed = (mixed ^ (mixed >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        page.extend((mixed ^ (mixed >> 31)).to_le_bytes());
    }
    page
}

/// A machine's memory, taken and mapped as a vmm has it.
pub(crate) struct Machine {
    pub(crate) region: RegionName,
    pages: u64,
    memory: Memory,
    at: *mut u8,
}

/// The layer `name` of `pages` pages, handed in up to page `given`.
pub(crate) fn handed_in(control: &Control, name: &str, pages: u64, given: u64) -> Incoming {
    control
        .receive(&layer(name), Bytes(pages * PAGE))
        .expect("the module answers")
        .expect("the layer is new");
    let incoming = Storage::open()
        .expect("the host module is loaded")
        .incoming(&layer(name))
        .expect("the layer takes pages")
        .expect("the layer is there");
    for index in 0..given {
        incoming
            .write(index * PAGE, &bytes(name, index, 1))
            .expect("the layer takes the page");
    }
    incoming
}

pub(crate) fn memory(name: &str) -> MemoryName {
    MemoryName::try_from(name).expect("a memory's name")
}

// SAFETY: it owns its mapping, and what threads share of it they reach through atomics or by pages that one of them writes.
unsafe impl Send for Machine {}
// SAFETY: as above.
unsafe impl Sync for Machine {}

impl Machine {
    /// A machine of `pages` pages over the layers `over`, its own layer named
    /// `NAME-own` and its memory `NAME`.
    pub(crate) fn made(
        control: &Control,
        name: &str,
        pages: u64,
        over: &[MemoryLayerName],
    ) -> Self {
        let region = control
            .create(Bytes(pages * PAGE), over, &layer(&format!("{name}-own")))
            .expect("the module answers")
            .expect("the region is made");
        control
            .map(&region.name, &memory(name), Bytes(0))
            .expect("the module answers")
            .expect("the region is mapped");
        Self::of(name, region.name, pages)
    }

    /// The machine as the kernel before the crash had it: a region of the same
    /// size and own layer in a memory of that name.
    pub(crate) fn found(control: &Control, name: &str, own: &str, pages: u64) -> Self {
        let regions = control
            .regions()
            .expect("the module answers")
            .expect("the module lists its regions");
        let region = regions
            .iter()
            .find(|region| region.memory.as_ref() == Some(&memory(name)))
            .unwrap_or_else(|| panic!("no region is in the memory {name}: {regions:?}"));
        assert_eq!(region.own, layer(own));
        assert_eq!(region.size, Bytes(pages * PAGE));
        Self::of(name, region.region.clone(), pages)
    }

    pub(crate) fn of(name: &str, region: RegionName, pages: u64) -> Self {
        let memory = Memory::take(&memory(name))
            .expect("the module answers")
            .expect("the memory is there");
        // SAFETY: a shared mapping of the memory's descriptor, which this keeps open.
        let at = unsafe {
            libc::mmap(
                std::ptr::null_mut(),
                (pages * PAGE) as usize,
                libc::PROT_READ | libc::PROT_WRITE,
                libc::MAP_SHARED,
                memory.file().as_raw_fd(),
                0,
            )
        };
        assert_ne!(at, libc::MAP_FAILED, "{}", std::io::Error::last_os_error());
        Self {
            region,
            pages,
            memory,
            at: at.cast(),
        }
    }

    fn page(&self, index: u64) -> *mut u8 {
        assert!(index < self.pages);
        // SAFETY: the page lies inside the live mapping.
        unsafe { self.at.add((index * PAGE) as usize) }
    }

    /// Writes the page as `of` has it the `time`th time.
    pub(crate) fn write(&self, index: u64, of: &str, time: u64) {
        let bytes = bytes(of, index, time);
        // SAFETY: a whole page of the live, writable mapping.
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), self.page(index), bytes.len()) };
    }

    pub(crate) fn read(&self, index: u64) -> Vec<u8> {
        let mut bytes = vec![0; PAGE as usize];
        // SAFETY: a whole page of the live mapping.
        unsafe {
            std::ptr::copy_nonoverlapping(self.page(index), bytes.as_mut_ptr(), bytes.len());
        }
        bytes
    }

    /// Writes the number into the first bytes of the first page.
    pub(crate) fn write_number(&self, number: u64) {
        // SAFETY: the start of a page of the live, writable mapping.
        unsafe { self.page(0).cast::<u64>().write_volatile(number) };
    }

    pub(crate) fn number(&self) -> u64 {
        // SAFETY: the start of a page of the live mapping.
        unsafe { self.page(0).cast::<u64>().read_volatile() }
    }

    /// Fails unless the page is as `of` had it the `time`th time.
    pub(crate) fn holds(&self, index: u64, of: &str, time: u64) {
        self.holds_as(index, of, index, time);
    }

    /// Fails unless the page is as `of` had its page `from` the `time`th time.
    pub(crate) fn holds_as(&self, index: u64, of: &str, from: u64, time: u64) {
        assert!(
            self.read(index) == bytes(of, from, time),
            "page {index} is not what {of} had in {from} the {time}th time"
        );
    }

    /// Makes the page the machine's own, and says whether it is zeros.
    pub(crate) fn is_new(&self, index: u64) -> bool {
        let page = self.page(index);
        // SAFETY: an aligned word of the live, writable mapping, which no other thread uses.
        let was = unsafe { AtomicU64::from_ptr(page.cast()) }.fetch_or(0, Ordering::Relaxed);
        // SAFETY: the whole page is inside the live mapping.
        let bytes = unsafe { std::slice::from_raw_parts(page.cast::<u64>(), PAGE as usize / 8) };
        was == 0 && bytes.iter().all(|word| *word == 0)
    }

    /// A word of the page, for threads that write and read it at the same time.
    pub(crate) fn word(&self, index: u64, word: u64) -> &AtomicU64 {
        assert!(word < PAGE / 8);
        // SAFETY: an aligned word of the live, writable mapping, which lives as long as this.
        unsafe { AtomicU64::from_ptr(self.page(index).cast::<u64>().add(word as usize)) }
    }

    /// Writes the text into the machine's first pages, its length before it.
    pub(crate) fn write_text(&self, text: &str) {
        assert!(text.len() as u64 + 8 <= self.pages * PAGE, "the text fits");
        self.write_number(text.len() as u64);
        // SAFETY: inside the live, writable mapping, as just said.
        unsafe { std::ptr::copy_nonoverlapping(text.as_ptr(), self.at.add(8), text.len()) };
    }

    pub(crate) fn text(&self) -> String {
        let length = usize::try_from(self.number()).expect("a length");
        assert!(length as u64 + 8 <= self.pages * PAGE, "the text fits");
        let mut bytes = vec![0; length];
        // SAFETY: inside the live mapping, as just said.
        unsafe { std::ptr::copy_nonoverlapping(self.at.add(8), bytes.as_mut_ptr(), length) };
        String::from_utf8(bytes).expect("the text is text")
    }

    /// Whether the page is as `of` had it the `time`th time.
    pub(crate) fn has(&self, index: u64, of: &str, time: u64) -> bool {
        self.read(index) == bytes(of, index, time)
    }

    /// Fails unless the page is zeros.
    pub(crate) fn holds_zeros(&self, index: u64) {
        assert!(
            self.read(index).iter().all(|byte| *byte == 0),
            "page {index} is not zeros"
        );
    }

    /// Gives `count` pages from `first` on back, as a guest that needs them no more.
    pub(crate) fn give_back(&self, first: u64, count: u64) {
        self.memory.release(first, count).expect("the pages go");
    }

    /// Sends the first `pages` pages through a pipe, which then holds each of
    /// them, not a copy, until it is read.
    pub(crate) fn through_a_pipe(&self, pages: u64) -> File {
        let mut ends = [0; 2];
        // SAFETY: pipe2 writes two descriptors into the array.
        let made = unsafe { libc::pipe2(ends.as_mut_ptr(), libc::O_CLOEXEC) };
        assert_eq!(made, 0, "{}", std::io::Error::last_os_error());
        // SAFETY: both descriptors are fresh, each owned once from here on.
        let (read, write) = unsafe { (File::from_raw_fd(ends[0]), File::from_raw_fd(ends[1])) };
        let size = i32::try_from(pages * PAGE).expect("a small pipe");
        // SAFETY: changes the size of a pipe this function owns.
        let room = unsafe { libc::fcntl(write.as_raw_fd(), libc::F_SETPIPE_SZ, size) };
        assert!(room >= size, "{}", std::io::Error::last_os_error());
        let piece = libc::iovec {
            iov_base: self.page(0).cast(),
            iov_len: size as usize,
        };
        // SAFETY: the piece is the live mapping's first pages, which vmsplice only reads.
        let sent = unsafe { libc::vmsplice(write.as_raw_fd(), &raw const piece, 1, 0) };
        assert_eq!(sent, size as isize, "{}", std::io::Error::last_os_error());
        read
    }

    /// Takes the machine out of the module.
    pub(crate) fn gone(self, control: &Control) {
        let region = self.region.clone();
        drop(self);
        control
            .remove(&region)
            .expect("the module answers")
            .expect("the region goes");
    }
}

/// Lets go of the memory; the module keeps the machine.
impl Drop for Machine {
    fn drop(&mut self) {
        // SAFETY: the address and size are those mmap returned, and nothing keeps a pointer into them.
        unsafe { libc::munmap(self.at.cast(), (self.pages * PAGE) as usize) };
    }
}
