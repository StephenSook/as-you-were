//! What a server keeps over a crash of its Linux. One with a worker keeps machines. One that is only an ingress node has
//! none, and no module of virtax: it keeps the connections of all callers, which go through its network.

use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Keeps {
    Machines,
    Connections,
}

/// The image is made for one of them, and says in this file for which.
pub const FILE: &str = "keeps";
/// The same word for what goes on after the first program.
pub const VARIABLE: &str = "RAISE_KEEPS";

impl Keeps {
    pub fn read(text: &str) -> Result<Keeps, String> {
        match text.trim() {
            "machines" => Ok(Keeps::Machines),
            "connections" => Ok(Keeps::Connections),
            other => Err(format!("a server keeps machines or connections, not \"{other}\"")),
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Keeps::Machines => "machines",
            Keeps::Connections => "connections",
        }
    }
}

impl fmt::Display for Keeps {
    fn fmt(&self, to: &mut fmt::Formatter<'_>) -> fmt::Result {
        to.write_str(self.name())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_is_written_is_read() {
        for keeps in [Keeps::Machines, Keeps::Connections] {
            assert_eq!(Keeps::read(&format!("{keeps}\n")), Ok(keeps));
        }
        assert!(Keeps::read("").is_err());
        assert!(Keeps::read("machine").expect_err("a wrong word").contains("\"machine\""));
    }
}
