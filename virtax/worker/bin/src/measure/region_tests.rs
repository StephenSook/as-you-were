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
fn the_region_is_the_memory_told_and_what_it_has_free_is_what_is_left() {
    let region = region(32 * GIB, 20 * GIB);
    for meminfo in [meminfo(2048, 1024), meminfo(64_000, 60_000)] {
        let (total, in_use, reclaimable) = told(&meminfo, region);
        assert_eq!(
            total,
            Some(32 * GIB),
            "the same in the small second Linux after a crash"
        );
        assert_eq!(in_use, Some(12 * GIB));
        assert_eq!(reclaimable, Some(0));
    }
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
    // Each page of a machine costs 32 bytes there, so 1 GiB costs 8 MiB.
    assert_eq!(left(&meminfo(2048, least + 8), region), GIB);
    assert_eq!(left(&meminfo(2048, least + 128), region), 16 * GIB);
    assert_eq!(left(&meminfo(2048, least + 512), region), 32 * GIB);
}

#[test]
fn a_host_whose_own_memory_cannot_be_read_takes_no_machine() {
    let (total, in_use, _) = told("", region(32 * GIB, 20 * GIB));
    assert_eq!((total, in_use), (Some(32 * GIB), Some(32 * GIB)));
}

#[test]
fn an_old_answer_says_how_large_the_region_is_and_not_what_it_has_free() {
    let at = Instant::now();
    let heard = Heard {
        region: region(32 * GIB, 20 * GIB),
        at,
    };
    assert_eq!(holds(heard, at), heard.region);
    assert_eq!(holds(heard, at + 2 * EVERY), heard.region);
    assert_eq!(holds(heard, at + 4 * EVERY), region(32 * GIB, 0));
    let nothing = Heard { region: None, at };
    assert_eq!(holds(nothing, at + 4 * EVERY), None);
}

#[test]
fn a_region_is_promised_once_unless_the_configuration_says_more() {
    let region = region(32 * GIB, GIB);
    let twice = Overcommit::default();
    assert_eq!(
        promises_with(twice, false, region),
        Overcommit::Times(1.0),
        "nothing is written, so this is virtax's own ratio"
    );
    for written in [
        Overcommit::Times(1.0),
        twice,
        Overcommit::Times(3.5),
        Overcommit::Disabled,
    ] {
        assert_eq!(promises_with(written, true, region), written);
    }
}

#[test]
fn without_a_region_the_ratio_is_the_one_of_the_configuration() {
    for written in [false, true] {
        for ratio in [
            Overcommit::default(),
            Overcommit::Times(1.5),
            Overcommit::Disabled,
        ] {
            assert_eq!(promises_with(ratio, written, None), ratio);
        }
    }
}

#[test]
fn a_ratio_is_written_only_where_the_file_has_it() {
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("worker.toml");
    let mut write = |text: &str| {
        std::fs::write(&path, text).unwrap();
        ratio_written(&path)
    };
    assert!(write("[own]\nname = \"w\"\novercommit = 2.0\n"));
    assert!(write("[own]\novercommit = \"disabled\"\n"));
    assert!(!write("[own]\nname = \"w\"\n# overcommit = 2.0\n"));
    assert!(!write("overcommit = 2.0\n[own]\nname = \"w\"\n"));
    assert!(!write("[own"), "a file that nobody can read says nothing");
    assert!(!ratio_written(&folder.path().join("none.toml")));
}
