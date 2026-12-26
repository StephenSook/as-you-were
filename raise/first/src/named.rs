//! Which Linux this is, for whoever reads the server's console. The second Linux starts with `quiet`, because each
//! line on a serial port takes milliseconds in which the machines stand still. So it says nothing of itself there, and
//! two crashes of one server would look like one.

use std::fs::OpenOptions;
use std::io::Read;
use std::os::unix::fs::OpenOptionsExt;

/// The lines of the kernel's own log that name it and how it was started.
const NAMES: [&str; 2] = ["Linux version ", "Kernel command line: "];

/// The kernel's own log so far, a record each.
pub fn log() -> Result<Vec<String>, String> {
    const LOG: &str = "/dev/kmsg";
    let mut log = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(LOG)
        .map_err(|error| format!("{LOG}: {error}"))?;
    // One read gives one record, and there is an error at the end of them.
    let mut record = vec![0; 8192];
    let records = std::iter::from_fn(|| match log.read(&mut record) {
        Ok(size @ 1..) => Some(String::from_utf8_lossy(&record[..size]).into_owned()),
        _ => None,
    });
    Ok(records.collect())
}

/// Those lines out of the records of `/dev/kmsg`, as the kernel would have written them on the console.
pub fn lines<'a>(records: impl Iterator<Item = &'a str>) -> Vec<String> {
    let line = |record: &'a str| {
        // "priority,number,microseconds,flags;text", and lines with a space in front that say more about it.
        let (head, text) = record.split_once(';')?;
        let text = text.lines().next()?;
        let since: u64 = head.split(',').nth(2)?.parse().ok()?;
        let own = NAMES.iter().any(|name| text.starts_with(name));
        own.then(|| format!("[{:5}.{:06}] {text}", since / 1_000_000, since % 1_000_000))
    };
    records.filter_map(line).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_kernel_names_itself_as_on_the_console() {
        let records = [
            "5,0,0,-;Linux version 7.0.0-56-generic (builder) #56 SMP\n",
            "6,1,0,-;BIOS-provided physical RAM map:\n SUBSYSTEM=acpi\n",
            "5,150,6526,-;Kernel command line: elfcorehdr=0x1df000000 quiet; panic=-1\n",
            "4,900,1234567,-;somebody says: Linux version 1\n",
            "without a head",
        ];
        assert_eq!(
            lines(records.into_iter()),
            [
                "[    0.000000] Linux version 7.0.0-56-generic (builder) #56 SMP",
                "[    0.006526] Kernel command line: elfcorehdr=0x1df000000 quiet; panic=-1",
            ]
        );
    }
}
