//! raise-net take <file>: keeps what the network of this virtax server is made of.
//! raise-net put <file>: makes it again in a Linux that has nothing of it.
//! raise-net nat <file> <block>: only gives this kernel those connections of the dead one that this block opened.

use std::net::Ipv4Addr;
use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use raise_net::known::Known;
use raise_net::nat::{self, Counted};
use raise_net::taps;

fn nat(file: &str, block: &str) -> Result<Counted, String> {
    let of = block.split_once('/').and_then(|(first, length)| Some((first.parse().ok()?, length.parse().ok()?)));
    let (first, length): (Ipv4Addr, u32) = of.ok_or_else(|| format!("{block} is no block of addresses"))?;
    let mask = 32_u32.checked_sub(length).map(|rest| u32::MAX.checked_shl(rest).unwrap_or(0));
    let mask = mask.ok_or_else(|| format!("{block} is no block of addresses"))?;
    let known = Known::read(Path::new(file))?;
    nat::make_room(&known)?;
    nat::carry(&known.kernel.dead()?, &known, |from| u32::from(from) & mask == u32::from(first) & mask)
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
            let done = taps::put(&known)?;
            let or_lost =
                |done: Result<serde_json::Value, String>| done.unwrap_or_else(|why| serde_json::json!({ "lost": why }));
            Ok(serde_json::json!({
                "put": file,
                "taps": known.taps.len(),
                "settings_refused": done.refused,
                "opened": or_lost(done.opened.map(|counted| serde_json::json!(counted))),
                "led": or_lost(done.led.map(|counted| serde_json::json!(counted))),
                "steps_us": done.steps,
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
