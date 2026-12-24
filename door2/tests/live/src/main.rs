// SPDX-License-Identifier: Apache-2.0
//! The programs of run.sh, each started by hand where virtax's worker would do it:
//!
//!   door-live source <programs> <address> <port> <MiB>   starts the strict machine under owner 2, and stays
//!   door-live cuts                                       saves it: orders on standard input, images on standard output
//!   door-live look                                       the frames of the machine that wait for a save
//!   door-live refuse                                     tells the old monitor that owner 3 won
//!   door-live neighbour <programs> <kind>                keeps the saves, and takes the machine over
mod gate;
mod machine;
mod neighbour;
mod network;
#[path = "../../../../tests/rounds/cpu/src/storage.rs"]
mod storage;

use gate::Gate;
use machine::{Cutter, Failed, Image, Machine, ORDERS};
use neighbour::Kind;
use prost::Message;
use std::io::{Read, Write};
use std::path::Path;
use virtax_vmm::TakeRequest;

pub const BLOCKS: &str = "blocks.sock";
const DESCRIPTION: &str = "/run/door-live/take";
const OLD: u64 = 2;
const NEW: u64 = 3;

fn exact<const N: usize>() -> Result<[u8; N], Failed> {
    let mut bytes = [0; N];
    std::io::stdin().read_exact(&mut bytes)?;
    Ok(bytes)
}

async fn source(programs: &Path, address: &str, port: u16, memory: u64) -> Result<(), Failed> {
    let take = machine::new(programs, address, port, memory << 20);
    let mut machine = Machine::start(programs, &format!("{OLD}:new"), take.clone(), None).await?;
    std::fs::write(DESCRIPTION, take.encode_to_vec())?;
    loop {
        machine.runs()?;
        tokio::time::sleep(std::time::Duration::from_millis(200)).await;
    }
}

/// `L` is answered with the number of waiting frames, `S` with an image. The machine stands still until the word that
/// this very instant is agreed.
async fn cuts() -> Result<(), Failed> {
    let take = TakeRequest::decode(&std::fs::read(DESCRIPTION)?[..])?;
    let memory = take.machine.as_ref().ok_or("no machine")?.memory;
    let mut cutter = Cutter::new(OLD, take)?;
    let mut out = std::io::stdout().lock();
    out.write_all(&(Image::length(memory) as u64).to_le_bytes())?;
    out.flush()?;
    loop {
        let mut order = [0; 1];
        if std::io::stdin().read(&mut order)? == 0 {
            return Ok(()); // the rig is done
        }
        match order {
            [b'L'] => out.write_all(&cutter.look().await?.waiting().to_le_bytes())?,
            [b'S'] => {
                let image = cutter.cut().await?;
                out.write_all(&image.to_bytes()?)?;
                out.flush()?;
                let agreed = [exact()?, exact()?].map(u64::from_le_bytes);
                if agreed != [OLD, image.instant] {
                    return Err("the word is not for this instant".into());
                }
                cutter.leave(image.instant).await?;
                out.write_all(b"opened")?;
            }
            _ => return Err("an unknown order".into()),
        }
        out.flush()?;
    }
}

async fn look() -> Result<(), Failed> {
    let standing = Gate::new(virtax_program::unix_channel(ORDERS))
        .look()
        .await?;
    println!(
        "owner={} waiting={} refused={}",
        standing.owner,
        standing.waiting(),
        standing.is_refused
    );
    Ok(())
}

async fn refuse() -> Result<(), Failed> {
    let mut gate = Gate::new(virtax_program::unix_channel(ORDERS));
    if !gate.refuse(NEW).await?.is_refused {
        return Err("the old monitor does not refuse".into());
    }
    let instant = gate.look().await?.instant;
    match gate.open(OLD, instant).await {
        Ok(()) => Err("the old owner still opens the gate".into()),
        Err(why) => {
            println!("refused: {}", why.message());
            Ok(())
        }
    }
}

#[tokio::main]
async fn main() -> std::process::ExitCode {
    let words: Vec<String> = std::env::args().skip(1).collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let done = match words[..] {
        ["source", programs, address, port, memory] => match (port.parse(), memory.parse()) {
            (Ok(port), Ok(memory)) => source(Path::new(programs), address, port, memory).await,
            _ => Err("the port and the MiB are numbers".into()),
        },
        ["cuts"] => cuts().await,
        ["look"] => look().await,
        ["refuse"] => refuse().await,
        ["neighbour", programs, "take-over"] => {
            neighbour::run(Path::new(programs), Kind::TakeOver).await
        }
        ["neighbour", programs, "alone"] => neighbour::run(Path::new(programs), Kind::Alone).await,
        ["neighbour", programs, "changed"] => {
            neighbour::run(Path::new(programs), Kind::Changed).await
        }
        _ => Err("source, cuts, look, refuse or neighbour: see main.rs".into()),
    };
    match done {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(why) => {
            eprintln!("door-live: {why}");
            std::process::ExitCode::FAILURE
        }
    }
}
