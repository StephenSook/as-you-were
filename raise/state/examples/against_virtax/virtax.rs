//! virtax's own code that saves and restores a processor, out of its monitor's crate as it stands there.
#![allow(dead_code, clippy::all)]

#[rustfmt::skip]
#[path = "../../../../virtax/worker/vmm/src/vm/arch/x86_64/cpu.rs"]
pub mod cpu;
#[rustfmt::skip]
#[path = "../../../../virtax/worker/vmm/src/vm/arch/x86_64/crashed.rs"]
pub mod crashed;
#[rustfmt::skip]
#[path = "../../../../virtax/worker/vmm/src/vm/arch/x86_64/layout.rs"]
pub mod layout;
#[rustfmt::skip]
#[path = "../../../../virtax/worker/vmm/src/vm/arch/x86_64/shown.rs"]
pub mod shown;
#[rustfmt::skip]
#[path = "../../../../virtax/worker/vmm/src/vm/arch/x86_64/state.rs"]
pub mod state;

pub struct Irqchip;
