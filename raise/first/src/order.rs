//! What the loader tells the first program, as words on the second Linux' command line.

use std::fmt;

/// `raise.still=<number>@<address> raise.boot=<boot id of the Linux that may crash>`
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Order {
    /// Which answers of the processors count, and where they lie (virtax/worker/kernel/c/still.h).
    pub number: u64,
    pub at: u64,
    pub boot: String,
}

/// The word that both kinds of servers have: a server without virtax's module has no answers of the processors.
const BOOT: &str = "raise.boot=";

/// The boot id of the Linux that may crash.
pub fn boot(line: &str) -> Result<&str, String> {
    word(line, BOOT)
}

/// The words for a server that has nothing but that.
pub fn boot_word(boot: &str) -> String {
    format!("{BOOT}{boot}")
}

fn word<'a>(line: &'a str, name: &str) -> Result<&'a str, String> {
    let mut found = line.split_whitespace().filter_map(|word| word.strip_prefix(name));
    match (found.next(), found.next()) {
        (Some(value), None) if !value.is_empty() => Ok(value),
        (Some(_), Some(_)) => Err(format!("the command line has {name} twice")),
        _ => Err(format!("the command line has no {name}")),
    }
}

impl Order {
    pub fn read(line: &str) -> Result<Order, String> {
        let still = word(line, "raise.still=")?;
        let (number, at) = still.split_once("@0x").ok_or(format!("raise.still={still} is not number@address"))?;
        let hex = |text| u64::from_str_radix(text, 16).map_err(|error| format!("raise.still={still}: {error}"));
        Ok(Order { number: hex(number)?, at: hex(at)?, boot: boot(line)?.into() })
    }
}

impl fmt::Display for Order {
    fn fmt(&self, to: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(to, "raise.still={:016x}@{:#x} {}", self.number, self.at, boot_word(&self.boot))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_is_written_is_read() {
        let order = Order { number: 0xab, at: 0x1_0000_0000, boot: "6f0c-1".into() };
        assert_eq!(order.to_string(), "raise.still=00000000000000ab@0x100000000 raise.boot=6f0c-1");
        assert_eq!(Order::read(&format!("quiet {order} maxcpus=1")), Ok(order));
        assert_eq!(boot(&format!("quiet {} maxcpus=1", boot_word("6f0c-1"))), Ok("6f0c-1"));
    }

    #[test]
    fn what_is_missing_is_named() {
        for (line, reason) in [
            ("quiet raise.boot=x", "no raise.still="),
            ("raise.still=1@0x2", "no raise.boot="),
            ("raise.still=1 raise.boot=x", "not number@address"),
            ("raise.still=z@0x2 raise.boot=x", "invalid digit"),
            ("raise.still=1@0x2 raise.still=1@0x3 raise.boot=x", "twice"),
        ] {
            let error = Order::read(line).expect_err(line);
            assert!(error.contains(reason), "{line}: {error}");
        }
    }
}
