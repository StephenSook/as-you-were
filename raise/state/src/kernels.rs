//! The kernels whose KVM the reading of a record was tried with. A name found in another one says where something lies,
//! and not that it still means the same: so another one is refused, by its name, until it was tried too.

use crate::names::Build;

/// Release, then what the linker called the kernel, kvm and kvm_amd.
const TRIED: &[[&str; 4]] = &[
    // Ubuntu 24.04, linux-image-7.0.0-56-generic.
    [
        "7.0.0-56-generic",
        "b52107d44f2b94bf14679e3d25276c83a2597fe5",
        "178853d4bfdd7bd20119da7ecdfc31fc6afa3806",
        "5e839a7fe57fcb948ef3f509bfccdd712d526ecd",
    ],
    // Ubuntu 24.04, linux-image-7.0.0-44-generic.
    [
        "7.0.0-44-generic",
        "648896d33fd5f483940e127f812657f61bf372bd",
        "4ee072af9fbebf3f59c8928d24ef69a9b48281ae",
        "0c089c347a14476003987f3599034744ef965286",
    ],
    // Ubuntu 24.04, linux-image-6.17.0-42-generic.
    [
        "6.17.0-42-generic",
        "5429edbdd271a76964b996a2496fa2cc765938ec",
        "fb09d163750a43bf025cf4f1ca67938baacb7b27",
        "839c11c90a7792006322c22339d0d7407632272e",
    ],
];

/// From which of them to which other one a server went while its machines ran on (`raise patch`), one way and the other.
/// Two of them can each keep machines and still offer them something else on the same processor, and then none goes on.
const CHANGED: &[[&str; 2]] = &[["7.0.0-56-generic", "7.0.0-44-generic"]];

/// What of a server's Linux is told from another build, in the order of the table.
pub const PARTS: [&str; 3] = ["kernel", "kvm", "kvm_amd"];

pub fn check(build: &Build) -> Result<(), String> {
    compare(&build.release, [&build.vmlinux, &build.kvm, &build.kvm_amd].map(|id| Some(id.as_str())))
}

/// The same before the installation, when a module may not say yet which build it is: it is not compared then.
pub fn compare(release: &str, ids: [Option<&str>; 3]) -> Result<(), String> {
    let Some(tried) = TRIED.iter().find(|tried| tried[0] == release) else {
        return Err(format!("the state of a machine was never read on Linux {release}"));
    };
    for ((what, tried), is) in PARTS.iter().zip(&tried[1..]).zip(ids) {
        if let Some(is) = is.filter(|is| is != tried) {
            return Err(format!("the {what} of this Linux {release} is build {is}, and {tried} was tried"));
        }
    }
    Ok(())
}

/// Whether machines go on when a server goes over from one Linux to another. To the same one they do as after a crash.
pub fn may_change(from: &str, to: &str) -> Result<(), String> {
    compare(to, [None; 3])?;
    if from == to || CHANGED.contains(&[from, to]) || CHANGED.contains(&[to, from]) {
        return Ok(());
    }
    Err(format!("no server went over from Linux {from} to Linux {to} yet with machines on it"))
}

/// The kernels on which machines are kept, for a person.
pub fn tried() -> String {
    TRIED.iter().map(|tried| tried[0]).collect::<Vec<_>>().join(", ")
}

#[cfg(test)]
mod tests {
    use super::*;

    /// What a server says whose files are these: its release, and the builds of the kernel, kvm and kvm_amd.
    fn said(name: &str, release: &str, ids: [Option<&str>; 3]) -> Result<String, String> {
        let root = std::env::temp_dir().join(format!("raise-state-kernel-{name}-{}", std::process::id()));
        let put = |path: &str, bytes: &[u8]| {
            let path = root.join(path);
            std::fs::create_dir_all(path.parent().expect("a file in a folder")).expect("a folder");
            std::fs::write(path, bytes).expect("a file");
        };
        put("proc/sys/kernel/osrelease", format!("{release}\n").as_bytes());
        for (path, id) in crate::device::NOTES.iter().zip(ids) {
            let Some(id) = id else { continue };
            let bytes: Vec<u8> =
                (0..id.len()).step_by(2).map(|at| u8::from_str_radix(&id[at..at + 2], 16).expect("digits")).collect();
            let head = [4u32, bytes.len() as u32, 3].map(u32::to_le_bytes).concat();
            put(path, &[&head[..], b"GNU\0", &bytes].concat());
        }
        let said = crate::device::kernel(&root);
        std::fs::remove_dir_all(&root).expect("the folder of this test");
        said
    }

    #[test]
    fn a_server_is_told_before_the_installation_whether_its_kernel_was_tried() {
        let [release, ids @ ..] = TRIED[0];
        let all = ids.map(Some);
        let right = said("right", release, all).expect("the build that was tried");
        assert!(right.starts_with(&format!("{release} ")) && !right.contains("not compared"), "{right}");
        // Another build of the same line, and the line before it.
        for other in ["7.0.0-43-generic", "7.0.0-560-generic", "6.17.0-41-generic"] {
            let why = said("other", other, all).expect_err("another release");
            assert!(why.contains(&format!("never read on Linux {other}")) && why.contains(release), "{why}");
        }
        // The right name, and something else behind it.
        for (at, part) in PARTS.iter().enumerate() {
            let mut other = all;
            other[at] = Some("0123456789abcdef0123456789abcdef01234567");
            let why = said("ids", release, other).expect_err("another build");
            assert!(why.contains(&format!("the {part} of this Linux")) && why.contains("0123456789abcdef"), "{why}");
        }
        // A module that is not loaded says nothing yet. The kernel itself always does.
        let early = said("early", release, [all[0], all[1], None]).expect("nothing speaks against it");
        assert!(early.contains("kvm_amd is not loaded, so its build was not compared"), "{early}");
        said("silent", release, [None, all[1], all[2]]).expect_err("a kernel that does not say which build it is");
    }

    #[test]
    fn only_a_change_that_was_tried_is_made() {
        let [new, old, other] = ["7.0.0-56-generic", "7.0.0-44-generic", "6.17.0-42-generic"];
        for (from, to) in [(new, new), (new, old), (old, new), (other, other)] {
            assert_eq!(may_change(from, to), Ok(()), "{from} {to}");
        }
        for (from, to) in [(new, other), (other, old)] {
            assert!(may_change(from, to).expect_err("not tried").contains(&format!("from Linux {from} to Linux {to}")));
        }
        assert!(may_change(new, "7.0.0-57-generic").expect_err("unknown").contains("never read on Linux 7.0.0-57"));
        for pair in CHANGED.iter().flatten() {
            assert!(TRIED.iter().any(|tried| tried[0] == *pair), "{pair}");
        }
    }

    #[test]
    fn only_a_build_that_was_tried_is_taken() {
        let [release, vmlinux, kvm, kvm_amd] = TRIED[0].map(String::from);
        let build = Build { release, vmlinux, kvm, kvm_amd, ..Default::default() };
        assert_eq!(check(&build), Ok(()));
        let other = Build { release: "7.0.0-57-generic".into(), ..build.clone() };
        assert!(check(&other).expect_err("another release").contains("7.0.0-57-generic"));
        for (at, name) in ["kernel", "kvm", "kvm_amd"].into_iter().enumerate() {
            let mut other = build.clone();
            [&mut other.vmlinux, &mut other.kvm, &mut other.kvm_amd][at].replace_range(..1, "0");
            let error = check(&other).expect_err("another build");
            assert!(error.contains(&format!("the {name} of")), "{error}");
        }
    }
}
