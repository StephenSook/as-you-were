use super::*;

const MIB: u64 = 1 << 20;
const GIB: u64 = 1 << 30;

fn told(memory_total: u64, in_use: u64) -> Usage {
    Usage {
        load: 0.0,
        cpu: 0.0,
        memory: 0.0,
        cpus: 4,
        memory_total,
        memory_in_use: Some(in_use),
        memory_reclaimable: Some(0),
        memory_put_away: Some(3 * GIB),
        put_away_room: Some(5 * GIB),
        disk: Some(100 * GIB),
        disk_used: Some(GIB),
        disk_unpushed: None,
        disk_cached: None,
        pinned: Vec::new(),
    }
}

/// The entry of a worker that told `memory_total` and `in_use`.
fn entry(memory_total: u64, in_use: u64) -> Member {
    Member {
        cpus: Some(4),
        memory_total: Some(memory_total),
        memory_in_use: Some(in_use),
        memory_reclaimable: Some(0),
        ..Member::default()
    }
}

#[test]
fn an_entry_that_says_what_was_told_is_right() {
    for (total, in_use) in [(GIB, 0), (GIB, 700 * MIB), (64 * GIB, 64 * GIB)] {
        assert_eq!(off(&entry(total, in_use), &told(total, in_use)), None);
    }
}

#[test]
fn an_entry_is_off_from_a_sixty_fourth_of_the_region_on_and_from_one_gib_of_a_large_one() {
    for (total, step) in [(GIB, 16 * MIB), (4 * GIB, 64 * MIB), (256 * GIB, GIB)] {
        let used = total / 2;
        for near in [used - step, used, used + step] {
            assert_eq!(off(&entry(total, near), &told(total, used)), None);
        }
        for far in [used - step - 1, used + step + 1] {
            let written = off(&entry(total, far), &told(total, used)).expect("it is off");
            assert_eq!(written.memory_in_use, Some(used));
        }
    }
}

#[test]
fn that_a_region_is_empty_or_not_empty_any_more_is_always_written_down() {
    assert!(off(&entry(GIB, 4096), &told(GIB, 0)).is_some());
    assert!(off(&entry(GIB, 0), &told(GIB, 4096)).is_some());
}

/// A server that virtax ran on before it had a region.
#[test]
fn an_entry_with_the_size_and_the_use_of_the_whole_server_is_off_in_both() {
    let before = Member {
        memory_reclaimable: Some(485_494_784),
        ..entry(5_151_420_416, 794_775_552)
    };
    let region = 1_023_410_176;
    let written = Capacity {
        cpus: 4,
        memory_total: region,
        memory_in_use: Some(0),
        memory_reclaimable: Some(0),
        ..Capacity::default()
    };
    assert_eq!(off(&before, &told(region, 0)), Some(written.clone()));
    let sized = Member {
        memory_total: Some(region),
        ..before
    };
    assert_eq!(off(&sized, &told(region, 0)), Some(written.clone()));
    let used = Member {
        memory_in_use: Some(0),
        ..sized
    };
    assert_eq!(
        off(&used, &told(region, 0)),
        Some(written),
        "what could be reclaimed is off alone"
    );
}

#[test]
fn an_entry_with_other_processors_or_without_a_use_is_off_and_nothing_told_is_no_word() {
    let other = Member {
        cpus: Some(3),
        ..entry(GIB, 0)
    };
    assert_eq!(
        off(&other, &told(GIB, 0)).map(|written| written.cpus),
        Some(4)
    );
    let none = Member {
        memory_in_use: None,
        ..entry(GIB, 0)
    };
    assert!(off(&none, &told(GIB, 0)).is_some());
    let silent = Usage {
        memory_in_use: None,
        memory_reclaimable: None,
        ..told(GIB, 0)
    };
    assert_eq!(off(&entry(GIB, 700 * MIB), &silent), None);
}

#[test]
fn what_the_cluster_took_is_not_sent_again_until_the_entry_showed_it() {
    let taken = Taken::default();
    let first = off(&entry(GIB, 0), &told(GIB, 700 * MIB));
    assert!(first.is_some());
    assert_eq!(taken.due(first.clone()), first);
    assert_eq!(
        taken.due(first.clone()),
        first,
        "the cluster has not taken it yet, so it is sent again"
    );
    taken.taken(first.clone().unwrap());
    for _ in 0..100 {
        assert_eq!(taken.due(first.clone()), None);
    }
    let other = off(&entry(GIB, 0), &told(GIB, 300 * MIB));
    assert_eq!(taken.due(other.clone()), other, "another number is sent");
    assert_eq!(taken.due(None), None);
    assert_eq!(taken.due(first.clone()), first, "the entry was right since");
}
