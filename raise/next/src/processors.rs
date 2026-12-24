//! The second Linux starts with one processor (`maxcpus=1`), because the others sleep where the dead Linux left them.
//! Every one has stopped when this program runs, so they are woken here: the machines and what brings them back need them.

use std::fs;
use std::path::Path;

pub const FOLDER: &str = "/sys/devices/system/cpu";

/// Wakes each processor that Linux does not use yet. The answer is how many run then, and why the others do not. One
/// that stays asleep takes speed from the machines and nothing else.
pub fn wake(folder: &Path) -> (usize, Vec<String>) {
    let number = |entry: fs::DirEntry| entry.file_name().to_str()?.strip_prefix("cpu")?.parse::<usize>().ok();
    let entries = match fs::read_dir(folder) {
        Ok(entries) => entries,
        Err(error) => return (1, vec![format!("{}: {error}", folder.display())]),
    };
    let mut numbers: Vec<usize> = entries.flatten().filter_map(number).collect();
    numbers.sort_unstable();
    let count = numbers.len();
    let mut asleep = Vec::new();
    for number in numbers {
        let switch = folder.join(format!("cpu{number}/online"));
        let runs = !switch.exists() || fs::read_to_string(&switch).is_ok_and(|now| now.trim() == "1");
        if !runs && let Err(error) = fs::write(&switch, "1") {
            asleep.push(format!("processor {number} does not wake: {error}"));
        }
    }
    (count - asleep.len(), asleep)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_processor_that_sleeps_is_woken_and_one_that_cannot_be_is_named() {
        let folder = std::env::temp_dir().join(format!("raise-next-processors-{}", std::process::id()));
        for name in ["cpu0", "cpu1", "cpu2", "cpu10", "cpufreq", "cpuidle"] {
            fs::create_dir_all(folder.join(name)).expect("a folder");
        }
        fs::write(folder.join("online"), "0\n").expect("written");
        // Not every Linux gives the first one a switch.
        fs::write(folder.join("cpu1/online"), "0\n").expect("written");
        fs::write(folder.join("cpu2/online"), "1\n").expect("written");
        fs::create_dir(folder.join("cpu10/online")).expect("a folder");
        let (run, asleep) = wake(&folder);
        let read = |name: &str| fs::read_to_string(folder.join(name)).expect("a switch").trim().to_owned();
        assert_eq!((read("cpu1/online"), read("cpu2/online"), read("online")), ("1".into(), "1".into(), "0".into()));
        fs::remove_dir_all(&folder).expect("removed");
        assert_eq!(run, 3);
        assert_eq!(asleep.len(), 1, "{asleep:?}");
        assert!(asleep[0].starts_with("processor 10 "), "{asleep:?}");
    }
}
