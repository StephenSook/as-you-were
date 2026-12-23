use std::any::Any;
use std::io::Read;
use std::os::fd::AsRawFd;

use virtax_host_module::{Control, PAGE};

use crate::machine::{Machine, bytes};

/// One case: `made` makes what is there at the crash and gives back what must
/// stay open until then; `found` looks at it afterwards and says what it saw.
pub(crate) struct Case {
    pub(crate) name: &'static str,
    pub(crate) made: fn() -> Box<dyn Any>,
    pub(crate) found: fn() -> String,
}

pub(crate) fn all() -> Vec<Case> {
    vec![Case {
        name: "held-past-the-module",
        made: held_past_the_module,
        found: held_past_the_module_found,
    }]
}

fn control() -> Control {
    Control::open().expect("the host module is loaded")
}

/// What became of the region the module was given.
fn state() -> String {
    std::fs::read_to_string("/sys/module/virtax_host/parameters/keep_state")
        .expect("the host module is loaded")
        .trim()
        .to_owned()
}

fn unload() {
    // SAFETY: a name that ends in a zero byte and no flags.
    let answer = unsafe { libc::syscall(libc::SYS_delete_module, c"virtax_host".as_ptr(), 0) };
    assert_eq!(answer, 0, "{}", std::io::Error::last_os_error());
}

/// Loads the module as try/crash loaded it before.
fn load() {
    let module = std::fs::File::open("/virtax_host.ko").expect("try/crash put it there");
    let mut parameters = std::fs::read("/parameters").expect("try/crash put them there");
    parameters.retain(|byte| *byte != b'\n');
    parameters.push(0);
    // SAFETY: an open file and a text that ends in a zero byte.
    let answer = unsafe {
        libc::syscall(
            libc::SYS_finit_module,
            module.as_raw_fd(),
            parameters.as_ptr(),
            0,
        )
    };
    assert_eq!(answer, 0, "{}", std::io::Error::last_os_error());
}

const HELD: u64 = 64;

/// The module goes while a pipe holds pages of the region: the region stays
/// mapped, and in use for a second kernel too. Nothing that the kernel still
/// has of it may lie in the module's own memory.
fn held_past_the_module() -> Box<dyn Any> {
    let machine = Machine::made(&control(), "held", HELD, &[]);
    for index in 0..HELD {
        machine.write(index, "held", 1);
    }
    let mut pipe = machine.through_a_pipe(HELD);
    machine.gone(&control());
    unload();
    let named = std::fs::read_to_string("/proc/iomem").expect("the kernel lists its memory");
    assert!(
        named.lines().any(|line| {
            line.trim_start().starts_with("100000000-") && line.ends_with(" : virtax kept region")
        }),
        "the region is still there, by its name: {named}"
    );
    for index in 0..HELD / 2 {
        let mut page = vec![0; PAGE as usize];
        pipe.read_exact(&mut page).expect("the pipe has it");
        assert!(page == bytes("held", index, 1), "page {index} in the pipe");
    }
    load();
    let again = state();
    assert!(
        again.ends_with("something else has it"),
        "it is not used again while a page of it is held: {again}"
    );
    unload();
    Box::new(pipe)
}

fn held_past_the_module_found() -> String {
    let state = state();
    assert!(
        state.ends_with("had machines' pages in it"),
        "a region that something held pages of was not in use for the next kernel: {state}"
    );
    format!("the region still in use after its module went with {HELD} of its pages in a pipe")
}
