//! Stops a machine's processor at a chosen place of an access.

use std::fs::File;
use std::time::{Duration, Instant};

use virtax_vmm::keep::access::BEGUN;
use virtax_vmm::proto::kept::Exit;

use crate::crash::{Frozen, KVMIO, named, page_of, read, registers_of, threads, traced, waited};

/// The first processor's thread by its name.
const FIRST: &str = "virtax-cpu-0";
const PATIENCE: Duration = Duration::from_secs(20);
const RUN: u64 = (KVMIO << 8) | 0x80;

/// Where the first processor's thread is stopped.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Place {
    /// KVM has given the access to the vmm, which has not begun it.
    Given,
    /// The vmm has carried the access out, and is about to have KVM go on.
    CarriedOut,
}

/// An access that is waited for.
#[derive(Debug, Clone, Copy)]
pub struct Wanted {
    pub port: bool,
    pub write: bool,
    pub place: u64,
}

/// A vmm whose first processor stands at a place, while all else of it runs.
pub struct Halted {
    process: libc::pid_t,
    thread: libc::pid_t,
    /// The access it stands at.
    pub access: Exit,
}

impl Halted {
    /// Stops the first processor's thread at `place` of an access that is
    /// `wanted`.
    pub fn at(process: u32, wanted: Wanted, place: Place) -> Self {
        let process = libc::pid_t::try_from(process).unwrap();
        let thread = threads(process)
            .into_iter()
            .find(|thread| {
                let name = std::fs::read_to_string(format!("/proc/{process}/task/{thread}/comm"));
                name.is_ok_and(|name| name.trim_end() == FIRST)
            })
            .expect("the first processor has a thread");
        let memory = File::open(format!("/proc/{process}/mem")).unwrap();
        let page = page_of(process, 0);
        let seen = libc::PTRACE_O_TRACESYSGOOD.cast_unsigned() as usize;
        traced(libc::PTRACE_SEIZE, thread, 0, seen);
        traced(libc::PTRACE_INTERRUPT, thread, 0, 0);
        let mut status = waited(thread);
        let since = Instant::now();
        loop {
            assert!(since.elapsed() < PATIENCE, "{wanted:?} never comes");
            let signal = libc::WSTOPSIG(status);
            if signal == libc::SIGTRAP | 0x80 {
                let registers = registers_of(thread);
                let call = registers.orig_rax.cast_signed();
                if call == libc::SYS_ioctl && registers.rsi == RUN {
                    let enters = registers.rax.cast_signed() == -i64::from(libc::ENOSYS);
                    let access = named(&read(&memory, page, 0x2000));
                    let begun = access.reason & BEGUN == BEGUN;
                    let here = match place {
                        Place::Given => registers.rax == 0 && !begun,
                        Place::CarriedOut => enters && begun,
                    };
                    let is = (access.port, access.write, access.place);
                    if here && is == (wanted.port, wanted.write, wanted.place) {
                        return Self {
                            process,
                            thread,
                            access,
                        };
                    }
                }
            }
            // A signal of the vmm's own goes on to it; what stands for the
            // stop itself does not.
            let own = status >> 16 == 0 && signal != libc::SIGTRAP | 0x80;
            let signal = if own { signal } else { 0 };
            let signal = usize::try_from(signal).unwrap();
            traced(libc::PTRACE_SYSCALL, thread, 0, signal);
            status = waited(thread);
        }
    }

    /// Stops the rest of the vmm too.
    pub fn freeze(self) -> Frozen {
        Frozen::with(self.process, vec![self.thread])
    }
}
