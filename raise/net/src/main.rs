//! raise-net take <file> [after-put]: keeps what the network of this virtax server is made of. After put: only when what
//! it reads of virtax's settings on the server's drive is what the list in the file says.
//! raise-net follow <file>: does so again after each change, for as long as it runs.
//! raise-net status <file>: says NOT PROTECTED with each thing that is not in the file, and ends with 1 then.
//! raise-net notes <file>: says what would come back later than the rest. status says that too.
//! raise-net put <file> [<tap>...]: makes it again in a Linux that has nothing of it. With taps only the machines that
//! have them get their connections back.
//! raise-net end <file> <tap>...: takes the connections of a machine away that did not go on after all.
//! raise-net nat <file> <block>: only gives this kernel those connections of the dead one that this block opened.

use std::net::Ipv4Addr;
use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use raise_net::follow::{self, Keeper};
use raise_net::ground;
use raise_net::known::{Known, Look};
use raise_net::left::{self, LeftOut};
use raise_net::nat::{self, Counted};
use raise_net::taps;

fn nat(file: &str, block: &str) -> Result<Counted, String> {
    let of = block.split_once('/').and_then(|(first, length)| Some((first.parse().ok()?, length.parse().ok()?)));
    let (first, length): (Ipv4Addr, u32) = of.ok_or_else(|| format!("{block} is no block of addresses"))?;
    let mask = 32_u32.checked_sub(length).map(|rest| u32::MAX.checked_shl(rest).unwrap_or(0));
    let mask = mask.ok_or_else(|| format!("{block} is no block of addresses"))?;
    let known = Known::read(Path::new(file))?;
    nat::make_room(&known)?;
    nat::carry(
        &known.kernel.dead()?,
        &known,
        |from| u32::from(from) & mask == u32::from(first) & mask,
        &mut LeftOut::default(),
    )
}

/// Says what did not come back, here and to whoever asks later. The machines do not wait for that.
fn say(lines: &[String]) {
    lines.iter().for_each(|line| eprintln!("LEFT OUT: {line}"));
    if let Err(why) = left::say(Path::new(left::FILE), lines) {
        eprintln!("raise-net: {why}");
    }
}

fn end(file: &str, taps: &[&str]) -> Result<serde_json::Value, String> {
    let known = Known::read(Path::new(file))?;
    let (mut ended, mut refused) = (serde_json::Map::new(), Vec::new());
    for (tap, done) in taps.iter().zip(taps::end(&known, taps)?) {
        match done {
            Ok(entries) => {
                say(&[format!(
                    "{tap}: {entries} entries of its connections were taken away: its machine did not go on"
                )]);
                ended.insert((*tap).to_owned(), entries.into());
            }
            Err(why) => refused.push(why),
        }
    }
    let line = serde_json::json!({ "end": file, "ended": ended });
    if refused.is_empty() { Ok(line) } else { Err(format!("{}; done: {line}", refused.join("; "))) }
}

fn told(file: &str, known: &Known) -> serde_json::Value {
    serde_json::json!({
        "taken": file,
        "boot": known.boot,
        "number": known.number,
        "server": known.kind(),
        "taps": known.taps.len(),
    })
}

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let started = Instant::now();
    let done = match words.iter().map(String::as_str).collect::<Vec<_>>()[..] {
        ["take", file, ref after @ ..] if matches!(after, [] | ["after-put"]) => {
            Keeper::new(Path::new(file), false).and_then(|mut keeper| {
                let new = if after.is_empty() { keeper.take(&Look::now()) } else { keeper.take_after_put(&Look::now()) }?;
                let known = new.as_ref().map_or_else(|| Known::read(Path::new(file)), |known| Ok(known.clone()))?;
                let mut told = told(file, &known);
                told["us"] = serde_json::json!(started.elapsed().as_micros());
                Ok(told)
            })
        }
        ["follow", file] => left::said(Path::new(left::FILE)).and_then(|lines| {
            let refused = ground::ask_as_before().unwrap_or_else(|why| vec![why]);
            refused.iter().for_each(|why| eprintln!("raise-net: the cards go on asking often: {why}"));
            lines.iter().for_each(|line| println!("LEFT OUT: {line}"));
            follow::follow(Path::new(file), |found| match found {
            Ok(known) => println!("{}", told(file, known)),
            Err(why) => println!("NOT PROTECTED: {why}"),
            })
        })
        .map(|never| match never {}),
        ["status", file] => {
            let (lines, right) = follow::status(Path::new(file), Path::new(left::FILE));
            lines.iter().for_each(|line| println!("{line}"));
            return if right { ExitCode::SUCCESS } else { ExitCode::FAILURE };
        }
        ["notes", file] => match follow::notes(Path::new(file)) {
            Ok(lines) => {
                lines.iter().for_each(|line| println!("{line}"));
                return ExitCode::SUCCESS;
            }
            Err(why) => Err(why),
        },
        ["put", file, ref back @ ..] => Known::read(Path::new(file)).and_then(|known| {
            let done = taps::put(&known, left::back(back))?;
            say(&done.left_out);
            eprintln!("raise-net: {}", done.keys);
            let or_lost =
                |done: Result<serde_json::Value, String>| done.unwrap_or_else(|why| serde_json::json!({ "lost": why }));
            Ok(serde_json::json!({
                "put": file,
                "number": known.number,
                "taps": done.taps,
                "keys": done.keys,
                "settings_refused": done.refused,
                "opened": or_lost(done.opened.map(|counted| serde_json::json!(counted))),
                "led": or_lost(done.led.map(|counted| serde_json::json!(counted))),
                "steps_us": done.steps,
                "us": started.elapsed().as_micros(),
            }))
        }),
        ["end", file, _, ..] => end(file, &words[2..].iter().map(String::as_str).collect::<Vec<_>>()),
        ["nat", file, block] => nat(file, block)
            .map(|counted| serde_json::json!({ "nat": file, "counted": counted, "us": started.elapsed().as_micros() })),
        _ => Err("use: raise-net take <file> [after-put] | raise-net follow|status|notes <file> | raise-net put <file> [--none|<tap>...] | \
                  raise-net end <file> <tap>... | raise-net nat <file> <block>".to_owned()),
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
