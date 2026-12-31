//! What a second kernel finds in the kept region after the first one crashed:
//! `made` makes the machines of one case and crashes the kernel, or has it go
//! over to the next one on purpose (the cases `change`); `found`, in the kernel
//! that starts then, says whether they are there as they were. `before` is run
//! there before the module is loaded. try/crash runs one case in one VM;
//! VIRTAX_CRASH_CASE names it.

mod batch;
mod busy;
mod cases;
mod full;
mod harm;
mod machine;
mod merges;
mod steps;
mod sums;
mod ten;

fn case() -> cases::Case {
    let name = std::env::var("VIRTAX_CRASH_CASE").expect("try/crash names the case");
    cases::all()
        .into_iter()
        .find(|case| case.name == name)
        .unwrap_or_else(|| panic!("no case is called {name}"))
}

#[test]
#[ignore = "crashes the kernel it runs on: only in a VM (try/crash)"]
fn made() {
    let case = case();
    // What a case gives back stays open: its memory is taken and mapped, as a vmm has it.
    let _open = (case.made)();
    println!("virtax-try: {} is made", case.name);
    let step = std::env::var("VIRTAX_CRASH_AT").unwrap_or_default();
    if !step.is_empty() {
        println!("virtax-try: {} steps of the case", cases::passed());
        let counts = step.rsplit(':').next() == Some("0");
        assert!(counts, "the case is over and passed no step {step}");
    }
    // SAFETY: waits until the console has all of it; the crash would cut it off.
    unsafe { libc::tcdrain(libc::STDOUT_FILENO) };
    if case.name.starts_with("change") {
        panic!("no change to the next kernel: {:?}", harm::change());
    }
    std::fs::write("/proc/sysrq-trigger", "c").expect("the kernel can be crashed");
}

#[test]
#[ignore = "needs the kernel that starts after `made` (try/crash)"]
fn before() {
    (case().before)();
}

#[test]
#[ignore = "needs the kernel that starts after `made` (try/crash)"]
fn found() {
    let case = case();
    println!("\nvirtax-crash: {}: found {}", case.name, (case.found)());
}

#[test]
#[ignore = "needs the host module loaded, and that nothing writes what it has"]
fn sums() {
    sums::print();
}
