//! What one save of a running virtax machine costs, asked of virtax's own parts as they are: the vmm's Pause, Save
//! (`Vm::save_timed`) and Resume orders, and the host module's list of the pages written since it was last asked.
//!
//!   save-cost regions                     each region the module holds: name, bytes, whether a machine has it mapped
//!   save-cost busy <vmm socket>...        the sockets whose vmm holds a machine, with the machine's id
//!   save-cost run <vmm socket> <region> <bytes of the region> [file]
//!   save-cost look <vmm socket>           how the gate of a strict machine stands, one line per transmit queue
//!   save-cost open <vmm socket> <owner> <net> <queue> <place>
//!   save-cost shown <vmm socket> <region> <bytes of the region> <owner>
//!                                         pauses the machine, empties the module's list of written pages, copies
//!                                         the memory, opens the gate to where frames wait, copies the memory again
//!                                         and asks the list: every page that differs has to be in it
//!   save-cost pump <vmm socket> <owner> <microseconds> [file]
//!                                         the stand-in for a saver, without any save: whenever frames wait it lets
//!                                         exactly those leave, that many microseconds later (the time of a save),
//!                                         and writes one line per opening into the file: microseconds, frames
//!   save-cost still <vmm socket> <owner> <region> <bytes of the region> <saves> <microseconds between>
//!                                         the stand-in for the saver of a strict machine, WITHOUT a copy: each time
//!                                         the machine stands still for one instant (Gate.Still), the module's list
//!                                         of written pages is asked, the machine goes on (Gate.GoOn), and the gate
//!                                         is opened up to the frames that the state of that instant holds, never
//!                                         further. One line of JSON per save.
//!   save-cost go-on <vmm socket> <owner>  lets a machine go on that a stand-in left standing still when it was ended
//!   save-cost leave <vmm socket> <owner>  a saver that dies: makes the machine stand still for a save, and ends
//!   save-cost resume <vmm socket>         the order without an owner number that the worker gives a paused machine
//!   save-cost phase <vmm socket>          the phase that the vmm says its machine is in
//!   save-cost stands <vmm socket> <region> <bytes of the region> <owner or -> <milliseconds>
//!                                         does anything of a machine that stands still change? With an owner the
//!                                         machine stands still for a save (Gate.Still); with - only its processors
//!                                         are paused (Vmm.Pause), which is the control. The memory is copied, that
//!                                         many milliseconds pass, it is copied again and compared byte by byte.
//!
//! With a file, `run` also listens to the vmm's own log and writes there what the vmm says each step of a state took
//! (its `steps_us`): the vmm's log goes nowhere else on a single server.
//!
//! `run` reads one word per line: `save` does one whole save and prints one line of JSON with what each step took as seen
//! from here; `written` only asks the module (to empty its list before a series); `quit` ends. Run as root on the worker.
//! It takes the list of written pages away from anybody else who reads it: only for a machine that nothing moves.

use std::io::{BufRead, Write};
use std::time::Instant;

use anyhow::Context;
use virtax_host_module::{Control, PAGE, RegionName};
use virtax_machine::Bytes;
use virtax_vmm::proto::gate::gate_client::GateClient;
use virtax_vmm::proto::gate::{GoOnRequest, LookRequest, OpenRequest, StillRequest, Upto};
use virtax_vmm::proto::holding_answer::Holding;
use virtax_vmm::proto::vmm_client::VmmClient;
use virtax_vmm::proto::{
    HoldingRequest, PauseRequest, ResumeRequest, SaveRequest, TelemetryRequest,
};

fn us(from: Instant) -> u128 {
    from.elapsed().as_micros()
}

/// The runs of text in a batch of the vmm's log that begin with `pause=`: what `Vm::save_timed` says its steps took.
fn steps(batch: &[u8]) -> Vec<String> {
    let mut found = Vec::new();
    let mut at = 0;
    while let Some(start) = batch[at..]
        .windows(6)
        .position(|window| window == b"pause=")
    {
        let start = at + start;
        let end = batch[start..]
            .iter()
            .position(|byte| !(byte.is_ascii_graphic() || *byte == b' '))
            .map_or(batch.len(), |end| start + end);
        found.push(String::from_utf8_lossy(&batch[start..end]).into_owned());
        at = end;
    }
    found
}

/// Its own thread and runtime: the loop that reads words stands still between two of them.
fn listen(socket: String, file: String) {
    std::thread::spawn(move || {
        let run = async {
            let mut orders = VmmClient::new(virtax_program::unix_channel(socket))
                .max_decoding_message_size(usize::MAX);
            let mut log = orders
                .telemetry(TelemetryRequest {
                    traces: false,
                    logs: true,
                })
                .await?
                .into_inner();
            let mut out = std::fs::File::create(file)?;
            while let Some(batch) = log.message().await? {
                for line in steps(&batch.bytes) {
                    writeln!(out, "{line}")?;
                }
                out.flush()?;
            }
            anyhow::Ok(())
        };
        let runtime = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build();
        if let Err(error) = runtime
            .map_err(anyhow::Error::from)
            .and_then(|runtime| runtime.block_on(run))
        {
            eprintln!("the vmm's log is not heard: {error:#}");
        }
    });
}

/// The whole memory of a region as the module reads it; a page of zeros stays zeros.
fn memory(control: &Control, region: &RegionName, size: u64) -> anyhow::Result<Vec<u8>> {
    let mut into = vec![0u8; usize::try_from(size)?];
    let pages = virtax_host_module::Pages {
        from: Bytes(0),
        size: Bytes(size),
    };
    control
        .read(region, pages, &mut into)
        .context("read")?
        .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
    Ok(into)
}

/// Whether what the monitor writes into the machine's memory when frames leave (the used ring) shows up in the
/// module's list of written pages. The processors stand still from the first copy to the last asking.
async fn shown(socket: &str, region: &str, size: u64, owner: u64) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    let mut orders = VmmClient::new(virtax_program::unix_channel(socket));
    let mut gate = GateClient::new(virtax_program::unix_channel(socket));
    orders.pause(PauseRequest {}).await.context("pause")?;
    let listed = |control: &Control| -> anyhow::Result<std::collections::BTreeSet<u64>> {
        let runs = control
            .written(&region, Bytes(size))
            .context("written")?
            .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
        Ok(runs
            .iter()
            .flat_map(|run| run.from.0 / PAGE..(run.from.0 + run.size.0) / PAGE)
            .collect())
    };
    listed(&control)?;
    let before = memory(&control, &region, size)?;
    let standing = gate.look(LookRequest {}).await?.into_inner();
    let waiting: u64 = standing
        .lanes
        .iter()
        .map(|lane| lane.waiting_to - lane.next)
        .sum();
    let upto: Vec<Upto> = standing
        .lanes
        .iter()
        .map(|lane| Upto {
            net: lane.net.clone(),
            queue: lane.queue,
            place: lane.waiting_to,
        })
        .collect();
    // What has not left yet of what was opened: counted against the places of the opening, lane by lane,
    // and not against how far frames wait, which a machine that runs again moves.
    let unsent = |standing: &virtax_vmm::proto::gate::Standing| -> u64 {
        upto.iter()
            .map(|opened| {
                standing
                    .lanes
                    .iter()
                    .find(|lane| lane.net == opened.net && lane.queue == opened.queue)
                    .map_or(0, |lane| opened.place.saturating_sub(lane.next))
            })
            .sum()
    };
    gate.open(OpenRequest {
        owner,
        upto: upto.clone(),
    })
    .await
    .context("open")?;
    let mut left = waiting;
    for _ in 0..200 {
        let standing = gate.look(LookRequest {}).await?.into_inner();
        left = unsent(&standing);
        if left == 0 {
            break;
        }
        tokio::time::sleep(std::time::Duration::from_millis(10)).await;
    }
    let after = memory(&control, &region, size)?;
    let told = listed(&control)?;
    // "ran already": somebody let the machine run again before this, which the worker does with a machine it
    // finds paused. Any other refusal is a fault of its own, and is said.
    let (resumed, why) = match orders.resume(ResumeRequest {}).await {
        Ok(_) => (true, String::new()),
        Err(status) => (false, status.message().replace(['"', '\\'], "'")),
    };
    let page = usize::try_from(PAGE)?;
    let changed: Vec<u64> = (0..size / PAGE)
        .filter(|number| {
            let at = usize::try_from(*number).unwrap_or(usize::MAX) * page;
            before[at..at + page] != after[at..at + page]
        })
        .collect();
    let untold: Vec<u64> = changed
        .iter()
        .copied()
        .filter(|number| !told.contains(number))
        .collect();
    println!(
        "{{\"frames_waiting\":{waiting},\"frames_left\":{left},\"pages_changed\":{},\"pages_told\":{},\"changed_and_not_told\":{},\"stood_still_to_the_end\":{resumed},\"the_resume_said\":\"{why}\"}}",
        changed.len(),
        told.len(),
        untold.len()
    );
    Ok(())
}

/// Whether a machine that stands still changes, and whether the module's list says each page that did.
async fn stands(
    socket: &str,
    region: &str,
    size: u64,
    owner: Option<u64>,
    wait: std::time::Duration,
) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    let mut orders = VmmClient::new(virtax_program::unix_channel(socket));
    let mut gate =
        GateClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(usize::MAX);
    let listed = |control: &Control| -> anyhow::Result<std::collections::BTreeSet<u64>> {
        let runs = control
            .written(&region, Bytes(size))
            .context("written")?
            .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
        Ok(runs
            .iter()
            .flat_map(|run| run.from.0 / PAGE..(run.from.0 + run.size.0) / PAGE)
            .collect())
    };
    match owner {
        Some(owner) => drop(gate.still(StillRequest { owner }).await.context("still")?),
        None => drop(orders.pause(PauseRequest {}).await.context("pause")?),
    }
    listed(&control)?;
    let before = memory(&control, &region, size)?;
    tokio::time::sleep(wait).await;
    let after = memory(&control, &region, size)?;
    let told = listed(&control)?;
    let went_on = match owner {
        Some(owner) => gate.go_on(GoOnRequest { owner }).await.is_ok(),
        None => orders.resume(ResumeRequest {}).await.is_ok(),
    };
    let page = usize::try_from(PAGE)?;
    let changed: Vec<u64> = (0..size / PAGE)
        .filter(|number| {
            let at = usize::try_from(*number).unwrap_or(usize::MAX) * page;
            before[at..at + page] != after[at..at + page]
        })
        .collect();
    let untold = changed
        .iter()
        .filter(|number| !told.contains(number))
        .count();
    println!(
        "{{\"how\":\"{}\",\"pages_changed\":{},\"pages_told\":{},\"changed_and_not_told\":{untold},\"stood_to_the_end\":{went_on}}}",
        if owner.is_some() {
            "still for a save"
        } else {
            "processors paused only"
        },
        changed.len(),
        told.len(),
    );
    Ok(())
}

/// One save after another of a strict machine, as its saver would make them, but nothing is copied anywhere.
async fn still(
    socket: &str,
    owner: u64,
    region: &str,
    size: u64,
    saves: u32,
    between: std::time::Duration,
) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    let mut gate =
        GateClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(usize::MAX);
    let mut out = std::io::stdout().lock();
    // The list is emptied first: what it says after the first instant is what was written since now.
    control
        .written(&region, Bytes(size))
        .context("written")?
        .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
    // Where the queues stood in the state before: what left since is counted from the gate's own places.
    let mut stood_before: Option<u64> = None;
    for _ in 0..saves {
        let whole = Instant::now();
        let stilled = match gate.still(StillRequest { owner }).await {
            Ok(stilled) => stilled.into_inner(),
            Err(status) => {
                writeln!(out, "{{\"broken\":\"still: {}\"}}", status.message())?;
                out.flush()?;
                tokio::time::sleep(between).await;
                continue;
            }
        };
        let still_us = us(whole);
        let started = Instant::now();
        let runs = control
            .written(&region, Bytes(size))
            .context("written")?
            .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
        let written_us = us(started);
        let pages: u64 = runs.iter().map(|run| run.size.0 / PAGE).sum();
        let started = Instant::now();
        let went_on = gate.go_on(GoOnRequest { owner }).await;
        let go_on_us = us(started);
        let stood_us = us(whole);
        // What the state of this instant holds, and what the gate said in the same answer: they have to agree.
        let state = virtax_vmm::saved::decode(&stilled.state)
            .map_err(|error| anyhow::anyhow!("the state does not decode: {error:?}"))?;
        let standing = stilled.standing.unwrap_or_default();
        let mut upto = Vec::new();
        let (mut nets, mut waiting, mut differ) = (0u32, 0u64, 0u32);
        let (mut next, mut end) = (0u64, 0u64);
        for device in &state.devices {
            let Some(held) = &device.held else { continue };
            nets += 1;
            for queue in &held.queues {
                waiting += queue.end.saturating_sub(queue.next);
                next += queue.next;
                end += queue.end;
                let said = standing
                    .lanes
                    .iter()
                    .find(|lane| lane.net == device.name && lane.queue == queue.queue);
                if said.is_none_or(|lane| lane.next != queue.next || lane.waiting_to != queue.end) {
                    differ += 1;
                }
                upto.push(Upto {
                    net: device.name.clone(),
                    queue: queue.queue,
                    place: queue.end,
                });
            }
        }
        let opened = match went_on {
            Ok(_) => gate
                .open(OpenRequest { owner, upto })
                .await
                .map(|_| waiting)
                .map_err(|status| status.message().to_owned()),
            Err(status) => Err(format!("go on: {}", status.message())),
        };
        // Frames that LEFT since the state before, which is not what the opening after it allowed.
        let left = stood_before.map_or(0, |before| next.saturating_sub(before));
        stood_before = Some(next);
        match opened {
            Ok(frames) => writeln!(
                out,
                "{{\"still_us\":{still_us},\"pause_us\":{},\"state_us\":{},\"state_bytes\":{},\"written_us\":{written_us},\"runs\":{},\"pages\":{pages},\"go_on_us\":{go_on_us},\"stood_us\":{stood_us},\"nets_with_a_gate\":{nets},\"frames_let_go\":{frames},\"frames_left_since_the_state_before\":{left},\"next\":{next},\"opened_to\":{end},\"state_and_gate_differ\":{differ},\"steps\":\"{}\"}}",
                stilled.pause_us,
                stilled.state_us,
                stilled.state.len(),
                runs.len(),
                stilled.steps
            )?,
            Err(why) => writeln!(out, "{{\"broken\":\"{why}\"}}")?,
        }
        out.flush()?;
        tokio::time::sleep(between).await;
    }
    Ok(())
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> anyhow::Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let words: Vec<&str> = args.iter().skip(1).map(String::as_str).collect();
    let (socket, region, size) = match words.as_slice() {
        ["regions"] => {
            let control = Control::open().context("the host module")?;
            for listed in control.regions()?.context("this module lists no regions")? {
                println!(
                    "{} {} mapped={}",
                    listed.region, listed.size.0, listed.mapped
                );
            }
            return Ok(());
        }
        ["busy", sockets @ ..] => {
            for socket in sockets {
                let mut orders = VmmClient::new(virtax_program::unix_channel(*socket));
                let answer = orders.holding(HoldingRequest::default()).await;
                if let Ok(answer) = answer
                    && let Some(Holding::Busy(busy)) = answer.into_inner().holding
                {
                    println!(
                        "{socket} {}",
                        busy.holding.map(|machine| machine.id).unwrap_or_default()
                    );
                }
            }
            return Ok(());
        }
        ["look", socket] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let standing = gate.look(LookRequest {}).await?.into_inner();
            for lane in standing.lanes {
                println!(
                    "{{\"owner\":{},\"net\":\"{}\",\"queue\":{},\"next\":{},\"waiting_to\":{},\"open_to\":{},\"lost\":{}}}",
                    standing.owner,
                    lane.net,
                    lane.queue,
                    lane.next,
                    lane.waiting_to,
                    lane.open_to,
                    lane.lost
                );
            }
            return Ok(());
        }
        ["open", socket, owner, net, queue, place] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let upto = vec![Upto {
                net: (*net).to_owned(),
                queue: queue.parse()?,
                place: place.parse()?,
            }];
            let owner = owner.parse()?;
            gate.open(OpenRequest { owner, upto }).await?;
            return Ok(());
        }
        ["pump", socket, owner, save, rest @ ..] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let owner = owner.parse()?;
            let save = std::time::Duration::from_micros(save.parse()?);
            let mut rounds = match rest {
                [] => None,
                [file] => Some(std::fs::File::create(file)?),
                _ => anyhow::bail!("pump <vmm socket> <owner> <microseconds> [file]"),
            };
            let started = Instant::now();
            loop {
                let standing = gate.look(LookRequest {}).await?.into_inner();
                let frames: u64 = standing
                    .lanes
                    .iter()
                    .map(|lane| lane.waiting_to.saturating_sub(lane.open_to))
                    .sum();
                if frames == 0 {
                    tokio::time::sleep(std::time::Duration::from_micros(200)).await;
                    continue;
                }
                let upto: Vec<Upto> = standing
                    .lanes
                    .into_iter()
                    .filter(|lane| lane.waiting_to > lane.open_to)
                    .map(|lane| Upto {
                        net: lane.net,
                        queue: lane.queue,
                        place: lane.waiting_to,
                    })
                    .collect();
                // What waits now leaves one save later, and nothing that comes to wait meanwhile.
                tokio::time::sleep(save).await;
                gate.open(OpenRequest { owner, upto }).await?;
                if let Some(rounds) = &mut rounds {
                    writeln!(rounds, "{} {frames}", us(started))?;
                    rounds.flush()?;
                }
            }
        }
        ["still", socket, owner, region, size, saves, between] => {
            return still(
                socket,
                owner.parse()?,
                region,
                size.parse()?,
                saves.parse()?,
                std::time::Duration::from_micros(between.parse()?),
            )
            .await;
        }
        ["go-on", socket, owner] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let owner = owner.parse()?;
            match gate.go_on(GoOnRequest { owner }).await {
                Ok(_) => println!("it stood still and goes on"),
                Err(status) => println!("{}", status.message()),
            }
            return Ok(());
        }
        ["leave", socket, owner] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket))
                .max_decoding_message_size(usize::MAX);
            let owner = owner.parse()?;
            match gate.still(StillRequest { owner }).await {
                Ok(_) => println!("it stands still, and its saver ends here"),
                Err(status) => println!("{}", status.message()),
            }
            return Ok(());
        }
        ["resume", socket] => {
            let mut orders = VmmClient::new(virtax_program::unix_channel(*socket));
            match orders.resume(ResumeRequest {}).await {
                Ok(_) => println!("resumed"),
                Err(status) => println!("{}", status.message()),
            }
            return Ok(());
        }
        ["phase", socket] => {
            let mut orders = VmmClient::new(virtax_program::unix_channel(*socket));
            let answer = orders.holding(HoldingRequest::default()).await?;
            match answer.into_inner().holding {
                Some(Holding::Busy(busy)) => println!("{}", busy.phase().as_str_name()),
                _ => println!("no machine"),
            }
            return Ok(());
        }
        ["stands", socket, region, size, owner, wait] => {
            let owner = match *owner {
                "-" => None,
                owner => Some(owner.parse()?),
            };
            let wait = std::time::Duration::from_millis(wait.parse()?);
            return stands(socket, region, size.parse()?, owner, wait).await;
        }
        ["shown", socket, region, size, owner] => {
            return shown(socket, region, size.parse()?, owner.parse()?).await;
        }
        ["run", socket, region, size] => (*socket, *region, *size),
        ["run", socket, region, size, file] => {
            listen((*socket).to_owned(), (*file).to_owned());
            (*socket, *region, *size)
        }
        _ => anyhow::bail!(
            "usage: save-cost regions | busy <vmm socket>... | run <vmm socket> <region> <bytes of the region> [file] | look <vmm socket> | open <vmm socket> <owner> <net> <queue> <place> | pump <vmm socket> <owner> <microseconds> [file] | shown <vmm socket> <region> <bytes of the region> <owner> | still <vmm socket> <owner> <region> <bytes of the region> <saves> <microseconds between> | go-on <vmm socket> <owner> | leave <vmm socket> <owner> | resume <vmm socket> | phase <vmm socket> | stands <vmm socket> <region> <bytes of the region> <owner or -> <milliseconds>"
        ),
    };
    let region = RegionName::try_from(region).context("the region's name")?;
    let size = Bytes(size.parse().context("the region's size")?);
    let control = Control::open().context("the host module")?;
    let mut orders =
        VmmClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(usize::MAX);
    let mut out = std::io::stdout().lock();
    for line in std::io::stdin().lock().lines() {
        match line?.trim() {
            "save" => {
                // The worker watches the vmm too and may let a machine go on that it did not pause itself: such a
                // save is said as it went, not hidden.
                let whole = Instant::now();
                let started = Instant::now();
                let paused = orders.pause(PauseRequest {}).await.map(|_| us(started));
                let started = Instant::now();
                let saved = orders
                    .save(SaveRequest {})
                    .await
                    .map(|saved| (us(started), saved.into_inner().bytes.len()));
                let started = Instant::now();
                let runs = control
                    .written(&region, size)
                    .context("written")?
                    .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
                let written = us(started);
                let started = Instant::now();
                let resumed = orders.resume(ResumeRequest {}).await.map(|_| us(started));
                let pages: u64 = runs.iter().map(|run| run.size.0 / PAGE).sum();
                match (paused, saved, resumed) {
                    (Ok(pause), Ok((save, state)), Ok(resume)) => writeln!(
                        out,
                        "{{\"pause_us\":{pause},\"save_us\":{save},\"state_bytes\":{state},\"written_us\":{written},\"runs\":{},\"pages\":{pages},\"resume_us\":{resume},\"whole_us\":{}}}",
                        runs.len(),
                        us(whole)
                    )?,
                    (paused, saved, resumed) => writeln!(
                        out,
                        "{{\"broken\":\"pause {} save {} resume {}\",\"pages\":{pages}}}",
                        paused.map_or_else(
                            |status| status.code().to_string(),
                            |_| String::from("done")
                        ),
                        saved.map_or_else(
                            |status| status.code().to_string(),
                            |_| String::from("done")
                        ),
                        resumed.map_or_else(
                            |status| status.code().to_string(),
                            |_| String::from("done")
                        ),
                    )?,
                }
            }
            "written" => {
                let started = Instant::now();
                let runs = control
                    .written(&region, size)
                    .context("written")?
                    .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
                let pages: u64 = runs.iter().map(|run| run.size.0 / PAGE).sum();
                writeln!(
                    out,
                    "{{\"written_us\":{},\"runs\":{},\"pages\":{pages}}}",
                    us(started),
                    runs.len()
                )?;
            }
            "quit" => break,
            other => anyhow::bail!("what is {other:?}"),
        }
        out.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn the_steps_of_a_state_are_found_in_a_batch_of_the_vmm_s_log() {
        let batch =
            b"\x0a\x08steps_us\x12\x20pause=54 boot=181 quiesce=331\x00\x01 pause=7 save=1\x02";
        assert_eq!(
            super::steps(batch),
            ["pause=54 boot=181 quiesce=331", "pause=7 save=1"]
        );
        assert!(super::steps(b"no state was taken").is_empty());
    }
}
