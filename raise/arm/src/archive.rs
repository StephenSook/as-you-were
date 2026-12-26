//! A few files in the form that the kernel unpacks before its first program (cpio, "newc").

use std::collections::BTreeMap;

pub fn pack(files: &[(&str, &[u8])]) -> Vec<u8> {
    pack_as(0o644, files)
}

/// The same with other rights for the files.
pub fn pack_as(rights: usize, files: &[(&str, &[u8])]) -> Vec<u8> {
    let mut out = Vec::new();
    let mut folders: Vec<&str> = files.iter().filter_map(|(name, _)| Some(name.rsplit_once('/')?.0)).collect();
    folders.dedup();
    let entries = folders
        .into_iter()
        .map(|name| (name, 0o040_755, &[][..]))
        .chain(files.iter().map(|(name, content)| (*name, 0o100_000 | rights, *content)))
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

/// The file of this name as the kernel will unpack it. None also when a part of the image cannot be read here.
pub fn find<'a>(image: &'a [u8], name: &str) -> Option<&'a [u8]> {
    files(image)?.remove(name)
}

/// Whether the kernel can start the file of this name: it is not empty, and there is a right to run it.
pub fn is_program(image: &[u8], name: &str) -> bool {
    let file = with_modes(image).and_then(|mut all| all.remove(name));
    file.is_some_and(|(mode, content)| mode & 0o111 != 0 && !content.is_empty())
}

/// Every file as the kernel will unpack it, and no folder: an image may be several archives, one after the other, and what
/// comes last counts. None when a part of the image cannot be read here, for example because it is packed.
pub fn files(image: &[u8]) -> Option<BTreeMap<&str, &[u8]>> {
    Some(with_modes(image)?.into_iter().map(|(name, (_, content))| (name, content)).collect())
}

fn with_modes(image: &[u8]) -> Option<BTreeMap<&str, (usize, &[u8])>> {
    const HEAD: usize = 110;
    /// Of a mode the part that says what it is, and a folder there (include/uapi/linux/stat.h).
    const KIND: usize = 0o170_000;
    const FOLDER: usize = 0o040_000;
    let (mut all, mut at) = (BTreeMap::new(), 0);
    while at < image.len() {
        // Zeros fill up the end of an archive.
        if image[at] == 0 {
            at += 1;
            continue;
        }
        let head = image.get(at..at + HEAD)?.strip_prefix(b"070701")?;
        let field = |number: usize| {
            let text = std::str::from_utf8(&head[8 * number..8 * number + 8]).ok()?;
            usize::from_str_radix(text, 16).ok()
        };
        let (mode, bytes, letters) = (field(1)?, field(6)?, field(11)?);
        let own = image.get(at + HEAD..at + HEAD + letters.checked_sub(1)?)?;
        let start = (at + HEAD + letters).next_multiple_of(4);
        let content = image.get(start..start.checked_add(bytes)?)?;
        // A name in other letters is none that we look for.
        if let Ok(own) = std::str::from_utf8(own) {
            let own = own.trim_start_matches("./");
            // The kernel walks to one of these as well, and here it would have another name than the file that it is.
            if own.starts_with('/')
                || own.split('/').any(|part| part == "..")
                || own.contains("//")
                || own.contains("/./")
            {
                return None;
            }
            if mode & KIND == FOLDER {
                all.remove(own);
            } else {
                all.insert(own, (mode, content));
            }
        }
        at = (start + bytes).next_multiple_of(4);
    }
    Some(all)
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
    fn the_last_file_of_a_name_is_found() {
        let one = pack(&[("raise/cards", b"one\n"), ("raise/keep", b"0x1 2 three")]);
        assert_eq!(find(&one, "raise/keep"), Some(&b"0x1 2 three"[..]));
        assert_eq!(find(&one, "raise/kee"), None);
        let mut two = one.clone();
        two.resize(two.len().next_multiple_of(512), 0);
        two.extend(pack(&[("./raise/keep", b"other")]));
        assert_eq!(find(&two, "raise/keep"), Some(&b"other"[..]));
        assert_eq!(find(&two, "raise/cards"), Some(&b"one\n"[..]));
        // Other ways to say the same place are found under its name, or the image counts as one that cannot be read.
        let more = |name: &str| [two.clone(), pack(&[(name, b"in another way")])].concat();
        assert_eq!(find(&more("././raise/keep"), "raise/keep"), Some(&b"in another way"[..]));
        for name in ["/raise/keep", "raise//keep", "raise/./keep", "raise/../raise/keep", ".//raise/keep"] {
            assert_eq!(files(&more(name)), None, "{name}");
        }
        two.extend(b"\x28\xb5\x2f\xfd packed");
        assert_eq!(find(&two, "raise/keep"), None);
        assert_eq!(find(&one[..one.len() / 2], "raise/cards"), None);
    }

    #[test]
    fn a_program_has_content_and_the_right_to_run() {
        let image = [
            pack_as(0o755, &[("init", b"first"), ("next", b""), ("later", b"right")]),
            pack_as(0o644, &[("list", b"words"), ("later", b"the last one counts")]),
        ]
        .concat();
        for (name, is) in [("init", true), ("next", false), ("list", false), ("later", false), ("none", false)] {
            assert_eq!(is_program(&image, name), is, "{name}");
        }
        assert!(!is_program(&image[..image.len() / 2], "init"));
    }

    #[test]
    fn a_folder_is_no_file_and_an_empty_file_is_one() {
        let one = pack(&[("bin/raise-net", b""), ("next", b"a program")]);
        // The end of an archive has a head too.
        let names = |image: &[u8]| {
            let all = files(image).expect("it can be read").into_keys();
            all.filter(|name| *name != "TRAILER!!!").map(str::to_owned).collect::<Vec<_>>()
        };
        assert_eq!(names(&one), ["bin/raise-net", "next"]);
        assert_eq!(find(&one, "bin/raise-net"), Some(&b""[..]));
        // The kernel puts a folder in the place of a file of that name.
        let two = [one, pack(&[("next/more", b"other")])].concat();
        assert_eq!(names(&two), ["bin/raise-net", "next/more"]);
    }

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
