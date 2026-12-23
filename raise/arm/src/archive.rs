//! A few files in the form that the kernel unpacks before its first program (cpio, "newc").

pub fn pack(files: &[(&str, &[u8])]) -> Vec<u8> {
    let mut out = Vec::new();
    let mut folders: Vec<&str> = files.iter().filter_map(|(name, _)| Some(name.rsplit_once('/')?.0)).collect();
    folders.dedup();
    let entries = folders
        .into_iter()
        .map(|name| (name, 0o040_755, &[][..]))
        .chain(files.iter().map(|(name, content)| (*name, 0o100_644, *content)))
        .chain([("TRAILER!!!", 0, &[][..])]);
    for (number, (name, mode, content)) in entries.enumerate() {
        out.extend(b"070701");
        for field in [number + 1, mode, 0, 0, 1, 0, content.len(), 0, 0, 0, 0, name.len() + 1, 0] {
            out.extend(format!("{field:08x}").bytes());
        }
        out.extend(name.bytes());
        out.push(0);
        pad(&mut out);
        out.extend(content);
        pad(&mut out);
    }
    out
}

fn pad(out: &mut Vec<u8>) {
    out.resize(out.len().next_multiple_of(4), 0);
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::process::{Command, Stdio};

    #[test]
    fn cpio_unpacks_it() {
        let folder = std::env::temp_dir().join(format!("raise-pack-{}", std::process::id()));
        std::fs::create_dir(&folder).expect("a new folder");
        let packed = pack(&[("raise/cards", b"one\n"), ("raise/keep", b"0x1 2 three")]);
        let mut cpio = Command::new("cpio")
            .args(["-idmu", "--quiet"])
            .current_dir(&folder)
            .stdin(Stdio::piped())
            .spawn()
            .expect("cpio");
        cpio.stdin.take().expect("its input").write_all(&packed).expect("written");
        assert!(cpio.wait().expect("its end").success());
        assert_eq!(std::fs::read(folder.join("raise/cards")).expect("cards"), b"one\n");
        assert_eq!(std::fs::read(folder.join("raise/keep")).expect("keep"), b"0x1 2 three");
        std::fs::remove_dir_all(&folder).expect("removed");
    }
}
