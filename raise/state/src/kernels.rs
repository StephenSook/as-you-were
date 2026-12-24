//! The kernels whose KVM the reading of a record was tried with. A name found in another one says where something lies,
//! and not that it still means the same: so another one is refused, by its name, until it was tried too.

use crate::names::Build;

/// Release, then what the linker called the kernel, kvm and kvm_amd.
const TRIED: &[[&str; 4]] = &[[
    // Ubuntu 24.04, linux-image-7.0.0-56-generic.
    "7.0.0-56-generic",
    "b52107d44f2b94bf14679e3d25276c83a2597fe5",
    "178853d4bfdd7bd20119da7ecdfc31fc6afa3806",
    "5e839a7fe57fcb948ef3f509bfccdd712d526ecd",
]];

pub fn check(build: &Build) -> Result<(), String> {
    let Some(tried) = TRIED.iter().find(|tried| tried[0] == build.release) else {
        return Err(format!("the state of a machine was never read on Linux {}", build.release));
    };
    for (what, tried, is) in
        [("kernel", tried[1], &build.vmlinux), ("kvm", tried[2], &build.kvm), ("kvm_amd", tried[3], &build.kvm_amd)]
    {
        if tried != is {
            return Err(format!("the {what} of this Linux {} is build {is}, and {tried} was tried", build.release));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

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
