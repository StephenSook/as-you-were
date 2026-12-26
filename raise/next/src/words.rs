//! The last words of the Linux that died, kept for whoever wants to know why it did (`raise status`). They are in its
//! memory, so they have to be read before that is given away.

use raise_dead::words::{self, Word};
use serde::Serialize;
use std::fs::File;
use std::io::Write;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

pub const FILE: &str = "/keep/raise/words.json";

#[derive(Serialize)]
struct Words<'a> {
    /// The boot id of the Linux that died.
    boot: &'a str,
    /// Its own words for what it died of, or null when it said none.
    reason: Option<String>,
    lines: Vec<String>,
}

/// The reason, and all of it in the file.
pub fn keep(boot: &str) -> Result<Option<String>, String> {
    write(Path::new(FILE), boot, &words::last()?)
}

/// What a kernel writes into its log can name what others on this server do, so only root reads it.
fn write(path: &Path, boot: &str, said: &[Word]) -> Result<Option<String>, String> {
    let lines = said.iter().map(|word| {
        let micros = word.at / 1000;
        format!("[{:>5}.{:06}] {}", micros / 1_000_000, micros % 1_000_000, word.text)
    });
    let words = Words { boot, reason: words::reason(said), lines: lines.collect() };
    let write = || -> std::io::Result<()> {
        let new = path.with_extension("new");
        // One that a crash left behind has its old rights.
        if new.exists() {
            std::fs::remove_file(&new)?;
        }
        let mut file = File::options().write(true).create_new(true).mode(0o600).open(&new)?;
        file.write_all(&serde_json::to_vec(&words)?)?;
        file.sync_all()?;
        std::fs::rename(&new, path)
    };
    write().map_err(|error| format!("{}: {error}", path.display()))?;
    Ok(words.reason)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;

    #[test]
    fn the_words_are_kept_as_the_kernel_shows_them_and_for_root_alone() {
        let path = std::env::temp_dir().join(format!("raise-next-words-{}.json", std::process::id()));
        std::fs::write(path.with_extension("new"), "left by a crash").expect("written");
        let words = [(14_900_000_123, "Kernel panic - not syncing: planted"), (14_900_001_999, "---[ end \"x\" ]---")];
        let words = words.map(|(at, text)| Word { at, text: text.into() });
        let reason = write(&path, "linux-a", &words).expect("written");
        assert_eq!(reason.as_deref(), Some("Kernel panic - not syncing: planted"));
        let read: serde_json::Value = serde_json::from_slice(&std::fs::read(&path).expect("the file")).expect("json");
        assert_eq!((&read["boot"], &read["reason"]), (&"linux-a".into(), &reason.into()));
        assert_eq!(read["lines"][0], "[   14.900000] Kernel panic - not syncing: planted");
        assert_eq!(read["lines"][1], "[   14.900001] ---[ end \"x\" ]---");
        assert_eq!(std::fs::metadata(&path).expect("the file").permissions().mode() & 0o777, 0o600);
        std::fs::remove_file(&path).expect("removed");
        assert!(write(Path::new("/proc/none/words.json"), "a", &[]).is_err_and(|why| why.contains("/proc/none")));
    }
}
