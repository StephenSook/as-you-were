//! Makes the crash path ready for the kernel that runs, and shows what a record says.

use raise_state::record::{self, Record};
use raise_state::{device, state};
use std::fs::File;
use std::path::Path;
use std::process::ExitCode;

const USAGE: &str = "raise-state kernel         say whether machines can be kept on the kernel that runs
raise-state arm            tell the module where KVM keeps its machines' state in this kernel
raise-state places         write that down instead
raise-state read <file>    say what the record in this file has of each machine";

fn main() -> ExitCode {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let result = match arguments.iter().map(String::as_str).collect::<Vec<_>>()[..] {
        ["kernel"] => device::kernel(Path::new("/")).map(|said| println!("{said}")),
        ["arm"] => arm(),
        ["places"] => device::places().map(|places| print!("{}", places.text())),
        ["read", path] => read(path),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(why) => {
            eprintln!("raise-state: {why}");
            ExitCode::FAILURE
        }
    }
}

fn arm() -> Result<(), String> {
    let places = device::places()?;
    let crash = File::options().read(true).write(true).open(device::PATH);
    let crash = crash.map_err(|error| format!("{}: {error}", device::PATH))?;
    device::arm(&crash, &places)?;
    println!("machines can be kept on Linux {}", places.build.release);
    Ok(())
}

fn read(path: &str) -> Result<(), String> {
    let raw = std::fs::read(path).map_err(|error| format!("{path}: {error}"))?;
    // It is the crash path's whole room, or the record alone.
    let record = Record::any(&raw).or_else(|why| match raw.get(record::START..) {
        Some(rest) => Record::any(rest),
        None => Err(why),
    })?;
    let mut bad = 0;
    for (_, machine) in record.machines() {
        match state::machine(&record, machine.machine) {
            Ok(whole) => {
                println!("machine {:#x}: {} processors", machine.machine, whole.state.processors.len());
                for note in whole.notes {
                    println!("  {note}");
                }
            }
            Err(why) => {
                println!("machine {:#x} cannot go on: {why}", machine.machine);
                bad += 1;
            }
        }
    }
    if bad == 0 { Ok(()) } else { Err(format!("{bad} machines cannot go on")) }
}
