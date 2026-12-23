//! raise-net take <file>: keeps what the network of this virtax server is made of.
//! raise-net put <file>: makes it again in a Linux that has nothing of it.

use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use raise_net::known::Known;
use raise_net::taps;

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let started = Instant::now();
    let done = match words.iter().map(String::as_str).collect::<Vec<_>>()[..] {
        ["take", file] => Known::take().and_then(|known| {
            known.write(Path::new(file))?;
            Ok(serde_json::json!({
                "taken": file,
                "taps": known.taps.len(),
                "us": started.elapsed().as_micros(),
            }))
        }),
        ["put", file] => Known::read(Path::new(file)).and_then(|known| {
            let steps = taps::put(&known)?;
            Ok(serde_json::json!({
                "put": file,
                "taps": known.taps.len(),
                "steps_us": steps,
                "us": started.elapsed().as_micros(),
            }))
        }),
        _ => Err("use: raise-net take <file> | raise-net put <file>".to_owned()),
    };
    match done {
        Ok(line) => {
            println!("{line}");
            ExitCode::SUCCESS
        }
        Err(why) => {
            eprintln!("raise-net: {why}");
            ExitCode::FAILURE
        }
    }
}
