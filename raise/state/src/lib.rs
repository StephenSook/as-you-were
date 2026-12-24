//! What the crash path wrote down of the machines' processors, interrupt controllers and clock
//! (virtax/worker/kernel/c/crash.h), turned into the state that virtax restores a machine from.

pub mod btf;
pub mod device;
mod kernels;
mod msrs;
pub mod names;
pub mod record;
pub mod room;
pub mod state;
pub mod vmx;
mod xsave;

/// virtax's own messages for a saved machine.
pub mod saved {
    #![allow(clippy::all, missing_docs)]
    include!(concat!(env!("OUT_DIR"), "/virtax.vmm.saved.rs"));
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}
