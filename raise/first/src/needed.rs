//! The devices that the programs of machines open by name. In the second Linux only what this image has can give one,
//! and a machine whose device is missing cannot go on: that has to be known before the first of them is touched.

use std::path::Path;

const LIST: &str = include_str!("../../image/devices");

/// Each name in /dev and the kernel module that has it.
pub fn devices() -> impl Iterator<Item = (&'static str, &'static str)> {
    LIST.lines().filter(|line| !line.starts_with('#')).filter_map(|line| line.split_once(' '))
}

/// Has `load` load the module of each device that is not in `dev` yet, in the order of the list, and names the first one
/// that is missing even so.
pub fn provide(dev: &Path, load: impl Fn(&str) -> Result<(), String>) -> Result<(), String> {
    for (name, module) in devices() {
        let there = || dev.join(name).exists();
        if !there() {
            load(module)?;
        }
        if !there() {
            return Err(format!("there is no {}, which machines need", dev.join(name).display()));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    use std::cell::RefCell;
    use std::collections::BTreeSet;
    use std::fs;
    use std::path::PathBuf;

    /// Devices that every Linux has without a module, and folders.
    const USUAL: [&str; 7] = ["console", "fd", "kmsg", "null", "shm", "urandom", "zero"];

    fn sources(folder: &Path, all: &mut Vec<PathBuf>) {
        for entry in fs::read_dir(folder).expect("a folder").map(|entry| entry.expect("an entry").path()) {
            let name = entry.file_name().unwrap_or_default().to_string_lossy().into_owned();
            if entry.is_dir() && !["tests", "try", "target"].contains(&name.as_str()) {
                sources(&entry, all);
            } else if name.ends_with(".rs") && !name.ends_with("tests.rs") {
                all.push(entry);
            }
        }
    }

    #[test]
    fn the_list_has_every_device_that_the_programs_of_virtax_open() {
        let mut files = Vec::new();
        sources(&Path::new(env!("CARGO_MANIFEST_DIR")).join("../../virtax/worker"), &mut files);
        assert!(files.len() > 50, "only {} files", files.len());
        let mut opened = BTreeSet::new();
        for file in &files {
            let text = fs::read_to_string(file).expect("a source");
            for name in text.split("\"/dev/").skip(1).filter_map(|rest| rest.split_once('"')).map(|(name, _)| name) {
                opened.insert(name.to_owned());
            }
            // This crate has the name of its device in itself.
            if text.contains("vhost::vhost_kern") {
                opened.insert("vhost-net".to_owned());
            }
        }
        for name in USUAL {
            opened.remove(name);
        }
        let listed: BTreeSet<String> = devices().map(|(name, _)| name.to_owned()).collect();
        assert_eq!(listed, opened);
        // With virtax's own module something is written into kept memory, so everything else has to be there before.
        let modules: Vec<&str> = devices().map(|(_, module)| module).collect();
        let own = modules.iter().position(|module| *module == crate::host::NAME).expect("virtax's module");
        assert!(modules[own..].iter().all(|module| *module == crate::host::NAME), "{modules:?}");
    }

    #[test]
    fn a_device_that_no_module_brings_is_named() {
        let dev = std::env::temp_dir().join(format!("raise-dev-{}", std::process::id()));
        fs::create_dir_all(dev.join("net")).expect("a folder");
        let all: Vec<_> = devices().collect();
        assert!(all.len() >= 6);
        for name in ["kvm", "net/tun"] {
            fs::write(dev.join(name), "").expect("a device");
        }
        let loaded = RefCell::new(Vec::new());
        let brings = |not: &'static str| {
            let (dev, all, loaded) = (dev.clone(), all.clone(), &loaded);
            move |module: &str| {
                loaded.borrow_mut().push(module.to_owned());
                for (name, of) in &all {
                    if *of == module && *of != not {
                        fs::write(dev.join(name), "").expect("a device");
                    }
                }
                Ok(())
            }
        };
        let why = provide(&dev, brings("vhost_net")).expect_err("it is missing");
        assert_eq!(why, format!("there is no {}, which machines need", dev.join("vhost-net").display()));
        assert_eq!(provide(&dev, brings("")), Ok(()));
        // The ones that are there already are not loaded, and one module only once.
        assert_eq!(*loaded.borrow(), ["vhost_net", "vhost_net", "virtax_host"]);
        fs::remove_file(dev.join("vhost-net")).expect("removed");
        assert_eq!(provide(&dev, |_| Err("no such module".into())), Err("no such module".into()));
        fs::remove_dir_all(dev).expect("removed");
    }
}
