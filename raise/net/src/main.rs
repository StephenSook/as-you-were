//! raise-net take <file>: keeps what the network of this virtax server is made of.
//! raise-net put <file>: makes it again in a Linux that has nothing of it.
//! raise-net nat <file> <block>: gives the kernel the connections in this file that a machine of the block opened.

use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use raise_net::known::Known;
use raise_net::nat::{self, Connection, Counted};
use raise_net::taps;

fn nat(file: &str, block: &str) -> Result<Counted, String> {
    let bytes = std::fs::read(file).map_err(|error| format!("{file}: {error}"))?;
    let (entries, rest) = bytes.as_chunks::<{ nat::LENGTH }>();
    if !rest.is_empty() {
        return Err(format!("{file} ends in the middle of an entry"));
    }
    let of = block.split_once('/').and_then(|(first, length)| Some((first.parse().ok()?, length.parse().ok()?)));
    let of = of.ok_or_else(|| format!("{block} is no block of addresses"))?;
    nat::put(&entries.iter().map(Connection::read).collect::<Vec<_>>(), of)
}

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
        ["nat", file, block] => nat(file, block)
            .map(|counted| serde_json::json!({ "nat": file, "counted": counted, "us": started.elapsed().as_micros() })),
        _ => Err("use: raise-net take <file> | raise-net put <file> | raise-net nat <file> <block>".to_owned()),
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
