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
/// Where the front of an image has what is said of this server at each load.
const SAID: &str = "raise/";
/// Which drives the server's own system lies on. It is the one file there that the image brings along itself: `raise-next
/// image` writes it when the image is made.
pub const DRIVES: &str = "raise/next.json";
/// The same word for what goes on after the first program.
pub const VARIABLE: &str = "RAISE_KEEPS";

/// The first of an image's own files that would stand in the way of what is said at the load: Linux unpacks what comes
/// last over the rest, and the image comes last.
pub fn older<'a>(mut files: impl Iterator<Item = &'a str>) -> Option<&'a str> {
    files.find(|name| name.starts_with(SAID) && *name != DRIVES)
}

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

    #[test]
    fn an_image_brings_only_the_list_of_the_drives_along() {
        assert_eq!(older(["init", "keeps", "next", DRIVES].into_iter()), None);
        assert_eq!(older(["init", DRIVES, "raise/kvm", "raise/host"].into_iter()), Some("raise/kvm"));
        assert_eq!(older(["raise/next.json.old"].into_iter()), Some("raise/next.json.old"));
    }
}
