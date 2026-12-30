//! The command line of the second Linux. It is made here and nowhere else.

use raise_first::order::{self, Order};
use std::{fs, path::Path};

/// Longer ones are cut off by the kernel, which puts one more word in front.
const LONGEST: usize = 2000;
const BORDER: u64 = 128 << 20;

/// What the second Linux gets as the running one has it: the same areas of memory, the same consoles, and the words
/// that change how the hardware is seen.
const SAME: [&str; 10] =
    ["memmap", "console", "acpi", "iommu", "intel_iommu", "amd_iommu", "pci", "tsc", "clocksource", "no-kvmclock"];

/// The words that change what the processor can do, or how Linux guards against its faults, which KVM passes on to
/// machines. Whatever is missing here shows as a difference when the second Linux compares.
const PROCESSOR: [&str; 47] = [
    "clearcpuid",
    "fred",
    "gather_data_sampling",
    "ibt",
    "indirect_target_selection",
    "l1d_flush",
    "l1tf",
    "mds",
    "mem_encrypt",
    "mitigations",
    "mmio_stale_data",
    "no5lvl",
    "nofsgsbase",
    "noinvpcid",
    "nopcid",
    "nopku",
    "nopti",
    "nosgx",
    "nosmap",
    "nosmep",
    "nosmt",
    "nospec_store_bypass_disable",
    "nospectre_bhb",
    "nospectre_v1",
    "nospectre_v2",
    "nousershstk",
    "nox2apic",
    "noxsave",
    "noxsaveopt",
    "noxsaves",
    "pti",
    "reg_file_data_sampling",
    "retbleed",
    "setcpuid",
    "sev",
    "smt",
    "spec_rstack_overflow",
    "spec_store_bypass_disable",
    "spectre_bhi",
    "spectre_v2",
    "spectre_v2_user",
    "split_lock_detect",
    "srbds",
    "tsa",
    "tsx",
    "tsx_async_abort",
    "vmscape",
];

/// maxcpus=1: with nr_cpus=1 the other processors could never be brought back later. kho=off: it would look for memory
/// that an orderly change of kernels hands over. irdma: Ubuntu loads it by itself for a card that has it, and it takes
/// 2.7 GiB for each port. cloud-init: at each start it can ask the provider for the network by a DHCP client of its own,
/// and then it takes away the routes that were put back. What it wrote for netplan stays in force. libahci: some SATA cards
/// want their drives started one after the other, and then Linux looks at one port after the other, 0.3 s each, and the
/// server's own system waits for that. After a crash the drives run already. iommu=soft: a card that names only memory below
/// 4 GiB gets its data copied, which a kernel that wakes below that sees no need for, and later it takes the dead one's
/// memory above. no_ipi_broadcast=1: a crash stops the other processors each by its number, and only those that run. By a
/// broadcast it also reaches the one that sleeps since the crash before. Without this word the usual restart of a virtual
/// server with UEFI hung after two crashes in a row. no_timer_check: Linux wants to see some ticks of the board's old timer
/// (IRQ 0) before it goes on, and ends itself when none come while an IOMMU passes on the interrupts (`check_timer` in
/// arch/x86/kernel/apic/io_apic.c). After a second crash on processor 0 a real server gave none, twice: an interrupt of
/// the dead Linux held them back, and only the first program ends that one (raise/first/src/apic.rs). Later Linux goes by
/// each processor's own timer, which it measures by the ACPI timer and not by those ticks. In a virtual server of KVM it
/// leaves that look out by itself. The last two: a second Linux that fails starts the server again.
const OWN: &str = "maxcpus=1 kho=off module_blacklist=irdma cloud-init=disabled libahci.ignore_sss=1 iommu=soft no_ipi_broadcast=1 \
                   no_timer_check reset_devices quiet oops=panic panic=-1";

/// A driver can hang while the server restarts. Without this word the kernel stops most watchdogs before the drivers.
pub const STRIKES: &str = "watchdog.stop_on_reboot=0";

/// On a server with UEFI the firmware's list names a place in memory where the loader of the server's first Linux wrote down
/// where that one's image lies. A later Linux would look there too and write 16 zeros over it, whoever has that memory by
/// now (`efi_config_parse_tables` in drivers/firmware/efi/efi.c). It does not look when it was told of an image before. This
/// word tells it of one that begins nowhere. Its own image it finds where its loader says, and that counts before this word.
pub const NOWHERE: &str = "initrdmem=0,1";

/// How fast the time counter runs, and that nobody has to measure it. The kernel has no other word for the second.
pub const RATE: &str = "tsc_early_khz=";
const RATE_KNOWN: &str = "tsc_known_freq";
/// The kernel reads no more of one word than this.
const LONGEST_WORD: usize = 127;

/// Linux asks each place of up to 255 buses for a card, to find a bus that the firmware does not name. On a real server
/// that takes a few milliseconds. On a virtual one each question stops the processor, and all of them take as long as a
/// third of the way to the first program. With this word it goes by what the firmware names.
const ONLY_NAMED: &str = "pci=lastbus=0";

/// The running line with that word, where the running Linux is on a virtual server and found no other bus. One that a
/// person has set stays.
pub fn on_known_buses(running: &str, cpuinfo: &str, devices: &Path) -> String {
    let set = running.split_whitespace().any(|word| word.starts_with("pci=") && word.contains("lastbus="));
    let is_virtual = cpuinfo
        .lines()
        .any(|line| line.starts_with("flags") && line.split_whitespace().any(|flag| flag == "hypervisor"));
    if !set && is_virtual && all_named(devices) {
        format!("{} {ONLY_NAMED}", running.trim_end())
    } else {
        running.into()
    }
}

/// Whether the firmware has named each first bus that is there. False when that cannot be seen.
fn all_named(devices: &Path) -> bool {
    let Ok(entries) = fs::read_dir(devices) else { return false };
    let mut some = false;
    for entry in entries {
        let Ok(entry) = entry else { return false };
        if entry.file_name().as_encoded_bytes().starts_with(b"pci") {
            some = true;
            if !entry.path().join("firmware_node").exists() {
                return false;
            }
        }
    }
    some
}

/// The areas as the installer wrote them down (/var/lib/raise/areas). A server without machines has no region for them.
#[derive(Debug, PartialEq, Eq)]
pub struct Areas {
    pub region: Option<(u64, u64)>,
    pub keep: (u64, u64),
    pub keep_id: String,
}

impl Areas {
    pub fn read(text: &str) -> Result<Areas, String> {
        let value = |name: &str| {
            text.lines()
                .find_map(|line| line.strip_prefix(name)?.strip_prefix('='))
                .map(|value| value.trim_matches('\''))
                .ok_or(format!("{name} is not written down"))
        };
        let number = |name| {
            let value = value(name)?;
            bytes(value).ok_or(format!("{name}={value} is no number"))
        };
        Ok(Areas {
            region: Some((number("REGION_AT")?, number("REGION_SIZE")?)).filter(|(_, size)| *size != 0),
            keep: (number("KEEP_AT")?, number("KEEP_SIZE")?),
            keep_id: value("KEEP_ID")?.into(),
        })
    }
}

/// A number as the kernel reads it: 1024M, 4G, 0x100000000.
fn bytes(word: &str) -> Option<u64> {
    let (number, shift) = match word.char_indices().last()? {
        (end, unit @ ('K' | 'M' | 'G' | 'T' | 'k' | 'm' | 'g' | 't')) => {
            (&word[..end], 10 * (1 + "kmgt".find(unit.to_ascii_lowercase())?))
        }
        _ => (word, 0),
    };
    let value = match number.strip_prefix("0x") {
        Some(hex) => u64::from_str_radix(hex, 16).ok()?,
        None => number.parse().ok()?,
    };
    value.checked_mul(1 << shift)
}

/// The words of a command line that change the processor, as they stand there.
pub fn switches(running: &str) -> Vec<String> {
    let mine = |word: &&str| {
        let name = word.split('=').next().unwrap_or_default();
        PROCESSOR.contains(&name) || word.starts_with("kvm")
    };
    running.split_whitespace().filter(mine).map(str::to_owned).collect()
}

/// The areas on a command line that have the kind `mark`: '$' is left alone, '!' is a disk.
fn marked(line: &str, mark: char) -> Vec<(u64, u64)> {
    line.split_whitespace()
        .filter_map(|word| word.strip_prefix("memmap="))
        .flat_map(|areas| areas.split(','))
        .filter_map(|area| area.split_once(mark))
        .filter_map(|(size, at)| Some((bytes(at)?, bytes(size)?)))
        .collect()
}

/// The words that give the second Linux the rate of the time counter as this one has it, in kHz. Each Linux measures it
/// anew and finds another one, by some millionths, and a clock of a machine that has run for days goes on with that
/// error. The first word alone counts only until the kernel measures again, a second later. Of several `setcpuid` only
/// the last one counts. No words when the kernel would not read all of them.
fn rate_words(running: &str, rate: u32) -> Option<String> {
    let given = running.split_whitespace().filter_map(|word| word.strip_prefix("setcpuid=")).next_back();
    let mut flags: Vec<&str> = given.unwrap_or_default().split(',').filter(|flag| !flag.is_empty()).collect();
    if !flags.contains(&RATE_KNOWN) {
        flags.push(RATE_KNOWN);
    }
    let flags = flags.join(",");
    (flags.len() <= LONGEST_WORD).then(|| format!("{RATE}{rate} setcpuid={flags}"))
}

/// What the first program has to know of the Linux that may crash.
pub enum Told {
    /// Where virtax's module writes down which processors stopped.
    Answers(Order),
    /// Only its boot id, on a server without that module.
    Boot(String),
}

/// Makes it from the running Linux' own line. Both must have the same areas: what only one of them leaves alone, the
/// other one overwrites.
pub fn line(running: &str, areas: &Areas, told: &Told, rate: Option<u32>) -> Result<String, String> {
    let region = areas.region.map(|region| ("kept region", '$', region));
    for (what, mark, area) in region.into_iter().chain([("kept disk", '!', areas.keep)]) {
        let (at, size) = area;
        if !marked(running, mark).contains(&area) {
            return Err(format!(
                "this Linux does not run with the {what} of {size} bytes at {at:#x} on its command line: restart it"
            ));
        }
        if at % BORDER != 0 || size % BORDER != 0 || size == 0 {
            return Err(format!("the {what} at {at:#x} does not start and end on a border of 128 MiB"));
        }
    }
    let told = match (told, areas.region) {
        (Told::Answers(order), Some((at, size))) if (at..at + size).contains(&order.at) => order.to_string(),
        (Told::Answers(_), Some((at, size))) => {
            return Err(format!(
                "the module's kept region is not the one of {size} bytes at {at:#x} that was set aside"
            ));
        }
        (Told::Answers(_), None) => return Err("no kept region was set aside for the machines of this server".into()),
        (Told::Boot(boot), _) => order::boot_word(boot),
    };
    let same = running
        .split_whitespace()
        .filter(|word| SAME.contains(&word.split('=').next().unwrap_or_default()))
        // Otherwise the line grew with each crash.
        .filter(|word| !OWN.split(' ').any(|own| own == *word))
        .map(str::to_owned);
    let rate = rate.and_then(|rate| rate_words(running, rate));
    let switches = switches(running).into_iter().filter(|word| rate.is_none() || !word.starts_with("setcpuid="));
    let own = [Some(OWN.into()), Some(STRIKES.into()), Some(NOWHERE.into()), rate.clone(), Some(told)];
    let line = same.chain(switches).chain(own.into_iter().flatten()).collect::<Vec<_>>().join(" ");
    if line.len() > LONGEST {
        return Err(format!("the command line of the second Linux has {} letters, more than {LONGEST}", line.len()));
    }
    Ok(line)
}

#[cfg(test)]
mod tests {
    use super::*;

    const AREAS: &str = "REGION_AT=0x100000000\nREGION_SIZE=1073741824\nKEEP_AT=0x140000000\nKEEP_SIZE=1073741824\nKEEP_ID=8a6f\nSECOND_MIB=512\n";
    const RUNNING: &str = "BOOT_IMAGE=/boot/vmlinuz root=UUID=1 ro memmap=1024M$0x100000000 memmap=1024M!0x140000000 \
        crashkernel=512M console=tty1 console=ttyS0,115200 quiet nr_cpus=4 amd_iommu=on kvm_amd.avic=0 mitigations=off \
        nosmt panic=30";
    const KHZ: Option<u32> = Some(2_994_374);

    fn answers(number: u64, at: u64, boot: &str) -> Told {
        Told::Answers(Order { number, at, boot: boot.into() })
    }

    fn order() -> Told {
        answers(1, 0x1_0000_0000, "b")
    }

    fn areas() -> Areas {
        Areas::read(AREAS).expect("areas")
    }

    #[test]
    fn the_whole_line() {
        assert_eq!(
            line(RUNNING, &areas(), &order(), KHZ).as_deref(),
            Ok("memmap=1024M$0x100000000 memmap=1024M!0x140000000 console=tty1 console=ttyS0,115200 amd_iommu=on \
                kvm_amd.avic=0 mitigations=off nosmt maxcpus=1 kho=off module_blacklist=irdma cloud-init=disabled \
                libahci.ignore_sss=1 iommu=soft no_ipi_broadcast=1 no_timer_check reset_devices quiet oops=panic panic=-1 \
                watchdog.stop_on_reboot=0 initrdmem=0,1 tsc_early_khz=2994374 setcpuid=tsc_known_freq raise.still=0000000000000001@0x100000000 raise.boot=b")
        );
    }

    #[test]
    fn the_line_of_a_third_linux_is_that_of_the_second() {
        let second = line(RUNNING, &areas(), &order(), KHZ).expect("a line");
        // The kernel puts the place of the dead one's memory in front of it, which is no place in the next one.
        let running = format!("elfcorehdr=0x50000000 {second}");
        let next = answers(2, 0x1_0000_0000, "c");
        let third = line(&running, &areas(), &next, KHZ).expect("a line");
        assert_eq!(third, second.replace("=0000000000000001@", "=0000000000000002@").replace("boot=b", "boot=c"));
    }

    #[test]
    fn each_linux_after_a_crash_stops_the_others_one_by_one() {
        for word in ["", " no_ipi_broadcast=0", " no_ipi_broadcast=1"] {
            let running = format!("{RUNNING}{word}");
            let second = line(&running, &areas(), &order(), KHZ).expect("a line");
            let third = line(&second, &areas(), &answers(2, 0x1_0000_0000, "c"), KHZ).expect("a line");
            for made in [second, third] {
                let words: Vec<&str> = made.split(' ').filter(|word| word.starts_with("no_ipi_broadcast")).collect();
                assert_eq!(words, ["no_ipi_broadcast=1"], "beside{word}");
            }
        }
    }

    #[test]
    fn no_linux_after_a_crash_waits_for_the_ticks_of_the_board_s_timer() {
        for word in ["", " no_timer_check"] {
            let second = line(&format!("{RUNNING}{word}"), &areas(), &order(), KHZ).expect("a line");
            let third = line(&second, &areas(), &answers(2, 0x1_0000_0000, "c"), KHZ).expect("a line");
            for made in [second, third] {
                assert_eq!(made.split(' ').filter(|word| *word == "no_timer_check").count(), 1, "beside{word}: {made}");
            }
        }
    }

    #[test]
    fn cloud_init_stays_out_of_every_second_linux() {
        for word in ["", " cloud-init=enabled", " cloud-init=disabled"] {
            let made = line(&format!("{RUNNING}{word}"), &areas(), &order(), KHZ).expect("a line");
            let words: Vec<&str> = made.split(' ').filter(|word| word.starts_with("cloud-init")).collect();
            assert_eq!(words, ["cloud-init=disabled"], "beside{word}");
        }
    }

    #[test]
    fn only_a_virtual_server_whose_buses_are_all_named_goes_by_the_names() {
        let devices = std::env::temp_dir().join(format!("raise-buses-{}", std::process::id()));
        let named = |bus: &str| fs::create_dir_all(devices.join(bus).join("firmware_node")).expect("a folder");
        let of = |running: &str, flags: &str| on_known_buses(running, &format!("flags\t\t: fpu {flags}\n"), &devices);
        assert_eq!(of("ro quiet\n", "hypervisor"), "ro quiet\n", "nothing says which buses there are");
        named("pci0000:00");
        fs::create_dir_all(devices.join("system")).expect("a folder");
        assert_eq!(of("ro quiet\n", "hypervisor"), "ro quiet pci=lastbus=0");
        assert_eq!(of("ro pci=noaer", "hypervisor"), "ro pci=noaer pci=lastbus=0");
        assert_eq!(of("ro quiet", "svm"), "ro quiet", "a real server");
        for set in ["ro pci=lastbus=0 quiet", "ro pci=noaer,lastbus=0x40"] {
            assert_eq!(of(set, "hypervisor"), set);
        }
        fs::create_dir_all(devices.join("pci0000:80")).expect("a folder");
        assert_eq!(of("ro quiet", "hypervisor"), "ro quiet", "one is not named");
        fs::remove_dir_all(&devices).expect("take it away");

        let running = format!("{RUNNING} {ONLY_NAMED}");
        let second = line(&running, &areas(), &order(), KHZ).expect("a line");
        assert_eq!(second.matches(ONLY_NAMED).count(), 1, "{second}");
    }

    #[test]
    fn an_area_that_is_not_in_force_is_refused() {
        for (from, to, reason) in [
            ("memmap=1024M$0x100000000", "", "kept region of 1073741824 bytes at 0x100000000"),
            ("memmap=1024M!0x140000000", "memmap=1024M!0x150000000", "kept disk of 1073741824 bytes at 0x140000000"),
            ("memmap=1024M!", "memmap=512M!", "kept disk"),
            ("1024M$0x1", "1024M!0x1", "kept region"),
        ] {
            let error = line(&RUNNING.replace(from, to), &areas(), &order(), KHZ).expect_err(from);
            assert!(error.contains(reason), "{from}: {error}");
        }
        let both = RUNNING.replace(" memmap=1024M!0x140000000", ",1G!0x140000000");
        assert!(line(&both, &areas(), &order(), KHZ).is_ok(), "one word may name two areas");
    }

    #[test]
    fn another_region_of_the_module_is_refused() {
        for at in [0xff_ffff_f000, 0x1_4000_0000, 0] {
            let error = line(RUNNING, &areas(), &answers(1, at, "b"), KHZ).expect_err("another place");
            assert!(error.contains("not the one of 1073741824 bytes at 0x100000000"), "{at:#x}: {error}");
        }
    }

    #[test]
    fn a_server_without_machines_has_only_a_kept_disk() {
        let text = AREAS.replace("REGION_AT=0x100000000\nREGION_SIZE=1073741824", "REGION_AT=0x0\nREGION_SIZE=0x0");
        let areas = Areas::read(&text).expect("areas");
        assert_eq!(areas.region, None);
        let running = RUNNING.replace("memmap=1024M$0x100000000 ", "");
        let made = line(&running, &areas, &Told::Boot("b".into()), None).expect("a line");
        assert!(made.starts_with("memmap=1024M!0x140000000 console=tty1 "), "{made}");
        assert!(
            made.ends_with(" panic=-1 watchdog.stop_on_reboot=0 initrdmem=0,1 raise.boot=b")
                && !made.contains("raise.still="),
            "{made}"
        );
        assert!(line(&running, &areas, &order(), None).expect_err("machines").contains("no kept region"));
        let without = running.replace("memmap=1024M!0x140000000", "");
        assert!(line(&without, &areas, &Told::Boot("b".into()), None).expect_err("no disk").contains("kept disk"));
    }

    #[test]
    fn borders_and_length() {
        let odd = Areas { region: Some((0x1_0100_0000, 1 << 30)), ..areas() };
        let running = RUNNING.replace("$0x100000000", "$0x101000000");
        assert!(line(&running, &odd, &order(), KHZ).expect_err("odd").contains("128 MiB"));
        let long = format!("{RUNNING} pci={}", "x".repeat(LONGEST));
        assert!(line(&long, &areas(), &order(), KHZ).expect_err("long").contains("letters"));
    }

    #[test]
    fn one_word_has_every_flag_that_is_set() {
        let running = format!("{RUNNING} setcpuid=1 no-kvmclock setcpuid=umip,17");
        let made = line(&running, &areas(), &order(), Some(5)).expect("a line");
        assert!(made.contains(" no-kvmclock ") && made.contains(" tsc_early_khz=5 "), "{made}");
        assert_eq!(made.matches("setcpuid=").count(), 1);
        assert!(made.contains(" setcpuid=umip,17,tsc_known_freq "), "{made}");
        let long = format!("{RUNNING} setcpuid={}", "1,".repeat(60));
        let made = line(&long, &areas(), &order(), Some(5)).expect("a line");
        assert!(made.contains(" setcpuid=1,1,") && !made.contains(RATE), "all of it or nothing: {made}");
        let made = line(&running, &areas(), &order(), None).expect("a line");
        assert!(made.contains(" setcpuid=umip,17 ") && !made.contains(RATE), "{made}");
    }

    #[test]
    fn numbers_as_the_kernel_reads_them() {
        assert_eq!(bytes("4G"), Some(4 << 30));
        assert_eq!(bytes("0x10M"), Some(16 << 20));
        assert_eq!(bytes("512"), Some(512));
        assert_eq!(bytes(""), None);
        assert_eq!(bytes("G"), None);
        assert_eq!(bytes("99999999T"), None);
        assert!(Areas::read("REGION_AT=1\n").expect_err("short").contains("REGION_SIZE"));
        assert!(Areas::read(&AREAS.replace("1073741824", "many")).expect_err("no number").contains("many"));
    }
}
