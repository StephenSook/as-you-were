//! What a vmm writes beside a machine while it runs, so that a new vmm goes
//! on with the machine when this one ended without a save: by a kill, or with
//! the host's kernel.

pub mod access;
pub mod record;
