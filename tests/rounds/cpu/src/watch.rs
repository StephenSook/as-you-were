//! Only on this branch: what KVM of the second Linux does with the machine, for a look at one that hardly runs.

use std::collections::BTreeMap;
use std::ffi::CString;
use std::fs;
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::time::Duration;

const AT: &str = "/sys/kernel/tracing";

fn put(file: &str, text: &str) {
    if let Err(error) = fs::write(Path::new(AT).join(file), text) {
        println!("round: look: {file}: {error}");
    }
}

pub fn begin() {
    let [kind, at] = ["tracefs", AT].map(|text| CString::new(text).expect("no zero in it"));
    // SAFETY: texts that end; a file system that is mounted already stays.
    unsafe { libc::mount(kind.as_ptr(), at.as_ptr(), kind.as_ptr(), 0, std::ptr::null()) };
    put("buffer_size_kb", "8192");
    put("events/kvmmmu/kvm_mmu_set_spte/enable", "1");
}

fn lines() -> Vec<String> {
    fs::File::open(Path::new(AT).join("trace")).map_or_else(|_| Vec::new(), |file| {
        BufReader::new(file).lines().map_while(Result::ok).filter(|line| !line.starts_with('#')).collect()
    })
}

fn after<'a>(line: &'a str, word: &str) -> &'a str {
    line.split_once(word).map_or("", |(_, rest)| rest.split_whitespace().next().unwrap_or(""))
}

/// How the machine's pages are mapped: the lowest bits of the entries, of which 3 to 5 are the kind of memory on Intel.
fn entries() {
    let mut seen: BTreeMap<(u64, u64, String), u32> = BTreeMap::new();
    for line in lines() {
        if let Ok(entry) = u64::from_str_radix(after(&line, " spte "), 16) {
            *seen.entry((entry >> 30 & 0x3f_ffff, entry & 0xff, after(&line, " level ").to_owned())).or_default() += 1;
        }
    }
    for ((place, low, level), count) in seen {
        println!("round: look: GiB {place} low bits {low:#04x} memory type {} level {level}: {count}", low >> 3 & 7);
    }
}

/// What the processors of the machine do for 200 ms, counted, and with `all` the first lines of it.
fn exits(all: bool) {
    put("trace", "");
    put("events/kvm/enable", "1");
    std::thread::sleep(Duration::from_millis(200));
    put("events/kvm/enable", "0");
    let lines = lines();
    let mut seen: BTreeMap<String, u32> = BTreeMap::new();
    for line in &lines {
        let what = line.split_whitespace().skip(3).collect::<Vec<_>>();
        let name = what.iter().find(|word| word.starts_with("kvm_") && word.ends_with(':')).copied().unwrap_or("other");
        let thread = line.split_whitespace().next().unwrap_or("");
        let why = if name == "kvm_exit:" { after(line, " reason ") } else { "" };
        *seen.entry(format!("{thread} {name} {why}")).or_default() += 1;
    }
    for (what, count) in seen {
        println!("round: look: in 200 ms {count} times {what}");
    }
    for line in lines.iter().take(if all { 260 } else { 0 }) {
        println!("round: look: {line}");
    }
}

/// How many frames went through each card, and how the server's network stands.
fn network() {
    for card in fs::read_dir("/sys/class/net").into_iter().flatten().flatten() {
        let count = |name: &str| {
            let text = fs::read_to_string(card.path().join("statistics").join(name)).unwrap_or_default();
            format!("{name} {}", text.trim())
        };
        let counts = ["rx_packets", "rx_dropped", "rx_errors", "tx_packets", "tx_dropped", "tx_errors"].map(count);
        println!("round: look: card {:?}: {}", card.file_name(), counts.join(", ") + &fs::read_to_string(card.path().join("address")).map(|mac| format!(", address {}", mac.trim())).unwrap_or_default());
    }
    for arguments in ["neigh show", "route show", "-o address show"] {
        let said = std::process::Command::new("ip").args(arguments.split(' ')).output();
        let said = said.map_or_else(|error| error.to_string(), |said| String::from_utf8_lossy(&said.stdout).into_owned());
        for line in said.lines() {
            println!("round: look: ip {arguments}: {line}");
        }
    }
    for (file, word) in [("/proc/net/snmp", "Ip:"), ("/proc/interrupts", ""), ("/proc/net/softnet_stat", "")] {
        for line in fs::read_to_string(file).unwrap_or_default().lines().filter(|line| line.starts_with(word)) {
            println!("round: look: {file}: {line}");
        }
    }
}

pub fn end(stands: bool) {
    network();
    put("events/kvmmmu/kvm_mmu_set_spte/enable", "0");
    entries();
    exits(stands);
}
