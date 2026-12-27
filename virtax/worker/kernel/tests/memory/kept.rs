use std::io::Read;
use std::os::fd::{AsRawFd, FromRawFd};
use std::os::unix::fs::PermissionsExt;

use virtax_host_module::{
    Control, CreateFailure, Error, KeepFull, KeepStatus, PAGE, Pages, Region, Unencodable,
};
use virtax_machine::{Bytes, HostFile};

use crate::common::{
    Base, PAGES, away_directory, forgotten, freeze, frozen_layer, layer, mapped, own, removed,
};
use crate::mapping::Mapping;

const MIB: u64 = 1 << 20;
const GIVE_HELD: &str = "/sys/module/virtax_host/parameters/give_held";

/// What the kept region has; a run without one has skipped the test by name
/// (tests/memory/keeps), so its lack is a failure here.
fn status(control: &Control) -> KeepStatus {
    let status = control
        .keep_status()
        .expect("the module says what it keeps");
    assert!(
        status.armed,
        "this test needs a kept region: {}",
        std::fs::read_to_string("/sys/module/virtax_host/parameters/keep_state")
            .unwrap_or_default()
            .trim()
    );
    status
}

/// A region with its pages still to come, mapped nowhere: write lays into it.
fn unmapped(control: &Control, size: Bytes) -> Region {
    control
        .create(size, &[], &own())
        .expect("the test machine can do this")
        .expect("the region is made")
}

fn gone(control: &Control, region: &Region) {
    assert_eq!(
        control
            .remove(&region.name)
            .expect("the test machine can do this"),
        Ok(region.name.clone())
    );
}

/// Lays `byte` over the region from its page `from` on until the kept region
/// has no more; says how many pages were laid.
fn filled(control: &Control, region: &Region, from: u64, byte: u8) -> u64 {
    let bytes = vec![byte; PAGE as usize];
    let mut laid = from;
    while laid * PAGE < region.size.0 {
        match control.write(&region.name, Bytes(laid * PAGE), &bytes) {
            Ok(answer) => assert_eq!(answer, Ok(Bytes(PAGE)), "page {laid} is laid"),
            Err(error) => {
                assert_eq!(error.raw_os_error(), Some(libc::ENOMEM), "page {laid}");
                break;
            }
        }
        laid += 1;
    }
    laid - from
}

#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn a_layers_pages_come_from_the_kept_region_and_go_back_to_it() {
    let control = crate::common::open().expect("the host module is loaded");
    let before = status(&control);
    assert!(before.free.0 < before.size.0, "the notes take some of it");
    assert_eq!(before.free, before.pages, "no machine has any of it yet");
    let (region, mapping) = mapped(&control, PAGES, &[], "kept-pages");
    for page in 0..PAGES {
        mapping.write(page, 0x11);
    }
    let taken = status(&control);
    assert_eq!(before.free.0 - taken.free.0, PAGES * PAGE);
    assert_eq!(
        (taken.layers, taken.regions),
        (before.layers + 1, before.regions + 1)
    );
    let frozen = freeze(&control, &region);
    let shared = frozen_layer(&frozen);
    mapping.write(3, 0x22);
    assert_eq!(
        before.free.0 - status(&control).free.0,
        (PAGES + 1) * PAGE,
        "a page copied up is one more"
    );
    let (again, second) = mapped(&control, PAGES, std::slice::from_ref(&shared), "kept-again");
    for page in 0..PAGES {
        assert_eq!(second.page(page)[100], 0x11, "page {page}");
    }
    assert_eq!(
        before.free.0 - status(&control).free.0,
        (PAGES + 1) * PAGE,
        "a page read from a shared layer is no more"
    );
    removed(&control, vec![(frozen, mapping), (again, second)]);
    forgotten(&control, [&shared]);
    assert_eq!(status(&control), before, "every page went back");
    println!(
        "virtax-try: the kept region has {} MiB, {} MiB of them free: {} pages taken, one copied up, all given back",
        before.size.0 / MIB,
        before.free.0 / MIB,
        PAGES
    );
}

#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn a_machine_larger_than_the_free_region_is_refused_with_both_numbers_and_leaves_nothing() {
    let control = crate::common::open().expect("the host module is loaded");
    let before = status(&control);
    let held = control.held().expect("the test machine can do this");
    let own = layer("kept-too-large");
    let needs = Bytes(before.free.0 + PAGE);
    let refused = control
        .create(needs, &[], &own)
        .expect("the module answers")
        .expect_err("a machine that could never have all its memory is not made");
    assert_eq!(
        refused,
        CreateFailure::KeepFull(KeepFull {
            needs,
            free: before.free
        })
    );
    let said = refused.to_string();
    assert!(
        said.contains(&needs.0.to_string()) && said.contains(&before.free.0.to_string()),
        "both numbers are said: {said}"
    );
    assert_eq!(status(&control), before, "nothing of it is left");
    assert_eq!(
        control.held().expect("the test machine can do this"),
        held,
        "nothing of it is left"
    );
    // The name is free, and one page less fits.
    let made = control
        .create(before.free, &[], &own)
        .expect("the test machine can do this")
        .expect("a machine of what is free is made");
    gone(&control, &made);
    println!("virtax-try: refused: {said}");
}

/// Sends the pages of a mapping through a pipe, which then holds each of
/// them, not a copy, until it is read.
fn through_a_pipe(mapping: &Mapping, pages: u64) -> std::fs::File {
    let mut ends = [0; 2];
    // SAFETY: pipe2 writes two descriptors into the array.
    let made = unsafe { libc::pipe2(ends.as_mut_ptr(), libc::O_CLOEXEC) };
    assert_eq!(made, 0, "{}", std::io::Error::last_os_error());
    // SAFETY: both descriptors are fresh, each owned once from here on.
    let (read, write) = unsafe {
        (
            std::fs::File::from_raw_fd(ends[0]),
            std::fs::File::from_raw_fd(ends[1]),
        )
    };
    let size = i32::try_from(pages * PAGE).expect("a small pipe");
    // SAFETY: changes the size of a pipe this function owns.
    let room = unsafe { libc::fcntl(write.as_raw_fd(), libc::F_SETPIPE_SZ, size) };
    assert!(room >= size, "{}", std::io::Error::last_os_error());
    let piece = libc::iovec {
        iov_base: mapping.page(0).as_ptr().cast_mut().cast(),
        iov_len: size as usize,
    };
    // SAFETY: the piece is the live mapping's first pages, which vmsplice only reads.
    let sent = unsafe { libc::vmsplice(write.as_raw_fd(), &raw const piece, 1, 0) };
    assert_eq!(sent, size as isize, "{}", std::io::Error::last_os_error());
    read
}

/// A pipe that holds `held` pages of a machine that is gone, each with 0x5a in it.
fn held_by_a_pipe(control: &Control, held: u64) -> std::fs::File {
    let (region, mapping) = mapped(control, held, &[], "kept-held");
    for page in 0..held {
        mapping.write(page, 0x5a);
    }
    let pipe = through_a_pipe(&mapping, held);
    removed(control, vec![(region, mapping)]);
    pipe
}

/// The pages of a machine that is gone, still held by a pipe, while another
/// machine takes everything the region has: says how many pages that one got,
/// how many it could have had, and how many of the pipe's pages changed.
fn while_a_pipe_holds_them(control: &Control, held: u64) -> (u64, u64, u64) {
    let before = status(control);
    let all = before.free.0 / PAGE;
    // Made while nothing is held: later it would be too large.
    let other = unmapped(control, before.free);
    let mut pipe = held_by_a_pipe(control, held);
    let got = filled(control, &other, 0, 0xee);
    let mut bytes = vec![0; (held * PAGE) as usize];
    pipe.read_exact(&mut bytes).expect("the pipe has them");
    let changed = bytes
        .chunks(PAGE as usize)
        .filter(|page| page[100] != 0x5a || page[0] != 0)
        .count() as u64;
    drop(pipe);
    let rest = filled(control, &other, got, 0xee);
    assert_eq!(got + rest, all, "let go of, every page can be had");
    gone(control, &other);
    assert_eq!(status(control), before, "every page went back");
    (got, all, changed)
}

#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn a_page_that_a_pipe_still_holds_is_given_out_only_once_the_pipe_lets_go() {
    const HELD: u64 = 64;
    let control = crate::common::open().expect("the host module is loaded");
    let (got, all, changed) = while_a_pipe_holds_them(&control, HELD);
    assert_eq!(changed, 0, "what the pipe holds stays as it was sent");
    assert_eq!(got, all - HELD, "all pages but the ones held are given out");
    println!(
        "virtax-try: with {HELD} pages in a pipe, {got} of {all} pages were given out and none of the {HELD} changed; the pipe read, all {all} were"
    );
}

/// What is said to be free can be had, every page of it: a machine that would
/// need the pages that a pipe still holds is refused before it starts.
#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn what_a_pipe_still_holds_does_not_count_as_free() {
    const HELD: u64 = 64;
    let control = crate::common::open().expect("the host module is loaded");
    let before = status(&control);
    let pipe = held_by_a_pipe(&control, HELD);
    let free = status(&control).free;
    assert_eq!(free.0, before.free.0 - HELD * PAGE);
    let needs = Bytes(free.0 + PAGE);
    assert_eq!(
        control
            .create(needs, &[], &layer("kept-with-the-pipes"))
            .expect("the module answers")
            .expect_err("a machine that could not have all its memory is not made"),
        CreateFailure::KeepFull(KeepFull { needs, free })
    );
    let other = unmapped(&control, free);
    assert_eq!(
        filled(&control, &other, 0, 0xee) * PAGE,
        free.0,
        "one of the size that is free gets every page"
    );
    assert_eq!(status(&control).free, Bytes(0));
    drop(pipe);
    assert_eq!(
        status(&control).free,
        Bytes(HELD * PAGE),
        "the pipe let go of them"
    );
    gone(&control, &other);
    assert_eq!(status(&control), before, "every page went back");
    println!(
        "virtax-try: with {HELD} pages in a pipe {} bytes are free, {} without: a machine of {} is refused, one of {} gets all its pages",
        free.0, before.free.0, needs.0, free.0
    );
}

/// With the check of who holds a page switched off, what a pipe holds is given
/// out and changes: the test of that can see what it looks for.
#[test]
#[ignore = "needs root and the host module loaded with a kept region, built with the test hooks"]
fn a_page_given_out_while_a_pipe_holds_it_changes_in_the_pipe() {
    const HELD: u64 = 64;
    println!(
        "virtax-try: this test needs the module's test hooks: kept::a_page_given_out_while_a_pipe_holds_it_changes_in_the_pipe"
    );
    let control = crate::common::open().expect("the host module is loaded");
    status(&control);
    std::fs::write(GIVE_HELD, "1").expect("the module has its test hooks");
    let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        while_a_pipe_holds_them(&control, HELD)
    }));
    std::fs::write(GIVE_HELD, "0").expect("the module has its test hooks");
    let (got, all, changed) = outcome.expect("the pages can be had");
    assert_eq!(got, all, "the pages held are given out too");
    assert_eq!(changed, HELD, "and what the pipe holds is lost");
    println!(
        "virtax-try: planted: with held pages given out, {changed} of the pipe's {HELD} pages changed"
    );
}

/// The kernel lays the struct pages out in the region itself, among what the
/// module writes there: none of its writes may land in one, whatever the
/// region's size. All bytes of each are looked at, as the region was made and
/// again now, after every test before this one.
#[test]
#[ignore = "needs root and the host module loaded with a kept region, built with the test hooks"]
fn every_struct_page_of_the_region_is_as_the_kernel_made_it() {
    println!(
        "virtax-try: this test needs the module's test hooks: kept::every_struct_page_of_the_region_is_as_the_kernel_made_it"
    );
    let control = crate::common::open().expect("the host module is loaded");
    let status = status(&control);
    let said = std::fs::read_to_string("/sys/module/virtax_host/parameters/keep_look")
        .expect("the module has its test hooks");
    let said: Vec<u64> = said
        .split_whitespace()
        .map(|number| number.parse().expect("the module says numbers"))
        .collect();
    println!(
        "virtax-try: a kept region of {} MiB: of {} struct pages {} were wrong once it was made and {} are now; notes with no layer: {} and {}",
        status.size.0 / MIB,
        said[0],
        said[1],
        said[3],
        said[2],
        said[4]
    );
    assert_eq!(said[1..5], [0; 4]);
    assert_eq!(
        said[5], 0,
        "tables, notes and room were each written full, and no part reaches into another"
    );
    assert!(
        said[0] * PAGE > status.pages.0,
        "those of every page given out were looked at, and more"
    );
}

#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn putting_pages_away_is_refused_while_they_are_kept() {
    let control = crate::common::open().expect("the host module is loaded");
    status(&control);
    let file = away_directory().join("virtax-kept-away");
    std::fs::write(&file, vec![0; MIB as usize]).expect("the test machine can do this");
    for (into, keep) in [
        (Some(HostFile::from(file.clone())), Some(Bytes(0))),
        (Some(HostFile::from(file.clone())), None),
        (None, Some(Bytes(MIB))),
    ] {
        match control.put_away(into.as_ref(), keep) {
            Err(Error::<Unencodable>::Host(error)) => {
                assert_eq!(error.raw_os_error(), Some(libc::EPERM));
            }
            other => panic!("{into:?}, {keep:?}: {other:?}"),
        }
    }
    control
        .put_away(None, None)
        .expect("to put nothing away is what it does already");
    std::fs::remove_file(&file).expect("the test machine can do this");
    println!("virtax-try: putting pages away is not permitted while they are kept");
}

/// Zeros laid over a page of the layer below are a page of their own, since a
/// second kernel finds pages by their notes and the zero page has none; over
/// nothing they hold nothing, and what the own layer had there goes.
#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn zeros_take_a_page_only_where_a_layer_below_has_one() {
    let control = crate::common::open().expect("the host module is loaded");
    let base = Base::imported(&control, "kept-zeros", PAGES / 2);
    let region = control
        .create(
            Bytes(PAGES * PAGE),
            std::slice::from_ref(&base.layer),
            &own(),
        )
        .expect("the test machine can do this")
        .expect("the region is made");
    for page in [1, PAGES - 1] {
        control
            .write(&region.name, Bytes(page * PAGE), &vec![0x77; PAGE as usize])
            .expect("the test machine can do this")
            .expect("the page is laid");
    }
    let before = control.held().expect("the test machine can do this");
    control
        .write_zeros(
            &region.name,
            Pages {
                from: Bytes(0),
                size: Bytes(PAGES * PAGE),
            },
        )
        .expect("the test machine can do this")
        .expect("the zeros are laid");
    let mut bytes = vec![0xff; (PAGES * PAGE) as usize];
    let zeros = control
        .read(
            &region.name,
            Pages {
                from: Bytes(0),
                size: Bytes(PAGES * PAGE),
            },
            &mut bytes,
        )
        .expect("the test machine can do this")
        .expect("the region reads");
    assert_eq!(
        crate::common::pages(&zeros),
        vec![(0, PAGES)],
        "every page reads as zeros"
    );
    let after = control.held().expect("the test machine can do this");
    assert_eq!(
        after.in_memory.0 as i64 - before.in_memory.0 as i64,
        // A page over each of the file's but the one that was there, less the page over nothing.
        ((PAGES / 2 - 1 - 1) * PAGE) as i64,
        "and none of the file's own, which nobody reads any more"
    );
    gone(&control, &region);
    base.forgotten(&control);
    println!(
        "virtax-try: zeros over {} pages of a file are pages, over nothing nothing",
        PAGES / 2
    );
}

/// With the region full, a fault for one more page fails: the process that
/// asked is told (SIGBUS), it does not spin, and what others have stays.
#[test]
#[ignore = "needs root and the host module loaded with a kept region"]
fn a_fault_on_a_full_region_fails_and_harms_no_other() {
    let control = crate::common::open().expect("the host module is loaded");
    let before = status(&control);
    let (one, mapping) = mapped(&control, PAGES, &[], "kept-one");
    mapping.write(0, 0x33);
    let other = unmapped(&control, Bytes(before.free.0 - PAGE));
    let laid = filled(&control, &other, 0, 0xee);
    assert_eq!(laid, before.free.0 / PAGE - 1);
    assert_eq!(status(&control).free, Bytes(0));
    let (memory, size) = (mapping.memory.file().as_raw_fd(), mapping.size);
    // SAFETY: the child only maps the memory, whose mapping a fork leaves out, touches one page of it and exits.
    let child = unsafe { libc::fork() };
    if child == 0 {
        // SAFETY: a mapping of the child's own, and a write inside it; the signal's default action ends the child.
        unsafe {
            libc::signal(libc::SIGBUS, libc::SIG_DFL);
            let (read_write, shared) = (libc::PROT_READ | libc::PROT_WRITE, libc::MAP_SHARED);
            let at = libc::mmap(std::ptr::null_mut(), size, read_write, shared, memory, 0);
            if at != libc::MAP_FAILED {
                at.cast::<u8>().add(PAGE as usize).write_volatile(0x44);
            }
            libc::_exit(0);
        }
    }
    assert!(child > 0);
    let began = std::time::Instant::now();
    let mut ended = 0;
    // SAFETY: waits for the child made above.
    assert_eq!(unsafe { libc::waitpid(child, &raw mut ended, 0) }, child);
    assert!(
        libc::WIFSIGNALED(ended) && libc::WTERMSIG(ended) == libc::SIGBUS,
        "the child ended with {ended:#x}"
    );
    assert_eq!(mapping.page(0)[100], 0x33, "what was there stays");
    gone(&control, &other);
    mapping.write(1, 0x55);
    assert_eq!(
        mapping.page(1)[100],
        0x55,
        "and with room again, so do faults"
    );
    removed(&control, vec![(one, mapping)]);
    assert_eq!(status(&control), before, "every page went back");
    println!(
        "virtax-try: with {laid} pages taken and none left, a fault ended its process within {:?}",
        began.elapsed()
    );
}

#[test]
#[ignore = "needs root and the host module loaded without a kept region"]
fn a_module_that_keeps_nothing_says_so() {
    let control = crate::common::open().expect("the host module is loaded");
    let (region, mapping) = mapped(&control, PAGES, &[], "kept-nothing");
    mapping.write(0, 1);
    assert_eq!(
        control
            .keep_status()
            .expect("the module says what it keeps"),
        KeepStatus {
            armed: false,
            found: false,
            size: Bytes(0),
            free: Bytes(0),
            layers: 0,
            regions: 0,
            pages: Bytes(0),
        }
    );
    removed(&control, vec![(region, mapping)]);
    println!("virtax-try: a module that keeps nothing says so");
}

/// What an installer asks before it takes the module out, as it asks it: the
/// ioctl by its number, 40 bytes, five numbers. A kept region changes none.
#[test]
#[ignore = "needs root and the host module loaded"]
fn only_root_reads_what_the_module_says_of_the_region() {
    let mut read = 0;
    for file in std::fs::read_dir("/sys/module/virtax_host/parameters").expect("it is loaded") {
        let file = file.expect("a parameter");
        if !file.file_name().to_string_lossy().starts_with("keep") {
            continue;
        }
        let mode = file.metadata().expect("its mode").permissions().mode();
        assert_eq!(mode & 0o077, 0, "{}", file.path().display());
        read += 1;
    }
    assert!(read >= 5, "{read} parameters of the region");
}

#[test]
#[ignore = "needs root and the host module loaded"]
fn what_is_held_is_told_in_the_same_five_numbers() {
    let control = crate::common::open().expect("the host module is loaded");
    let asked = || {
        let device = std::fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open(virtax_host_module::CONTROL)
            .expect("the module's device opens");
        let mut answer = [u64::MAX; 6];
        let request = (3 << 30) | (40 << 16) | ((b'x' as libc::c_ulong) << 8) | 12;
        // SAFETY: the ioctl takes 40 bytes, which the array has and more.
        let result = unsafe { libc::ioctl(device.as_raw_fd(), request as _, answer.as_mut_ptr()) };
        assert_eq!(result, 0, "{}", std::io::Error::last_os_error());
        assert_eq!(answer[5], u64::MAX, "no more than 40 bytes are written");
        answer
    };
    let before = asked();
    let (region, mapping) = mapped(&control, PAGES, &[], "kept-five");
    for page in 0..PAGES {
        mapping.write(page, 1);
    }
    let with = asked();
    assert_eq!(
        with[..5],
        [
            before[0] + PAGES * PAGE,
            before[1],
            before[2],
            before[3] + 1,
            before[4] + 1
        ],
        "bytes in memory, put away and of room for that, then layers and regions"
    );
    removed(&control, vec![(region, mapping)]);
    assert_eq!(asked(), before);
    println!(
        "virtax-try: held says {:?} with one machine of {PAGES} pages",
        &with[..5]
    );
}

/// Points that are made and merged for as long as a machine lives. A layer's
/// number that pages of a merged one were noted with is given back at some
/// time: there are 4095 of them for all machines.
#[test]
#[ignore = "needs root, the host module loaded and a kept region"]
fn points_are_merged_without_end() {
    const MERGES: u64 = 1500;
    const POINTS: u64 = 3;
    const PAGES: u64 = 8;
    let control = crate::common::open().expect("the host module is loaded");
    let before = status(&control);
    let (mut region, mapping) = mapped(&control, PAGES, &[], "kept-merges");
    let mut under = Vec::new();
    let mut fork = None;
    let word = |time: u64, page: u64| u8::try_from((time * 31 + page) % 251).expect("a byte");
    for merge in 0..MERGES {
        for point in 0..POINTS {
            let time = merge * POINTS + point;
            mapping.write(time % PAGES, word(time, time % PAGES));
            region = freeze(&control, &region);
            under.push(frozen_layer(&region));
        }
        let merged = layer(&format!("kept-merged-{merge}"));
        control
            .merge(&region.name, &under, &merged)
            .expect("the merge has room for its layers")
            .expect("the layers are merged");
        forgotten(&control, &under);
        under = vec![merged];
        if merge == MERGES / 2 {
            let (forked, seen) = mapped(&control, PAGES, &under, "kept-merges-fork");
            let then: Vec<u8> = (0..PAGES).map(|page| seen.page(page)[100]).collect();
            fork = Some((forked, seen, then, under[0].clone()));
            // The machine goes on over it: the name is forgotten with the fork.
            under = vec![];
            let own_only = layer("kept-merges-over");
            control
                .merge(
                    &region.name,
                    &[layer(&format!("kept-merged-{merge}"))],
                    &own_only,
                )
                .expect("the merge has room for its layers")
                .expect("the layer is merged");
            under.push(own_only);
        }
    }
    let last = MERGES * POINTS - 1;
    for page in 0..PAGES {
        let time = last - (last - page) % PAGES;
        assert_eq!(mapping.page(page)[100], word(time, page), "page {page}");
    }
    let (forked, seen, then, shared) = fork.expect("a fork was made half way");
    for page in 0..PAGES {
        assert_eq!(
            seen.page(page)[100],
            then[page as usize],
            "page {page} of the fork"
        );
    }
    removed(&control, vec![(region, mapping), (forked, seen)]);
    forgotten(&control, under.iter().chain([&shared]));
    assert_eq!(status(&control).free, before.free);
    println!("virtax-try: {MERGES} merges of {POINTS} points each, one over the other");
}
