//! Whose monitor listens, for when the program that asks the monitors themselves does not get there.

use std::io::ErrorKind::{ConnectionRefused, NotFound};
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::time::{Duration, Instant};
use std::{fs, io};

use crate::limits;

/// Who listens takes a caller at once, unless others stand in line. A line that is full can stay so for ever.
const MOMENT: Duration = Duration::from_secs(1);

/// The machines with a monitor in this folder. Only one that is surely gone is left out, and a folder that cannot be read
/// is an error: it does not say that no machine runs. After `patience` it is not known of any other one that it is gone.
pub fn listening(folder: &Path, patience: Duration) -> io::Result<Vec<String>> {
    let begun = Instant::now();
    let sockets = match fs::read_dir(folder) {
        // No monitor was started yet.
        Err(error) if error.kind() == NotFound => return Ok(Vec::new()),
        sockets => sockets?,
    };
    let mut machines = Vec::new();
    for socket in sockets {
        let socket = socket?;
        let name = socket.file_name();
        let machine = name.to_str().and_then(|name| name.strip_prefix("raised-")?.strip_suffix(".sock"));
        let Some(machine) = machine else { continue };
        let (path, left) = (socket.path(), patience.saturating_sub(begun.elapsed()));
        let answer = limits::within(left.min(MOMENT), move || UnixStream::connect(path));
        let gone =
            answer.is_some_and(|taken| taken.is_err_and(|error| matches!(error.kind(), ConnectionRefused | NotFound)));
        if !gone {
            machines.push(machine.to_owned());
        }
    }
    Ok(machines)
}

#[cfg(test)]
mod tests {
    use std::os::unix::net::UnixListener;

    use super::*;

    const LONG: Duration = Duration::from_secs(60);

    #[test]
    fn only_a_monitor_that_is_surely_gone_does_not_count() -> io::Result<()> {
        let folder = std::env::temp_dir().join(format!("raise-monitors-{}", std::process::id()));
        assert!(listening(&folder, LONG)?.is_empty(), "no folder");
        fs::create_dir(&folder)?;
        let here = UnixListener::bind(folder.join("raised-web-1.sock"))?;
        drop(UnixListener::bind(folder.join("raised-web-2.sock"))?);
        let other = UnixListener::bind(folder.join("vmm.5.sock"))?;
        assert_eq!(listening(&folder, LONG)?, ["web-1"]);
        assert_eq!(listening(&folder, Duration::ZERO)?.len(), 2, "without time nobody is surely gone");
        drop((here, other));
        assert!(listening(&folder, LONG)?.is_empty(), "all have ended");
        assert!(listening(&folder.join("vmm.5.sock"), LONG).is_err(), "it is no folder");
        fs::remove_dir_all(&folder)
    }
}
