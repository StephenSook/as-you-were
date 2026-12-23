// SPDX-License-Identifier: Apache-2.0
use std::{env, process::Command};
fn main() {
    println!("cargo:rerun-if-changed=c/verbs.c");
    if env::var_os("CARGO_FEATURE_VERBS").is_none() {
        return;
    }
    let dir = env::var("OUT_DIR").unwrap();
    let obj = format!("{dir}/verbs.o");
    assert!(
        Command::new("cc")
            .args([
                "-std=gnu11",
                "-O2",
                "-fPIC",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-c",
                "c/verbs.c",
                "-o",
                &obj
            ])
            .status()
            .unwrap()
            .success()
    );
    assert!(
        Command::new("ar")
            .args(["crs", &format!("{dir}/libcard.a"), &obj])
            .status()
            .unwrap()
            .success()
    );
    println!("cargo:rustc-link-search=native={dir}");
    println!("cargo:rustc-link-lib=static=card");
    println!("cargo:rustc-link-lib=ibverbs");
}
