//! Whether a second Linux stands ready behind this host's own, to run its
//! machines on should that crash. Whoever loads it looks at this host again
//! and again and writes down what is lacking, in the file that [`SAYS`] names.
//! Whether any is loaded at all, the kernel is asked.

use std::path::{Path, PathBuf};
use std::time::Duration;

use anyhow::Context as _;
use serde::Deserialize;

/// The environment variable that names the file. Without it nothing is asked.
pub const SAYS: &str = "VIRTAX_PROTECTED";
/// Whether the kernel holds a second Linux, whoever loaded it.
const LOADED: &str = "/sys/kernel/kexec_crash_loaded";
/// The seconds since this Linux started, sleep included.
const UP: &str = "/proc/uptime";
const BOOT: &str = "/proc/sys/kernel/random/boot_id";
/// How old what the file says may be: longer than whoever writes it ever
/// takes from one look to the next.
const OLD: Duration = Duration::from_secs(300);
/// How far apart two readings of the time since the start may be.
const TICK: Duration = Duration::from_secs(1);

/// Where this host says what its second Linux lacks.
#[derive(Debug, Clone)]
pub struct SecondLinux {
    pub says: PathBuf,
    pub loaded: PathBuf,
    pub up: PathBuf,
    /// The boot id of the Linux this worker runs in.
    pub boot: String,
}

/// What the file says. It is written whole, in place of the one before.
#[derive(Deserialize)]
struct Says {
    /// The boot id of the Linux it speaks of.
    boot: String,
    /// When it was found out, in milliseconds since that Linux started.
    at_ms: u64,
    /// One line for each reason; none when it is ready.
    lacks: Vec<String>,
    /// Whether only a restart of this host makes it ready again.
    #[serde(default)]
    restart: bool,
}

impl SecondLinux {
    pub fn from_environment() -> anyhow::Result<Option<Self>> {
        let Some(says) = std::env::var_os(SAYS) else {
            return Ok(None);
        };
        anyhow::ensure!(!says.is_empty(), "{SAYS} is set and names no file");
        let boot = read(Path::new(BOOT))?;
        Ok(Some(Self {
            says: says.into(),
            loaded: LOADED.into(),
            up: UP.into(),
            boot: boot.trim().to_owned(),
        }))
    }

    /// Why a crash of this host would end its machines. What is not known
    /// counts as lacking.
    pub fn lacks(&self) -> Vec<String> {
        self.known().unwrap_or_else(|why| {
            vec![format!(
                "whether this server is ready for a crash is not known: {why}"
            )]
        })
    }

    /// What this host lacks for a crash, or why that is not known.
    pub fn known(&self) -> Result<Vec<String>, String> {
        match self.said().map(|says| says.lacks) {
            Err(why) => Err(format!("{why:#}")),
            Ok(lacks) if !lacks.is_empty() => Ok(lacks),
            Ok(_) => match self.is_loaded() {
                Err(why) => Err(format!("{why:#}")),
                Ok(true) => Ok(Vec::new()),
                Ok(false) => Ok(vec![
                    "this server has no second Linux loaded any more".into(),
                ]),
            },
        }
    }

    /// Whether it is known that only a restart of this host makes it ready.
    pub fn needs_a_restart(&self) -> bool {
        self.said().is_ok_and(|says| says.restart)
    }

    /// What the file says of now.
    fn said(&self) -> anyhow::Result<Says> {
        let file = self.says.display();
        anyhow::ensure!(
            self.says.try_exists().unwrap_or(true),
            "nothing has looked at that on this server since its Linux started (no {file})"
        );
        let says: Says = serde_json::from_str(&read(&self.says)?)
            .with_context(|| format!("{file} does not read"))?;
        anyhow::ensure!(
            says.boot == self.boot,
            "{file} is of a Linux that ran before"
        );
        let (up, at) = (self.up()?, Duration::from_millis(says.at_ms));
        // What is written now may be a tick ahead of what `UP` says.
        anyhow::ensure!(
            at <= up + TICK,
            "{file} is of a time that this Linux has not come to"
        );
        let ago = up.saturating_sub(at);
        anyhow::ensure!(
            ago <= OLD,
            "whoever looks at that has not looked for {} minutes",
            ago.as_secs() / 60
        );
        Ok(says)
    }

    /// What the kernel says of it. A file that does not read, or says anything
    /// else, is no no.
    fn is_loaded(&self) -> anyhow::Result<bool> {
        let loaded = read(&self.loaded)?;
        match loaded.trim() {
            "1" => Ok(true),
            "0" => Ok(false),
            _ => anyhow::bail!("{} says neither 0 nor 1", self.loaded.display()),
        }
    }

    fn up(&self) -> anyhow::Result<Duration> {
        let text = read(&self.up)?;
        let seconds = text.split_whitespace().next().unwrap_or_default().parse();
        let up = seconds
            .ok()
            .and_then(|up| Duration::try_from_secs_f64(up).ok());
        up.with_context(|| format!("{} names no time", self.up.display()))
    }
}

fn read(path: &Path) -> anyhow::Result<String> {
    std::fs::read_to_string(path).with_context(|| format!("{} does not read", path.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    const HERE: &str = "11111111-1111-4111-8111-111111111111";
    const OTHER: &str = "22222222-2222-4222-8222-222222222222";
    const NOT_KNOWN: &str = "whether this server is ready for a crash is not known: ";

    /// What a host lacks whose file says `says`, `up` seconds after its Linux
    /// started.
    fn lacks(says: Option<&str>, loaded: Option<&str>, up: &str) -> Vec<String> {
        let folder = tempfile::tempdir().unwrap();
        let at = |name: &str| folder.path().join(name);
        for (name, text) in [("says", says), ("loaded", loaded), ("up", Some(up))] {
            if let Some(text) = text {
                std::fs::write(at(name), text).unwrap();
            }
        }
        let linux = SecondLinux {
            says: at("says"),
            loaded: at("loaded"),
            up: at("up"),
            boot: HERE.into(),
        };
        let lacks = linux.lacks();
        // Who tells the two apart is told the same.
        match linux.known() {
            Ok(known) => assert_eq!(known, lacks),
            Err(why) => assert_eq!(lacks, [format!("{NOT_KNOWN}{why}")]),
        }
        lacks
    }

    fn says(boot: &str, at_ms: u64, lacks: &str) -> String {
        format!(r#"{{"boot":"{boot}","at_ms":{at_ms},"lacks":{lacks},"more":1}}"#)
    }

    #[test]
    fn a_host_is_ready_only_when_its_file_and_its_kernel_say_so() {
        let ready = says(HERE, 1_000_000, "[]");
        for up in ["1000.00 7.00\n", "1299.99 7.00\n", "999.99 7.00\n"] {
            assert_eq!(lacks(Some(&ready), Some("1\n"), up), [""; 0], "{up}");
        }
        let lacks_one = lacks(Some(&ready), Some("0\n"), "1000.00 7.00\n");
        assert_eq!(
            lacks_one,
            ["this server has no second Linux loaded any more"]
        );
        let two = says(HERE, 1_000_000, r#"["a card is unknown","no room"]"#);
        for loaded in ["0\n", "1\n"] {
            let lacks = lacks(Some(&two), Some(loaded), "1000.00 7.00\n");
            assert_eq!(lacks, ["a card is unknown", "no room"]);
        }
    }

    /// What the kernel does not say is not that it has none.
    #[test]
    fn a_kernel_that_does_not_say_is_not_known_and_no_no() {
        let ready = says(HERE, 1_000_000, "[]");
        for (loaded, why) in [
            (None, "loaded does not read"),
            (Some(""), "loaded says neither 0 nor 1"),
            (Some("yes\n"), "loaded says neither 0 nor 1"),
        ] {
            let lacks = lacks(Some(&ready), loaded, "1000.00 7.00\n");
            assert_eq!(lacks.len(), 1);
            assert!(
                lacks[0].starts_with(NOT_KNOWN) && lacks[0].contains(why),
                "{lacks:?}"
            );
        }
    }

    #[test]
    fn what_a_host_does_not_say_of_now_is_not_known() {
        let ready = says(HERE, 1_000_000, "[]");
        let other = says(OTHER, 1_000_000, "[]");
        let without_time = format!(r#"{{"boot":"{HERE}","lacks":[]}}"#);
        for (says, up, why) in [
            (
                None,
                "1000.00 7.00\n",
                "nothing has looked at that on this server since its Linux started",
            ),
            (Some(""), "1000.00 7.00\n", "says does not read"),
            (Some(&*without_time), "1000.00 7.00\n", "says does not read"),
            (
                Some(&*other),
                "1000.00 7.00\n",
                "of a Linux that ran before",
            ),
            (Some(&*ready), "1360.01 7.00\n", "not looked for 6 minutes"),
            (Some(&*ready), "998.99 7.00\n", "has not come to"),
            (Some(&*ready), "\n", "up names no time"),
        ] {
            let lacks = lacks(says, Some("1\n"), up);
            assert_eq!(lacks.len(), 1);
            assert!(
                lacks[0].starts_with(NOT_KNOWN) && lacks[0].contains(why),
                "{lacks:?}"
            );
        }
    }
}
