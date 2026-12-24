//! A watchdog is a clock in the hardware that restarts the server when nobody winds it for a while. The dead Linux
//! winds it no more, so the second one has to take it over at once, or the server restarts with the machines on it.

use std::fs;
use std::path::Path;

pub const SYS: &str = "/sys";

/// How a watchdog calls itself, and its driver. When one of these drivers loads and finds its watchdog running, it
/// stops it or has the kernel wind it from then on.
const KNOWN: [(&str, &str); 4] = [
    ("HPE iLO2+ HW Watchdog Timer", "hpwdt"),
    ("SP5100 TCO timer", "sp5100_tco"),
    ("i6300ESB timer", "i6300esb"),
    ("iTCO_wdt", "iTCO_wdt"),
];
/// Linux' own, which is no hardware and ends with it.
const SOFTWARE: &str = "Software Watchdog";

/// The drivers that the second Linux has to load, and every watchdog that would strike all the same.
pub fn drivers(sys: &Path) -> (Vec<&'static str>, Vec<String>) {
    let (mut drivers, mut reasons) = (Vec::new(), Vec::new());
    for entry in fs::read_dir(sys.join("class/watchdog")).into_iter().flatten().flatten() {
        let read = |name: &str| fs::read_to_string(entry.path().join(name)).unwrap_or_default().trim().to_owned();
        let identity = read("identity");
        match KNOWN.iter().find(|(name, _)| *name == identity) {
            Some((_, driver)) => drivers.push(*driver),
            None if identity == SOFTWARE || read("state") == "inactive" => {}
            None => {
                reasons.push(format!("the watchdog \"{identity}\" runs, and how to stop it after a crash is not known"))
            }
        }
    }
    // This one shows itself nowhere.
    if sys.join("module/ipmi_watchdog").exists() {
        reasons.push("the module ipmi_watchdog is loaded, and whether its watchdog runs cannot be seen".into());
    }
    drivers.sort_unstable();
    drivers.dedup();
    reasons.sort();
    (drivers, reasons)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_watchdog_has_a_driver_or_a_reason() {
        let sys = std::env::temp_dir().join(format!("raise-watchdogs-{}", std::process::id()));
        for (number, (identity, state)) in [
            ("iTCO_wdt", "inactive"),
            ("i6300ESB timer", "active"),
            ("Software Watchdog", "active"),
            ("Somebody's", "inactive"),
        ]
        .into_iter()
        .enumerate()
        {
            let folder = sys.join(format!("class/watchdog/watchdog{number}"));
            fs::create_dir_all(&folder).expect("a folder");
            fs::write(folder.join("identity"), format!("{identity}\n")).expect("written");
            fs::write(folder.join("state"), format!("{state}\n")).expect("written");
        }
        let quiet = drivers(&sys);
        fs::write(sys.join("class/watchdog/watchdog3/state"), "active\n").expect("written");
        fs::create_dir_all(sys.join("module/ipmi_watchdog")).expect("a folder");
        let loud = drivers(&sys);
        fs::remove_dir_all(&sys).expect("removed");
        assert_eq!(quiet, (vec!["i6300esb", "iTCO_wdt"], vec![]));
        assert_eq!(loud.0, quiet.0);
        assert_eq!(loud.1.len(), 2);
        assert!(loud.1.iter().any(|reason| reason.contains("\"Somebody's\" runs")), "{:?}", loud.1);
        assert_eq!(drivers(Path::new("/nowhere")), (vec![], vec![]));
    }
}
