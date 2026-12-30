//! The next crash. virtax's module writes a machine's processors down only when it was told where this kernel's KVM keeps
//! them, and in the Linux that died somebody had told it. Here it is told anew, or a second crash would end every machine.

use raise_state::device::{self, PATH};
use raise_state::names::Places;
use raise_state::record::Record;
use std::fs::File;
use std::path::Path;

/// Before the first machine goes on, because its monitor asks the module to write it down. `room` is the copy of what the
/// dead Linux wrote: the module writes over it. It is the same kernel with the same KVM, or the module refuses it, so the
/// places in that record are right here too, and nobody has to look them up while the machines stand still.
pub fn again(room: &[u8]) -> Result<(), String> {
    tell(&Record::any(room)?.names)
}

/// The same where no machine ran. A server that keeps none has no such module.
pub fn anew() -> Result<(), String> {
    if Path::new(PATH).exists() { tell(&device::places()?) } else { Ok(()) }
}

fn tell(places: &Places) -> Result<(), String> {
    let device = File::options().read(true).write(true).open(PATH).map_err(|error| format!("{PATH}: {error}"))?;
    device::arm(&device, places)
}
