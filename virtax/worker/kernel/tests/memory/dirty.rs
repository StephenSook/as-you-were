use virtax_host_module::{Control, PAGE, Storage};
use virtax_machine::Bytes;

use crate::common::{forgotten, freeze, frozen_layer, mapped, pages, read_out, removed};

const SIZE: u64 = 64;

fn written(control: &Control, region: &virtax_host_module::Region) -> Vec<(u64, u64)> {
    pages(
        &control
            .written(&region.name, Bytes(SIZE * PAGE))
            .expect("the module tells the written pages")
            .expect("the region is there"),
    )
}

/// After `written` told a page and write-protected it, a write to it is told
/// next time, however the page became writable again: here through an
/// mprotect of the mapping to read only and back, which in 6.17 makes a
/// read-only but dirty PTE of a VMA with page_mkwrite writable again without
/// page_mkwrite, as a NUMA hinting fault does.
#[test]
#[ignore = "needs root and the host module loaded"]
fn a_page_written_after_written_told_it_is_told_again_even_when_mprotect_makes_it_writable() {
    let run = std::process::id();
    let control = crate::common::open().expect("the host module is loaded");
    let (region, mapping) = mapped(&control, SIZE, &[], &format!("dirty-{run}"));
    for page in 0..8 {
        mapping.write(page, 0x11);
    }
    assert_eq!(written(&control, &region), vec![(0, 8)]);
    mapping.protect(libc::PROT_READ);
    mapping.protect(libc::PROT_READ | libc::PROT_WRITE);
    mapping.write(3, 0x77);
    assert_eq!(mapping.page(3)[100], 0x77);
    assert_eq!(
        written(&control, &region),
        vec![(3, 1)],
        "the page written after the mprotect is told"
    );
    println!(
        "virtax-try: a page written after written told it is told again, through an mprotect to read only and back"
    );
    removed(&control, vec![(region, mapping)]);
}

/// A page told by `written` keeps its PTE, read only; a freeze after that
/// must still keep the frozen layer as it was when a write comes through
/// that PTE made writable again by an mprotect to read only and back.
#[test]
#[ignore = "needs root and the host module loaded"]
fn a_frozen_layer_keeps_its_bytes_when_a_pte_written_told_is_made_writable_again_by_mprotect() {
    let run = std::process::id();
    let control = crate::common::open().expect("the host module is loaded");
    let (region, mapping) = mapped(&control, SIZE, &[], &format!("dirty-frozen-{run}"));
    mapping.write(5, 0x11);
    assert_eq!(written(&control, &region), vec![(5, 1)]);
    let frozen = freeze(&control, &region);
    let shared = frozen_layer(&frozen);
    mapping.protect(libc::PROT_READ);
    mapping.protect(libc::PROT_READ | libc::PROT_WRITE);
    mapping.write(5, 0x99);
    assert_eq!(mapping.page(5)[100], 0x99);
    let storage = Storage::open().expect("the storage device opens");
    let kept = read_out(&storage, &shared);
    assert_eq!(
        kept.len(),
        1,
        "the frozen layer has the one page written before the freeze"
    );
    assert_eq!(
        kept[0].1[100], 0x11,
        "the frozen layer keeps the byte it had at the freeze"
    );
    assert_eq!(
        written(&control, &frozen),
        vec![(5, 1)],
        "the write after the freeze is told"
    );
    println!(
        "virtax-try: a frozen layer keeps its bytes when a PTE written told is made writable again by mprotect"
    );
    drop(storage);
    removed(&control, vec![(frozen, mapping)]);
    forgotten(&control, [&shared]);
}

/// `written` asked again and again beside freezes, while threads write every
/// other page of the region, so that each call tells thousands of runs and
/// copies them out in many pieces: each write stamps its page with a number from one sequence, taken
/// just before the store. A frozen layer must hold no stamp taken after its
/// freeze returned: a write that starts once the freeze is done goes to the
/// layer on top, whatever `written` had taken from the bits meanwhile.
#[test]
#[ignore = "needs root and the host module loaded"]
fn a_frozen_layer_takes_no_write_begun_after_its_freeze_while_written_is_asked_beside() {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};

    const PAGES: u64 = 16384;
    const FREEZES: usize = 40;
    let run = std::process::id();
    let control = Arc::new(crate::common::open().expect("the host module is loaded"));
    let (region, mapping) = mapped(&control, PAGES, &[], &format!("dirty-beside-{run}"));
    let stop = Arc::new(AtomicBool::new(false));
    let sequence = Arc::new(AtomicU64::new(1));
    let mut threads = Vec::new();
    for thread in 0..2u64 {
        let (stop, sequence, address) = (stop.clone(), sequence.clone(), mapping.address());
        threads.push(std::thread::spawn(move || {
            let address = address;
            let mut page = thread * 2 * 977;
            while !stop.load(Ordering::Acquire) {
                page = (page + 4098) % PAGES;
                let stamp = sequence.fetch_add(1, Ordering::SeqCst);
                let offset =
                    usize::try_from(page * PAGE).expect("the test machine can do this") + 128;
                // SAFETY: 8 aligned bytes inside the live, writable mapping, which outlives this thread.
                unsafe { address.0.add(offset).cast::<u64>().write_volatile(stamp) };
            }
        }));
    }
    {
        let (stop, control, name) = (stop.clone(), control.clone(), region.name.clone());
        threads.push(std::thread::spawn(move || {
            // SAFETY: only fixes the size from which glibc maps an allocation of its own and unmaps it when freed, so that each answer lands in memory never touched and each copy of runs to it faults, which keeps a call of written long.
            let fixed = unsafe { libc::mallopt(libc::M_MMAP_THRESHOLD, 64 * 1024) };
            assert_eq!(fixed, 1);
            while !stop.load(Ordering::Acquire) {
                control
                    .written(&name, Bytes(PAGES * PAGE))
                    .expect("the module tells the written pages")
                    .expect("the region is there");
            }
        }));
    }
    let mut current = region.clone();
    let mut frozen = Vec::new();
    for _ in 0..FREEZES {
        std::thread::sleep(std::time::Duration::from_millis(5));
        current = freeze(&control, &current);
        let after = sequence.load(Ordering::SeqCst);
        frozen.push((frozen_layer(&current), after));
    }
    std::thread::sleep(std::time::Duration::from_millis(200));
    stop.store(true, Ordering::Release);
    for thread in threads {
        thread.join().expect("no thread failed");
    }
    let storage = Storage::open().expect("the storage device opens");
    let mut late = Vec::new();
    for (layer, after) in &frozen {
        for (page, bytes) in read_out(&storage, layer) {
            let stamp = u64::from_le_bytes(bytes[128..136].try_into().expect("8 bytes"));
            if stamp >= *after {
                late.push((layer.clone(), page, stamp, *after));
            }
        }
    }
    drop(storage);
    assert!(
        late.is_empty(),
        "{} pages of frozen layers hold a write begun after their freeze, the first: {:?}",
        late.len(),
        late.first()
    );
    println!(
        "virtax-try: {FREEZES} freezes beside written asked again and again while 2 threads wrote: no frozen layer took a write begun after its freeze"
    );
    removed(&control, vec![(current, mapping)]);
    forgotten(&control, frozen.iter().rev().map(|(layer, _)| layer));
}

/// How many pages were covered as pages were write-protected, and by how
/// many calls. A guest loses its mapping of every page covered: it faults
/// again on each that it only reads too.
fn protected() -> (u64, u64) {
    let said = std::fs::read_to_string(crate::away::hook("protected")).expect("it is told");
    let mut numbers = said
        .split_whitespace()
        .map(|number| number.parse::<u64>().expect("a number"));
    let mut next = || numbers.next().expect("two numbers");
    (next(), next())
}

fn told(control: &Control, region: &virtax_host_module::Region, size: u64) -> Vec<(u64, u64)> {
    pages(
        &control
            .written(&region.name, Bytes(size * PAGE))
            .expect("the module tells the written pages")
            .expect("the region is there"),
    )
}

/// The runs of pages that follow each other among these.
fn runs(of: &std::collections::BTreeSet<u64>) -> Vec<(u64, u64)> {
    let mut runs: Vec<(u64, u64)> = Vec::new();
    for &page in of {
        match runs.last_mut() {
            Some((first, count)) if *first + *count == page => *count += 1,
            _ => runs.push((page, 1)),
        }
    }
    runs
}

#[test]
#[ignore = "needs root and the host module loaded"]
fn asking_for_a_few_written_pages_leaves_the_mappings_of_those_between_them() {
    const SIZE: u64 = 8192;
    crate::away::test_hooks();
    let run = std::process::id();
    let control = crate::common::open().expect("the host module is loaded");
    let (region, mapping) = mapped(&control, SIZE, &[], &format!("dirty-few-{run}"));
    (0..SIZE).for_each(|page| mapping.write(page, 0x11));
    assert_eq!(told(&control, &region, SIZE), vec![(0, SIZE)]);
    // One of them lies over the border of two words of the marks.
    let mut wanted: Vec<(u64, u64)> = (0..87).map(|at| (200 + at * 47, 1)).collect();
    wanted.insert(0, (62, 5));
    let pages: u64 = wanted.iter().map(|(_, count)| count).sum();
    for round in 0..3 {
        for &(first, count) in &wanted {
            (first..first + count).for_each(|page| mapping.write(page, 0x22 + round));
        }
        let before = protected();
        assert_eq!(told(&control, &region, SIZE), wanted);
        let after = protected();
        assert_eq!(
            (after.0 - before.0, after.1 - before.1),
            (pages, wanted.len() as u64),
            "only the pages told are protected, each run by itself"
        );
    }
    println!("virtax-try: {pages} pages told of {SIZE}, and no other was protected with them");
    removed(&control, vec![(region, mapping)]);
}

/// The first 512 runs of an asking are protected each by itself, and what
/// comes after them streak by streak with the pages between. The module hands
/// the runs over in parts, and ends a streak before each: at 128 runs, then at
/// every 96 where each word of the marks has 32.
#[test]
#[ignore = "needs root and the host module loaded"]
fn asking_for_many_written_pages_protects_them_in_few_calls() {
    const SIZE: u64 = 32768;
    /// The pages from the first to the last of so many runs, every other page.
    const fn covered(runs: u64) -> u64 {
        2 * runs - 1
    }
    crate::away::test_hooks();
    let run = std::process::id();
    let control = crate::common::open().expect("the host module is loaded");
    let (region, mapping) = mapped(&control, SIZE, &[], &format!("dirty-many-{run}"));
    (0..SIZE).for_each(|page| mapping.write(page, 0x11));
    assert_eq!(told(&control, &region, SIZE), vec![(0, SIZE)]);
    // Ten runs far from each other, then 15,872 close ones: after 10 and five
    // times 96 the sixth streak has 22 runs by themselves and 74 as one.
    let few_first: Vec<u64> = (0..10)
        .map(|at| at * 50)
        .chain((1024..SIZE).step_by(2))
        .collect();
    let few_first_covers = 512 + covered(74) + 159 * covered(96) + covered(32);
    // 16,384 close ones: 512 are 128 and four times 96.
    let all_close: Vec<u64> = (0..SIZE).step_by(2).collect();
    let all_close_covers = 512 + 165 * covered(96) + covered(32);
    for (name, written, covers, calls) in [
        ("few first", few_first, few_first_covers, 512 + 1 + 159 + 1),
        ("all close", all_close, all_close_covers, 512 + 165 + 1),
    ] {
        for &page in &written {
            mapping.write(page, 0x31);
        }
        let before = protected();
        let wanted: Vec<(u64, u64)> = written.iter().map(|&page| (page, 1)).collect();
        assert_eq!(told(&control, &region, SIZE), wanted, "{name}");
        let after = protected();
        println!(
            "virtax-try: {name}: {} runs told, {} pages protected in {} calls",
            wanted.len(),
            after.0 - before.0,
            after.1 - before.1
        );
        assert_eq!(
            (after.0 - before.0, after.1 - before.1),
            (covers, calls),
            "{name}: 512 runs by themselves, then streak by streak"
        );
    }
    removed(&control, vec![(region, mapping)]);
}

/// Whatever pages are written between two askings, few or many, far from each
/// other or not: exactly those are told, each time.
#[test]
#[ignore = "needs root and the host module loaded"]
fn every_asking_tells_exactly_the_pages_written_since_the_one_before() {
    const SIZE: u64 = 16384;
    let run = std::process::id();
    let control = crate::common::open().expect("the host module is loaded");
    let (region, mapping) = mapped(&control, SIZE, &[], &format!("dirty-exactly-{run}"));
    (0..SIZE).for_each(|page| mapping.write(page, 1));
    told(&control, &region, SIZE);
    // A fixed row of numbers that look like chance: a failure comes again.
    let mut number = 0x9e37_79b9_7f4a_7c15u64;
    let mut below = |limit: u64| {
        number ^= number << 13;
        number ^= number >> 7;
        number ^= number << 17;
        number % limit
    };
    let mut pages_told = 0;
    for round in 0..200u32 {
        let stretches = [1, 5, 87, 400, 700, 3000][round as usize % 6];
        let mut written = std::collections::BTreeSet::new();
        for _ in 0..stretches {
            let first = below(SIZE);
            let length = 1 + if below(4) == 0 { below(150) } else { below(3) };
            written.extend(first..(first + length).min(SIZE));
        }
        for &page in &written {
            mapping.write(page, (round % 251) as u8);
        }
        pages_told += written.len();
        assert_eq!(told(&control, &region, SIZE), runs(&written), "{round}");
    }
    assert!(told(&control, &region, SIZE).is_empty());
    println!("virtax-try: 200 askings told exactly the {pages_told} pages written before them");
    removed(&control, vec![(region, mapping)]);
}
