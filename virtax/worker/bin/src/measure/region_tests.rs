use virtax_cluster::Overcommit;

use super::*;

const MIB: u64 = 1 << 20;
const GIB: u64 = 1 << 30;

/// What /proc/meminfo says of a Linux with `total` MiB, `available` of them.
fn meminfo(total: u64, available: u64) -> String {
    format!(
        "MemTotal: {} kB\nMemFree: {} kB\nMemAvailable: {} kB\n",
        total * 1024,
        available * 1024 / 2,
        available * 1024
    )
}

fn region(pages: u64, free: u64) -> Option<Region> {
    Some(Region { pages, free })
}

/// What is left for a machine by what the worker tells.
fn left(meminfo: &str, region: Option<Region>) -> u64 {
    let (total, in_use, _) = told(meminfo, region);
    total.unwrap() - in_use.unwrap()
}

#[test]
fn a_host_without_a_region_tells_what_its_kernel_counts() {
    let meminfo = meminfo(2000, 500);
    assert_eq!(
        told(&meminfo, None),
        (Some(2000 * MIB), Some(1500 * MIB), Some(250 * MIB))
    );
}

#[test]
fn the_region_is_part_of_the_memory_told_and_what_it_has_free_is_what_is_left() {
    let meminfo = meminfo(2048, 1024);
    let region = region(32 * GIB, 20 * GIB);
    let (total, in_use, reclaimable) = told(&meminfo, region);
    assert_eq!(total, Some(34 * GIB));
    assert_eq!(in_use, Some(14 * GIB), "the rest, that of Linux with it");
    assert_eq!(reclaimable, Some(0));
    assert_eq!(left(&meminfo, region), 20 * GIB);
}

#[test]
fn a_full_region_leaves_nothing_however_much_the_host_s_own_linux_has() {
    assert_eq!(left(&meminfo(64_000, 60_000), region(32 * GIB, 0)), 0);
}

#[test]
fn an_own_linux_that_is_short_takes_no_machine_however_much_the_region_has() {
    let region = region(32 * GIB, 32 * GIB);
    // 256 MiB that stay free, and 64 for what a machine takes beside its memory.
    let least = 320;
    assert_eq!(left(&meminfo(2048, least - 100), region), 0);
    assert_eq!(left(&meminfo(2048, least), region), 0);
    // A machine of 1 GiB needs 4 MiB of tables, and there are 8.
    assert_eq!(left(&meminfo(2048, least + 8), region), 2 * GIB);
    assert_eq!(left(&meminfo(2048, least + 128), region), 32 * GIB);
}

#[test]
fn a_region_is_promised_once_unless_the_configuration_says_more() {
    let whole = 48 * GIB;
    let of = |said| match promises_with(said, whole, region(32 * GIB, GIB)) {
        Overcommit::Times(times) => times * 48.0 / 32.0,
        Overcommit::Disabled => f64::INFINITY,
    };
    for (said, times) in [
        (None, 1.0),
        (Some(Overcommit::Times(1.0)), 1.0),
        (Some(Overcommit::Times(2.0)), 2.0),
        (Some(Overcommit::Times(3.5)), 3.5),
    ] {
        assert!(of(said) <= times, "{said:?}: never more than was said");
        assert!(of(said) > times - 0.001, "{said:?}: and hardly less");
    }
    assert_eq!(
        promises_with(Some(Overcommit::Disabled), whole, region(32 * GIB, GIB)),
        Overcommit::Disabled
    );
}

#[test]
fn without_a_region_the_ratio_is_the_configuration_s_or_two() {
    assert_eq!(promises_with(None, GIB, None), Overcommit::Times(2.0));
    assert_eq!(
        promises_with(Some(Overcommit::Times(1.5)), GIB, None),
        Overcommit::Times(1.5)
    );
}

#[test]
fn a_whole_that_has_no_region_in_it_is_not_held_to_one() {
    assert_eq!(
        promises_with(None, 32 * GIB, region(32 * GIB, GIB)),
        Overcommit::Times(2.0)
    );
}
