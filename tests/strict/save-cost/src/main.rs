//! What one save of a running virtax machine costs, asked of virtax's own parts as they are: the vmm's Pause, Save
//! (`Vm::save_timed`) and Resume orders, and the host module's list of the pages written since it was last asked.
//!
//!   save-cost regions                     each region the module holds: name, bytes, whether a machine has it mapped
//!   save-cost busy <vmm socket>...        the sockets whose vmm holds a machine, with the machine's id
//!   save-cost run <vmm socket> <region> <bytes of the region> [file]
//!   save-cost look <vmm socket>           how the gate of a strict machine stands, one line per transmit queue
//!   save-cost instant <vmm socket> <owner>
//!                                         one instant and no word for it (Gate.Still, Gate.GoOn): its number
//!   save-cost open <vmm socket> <owner> [instant]
//!                                         the word that the save of that instant is agreed (Gate.Open): the copies
//!                                         that the monitor held then may leave. Without a number, an instant first
//!   save-cost shown <vmm socket> <region> <bytes of the region> <owner>
//!                                         for a machine whose frames wait in the ring behind a full buffer: one
//!                                         instant, then pauses the processors, empties the module's list of written
//!                                         pages, copies the memory, opens the gate for the instant, so that the
//!                                         queue takes frames and writes the used ring, copies the memory again and
//!                                         asks the list: the used index has moved, its page differs and is in the
//!                                         list, and so is every other page that differs
//!   save-cost pump <vmm socket> <owner> <microseconds> [file [<region> <bytes of the region>]]
//!                                         the stand-in for a saver, without any save: whenever frames wait, in the
//!                                         monitor's buffer or in the ring, it makes the machine stand still for one
//!                                         instant (Gate.Still, Gate.GoOn) and lets the copies that the monitor held
//!                                         at that instant leave, and no later one, that many microseconds later
//!                                         (the time of a save), and writes one line per opening into the file:
//!                                         microseconds, frames, pages. With a region, the module's list of
//!                                         written pages is asked at each instant too, as a saver has to
//!   save-cost still <vmm socket> <owner> <region> <bytes of the region> <saves> <microseconds between>
//!                                         the stand-in for the saver of a strict machine, WITHOUT a copy: each time
//!                                         the machine stands still for one instant (Gate.Still), the module's list
//!                                         of written pages is asked, the machine goes on (Gate.GoOn), and the gate
//!                                         is opened for that instant: the copies that the monitor held then leave,
//!                                         never a later one. One line of JSON per save.
//!   save-cost go-on <vmm socket> <owner>  lets a machine go on that a stand-in left standing still when it was ended
//!   save-cost leave <vmm socket> <owner>  a saver that dies: makes the machine stand still for a save, and ends
//!   save-cost resume <vmm socket>         the order without an owner number that the worker gives a paused machine
//!   save-cost phase <vmm socket>          the phase that the vmm says its machine is in
//!   save-cost rings <vmm socket> <region> <bytes of the region> <owner or -> <file>
//!                                         how the rings of the machine's nets stand in its memory NOW, read without
//!                                         stopping it: for each ring the index up to which the machine has given
//!                                         entries (avail), the index up to which they were given back (used), and
//!                                         the two words by which each side says when it wants to be told. Where
//!                                         the rings lie is taken from one state of the machine and kept in the file
//!                                         (for that one time the machine stands: with an owner by Gate.Still, with -
//!                                         by Vmm.Pause and Vmm.Save).
//!   save-cost close <vmm socket> <owner> [new]
//!                                         closes the gate of a vmm that has no machine yet: the machine it is given
//!                                         next is strict. With "new" the owner number is said to be new for that
//!                                         machine, on the caller's own word: nothing is written down here, because
//!                                         a record is kept under a machine's id and this vmm has no machine yet.
//!                                         For choosing which machines of a server made for one round are strict
//!   save-cost word <vmm socket> <owner>   a word under this owner number: an order to go on that names no instant.
//!                                         Under a higher number than the gate's it refuses the gate
//!   save-cost gate <vmm socket>           the gate itself: owner, whether it is refused and why, the instant
//!   save-cost quiet <vmm socket>          pauses the machine and takes its state, which makes its devices quiet
//!                                         (Vmm.Pause, Vmm.Save), and leaves it so
//!   save-cost blink <vmm socket> <times> <microseconds between> <how> [<region> <bytes of the region>]
//!                                         again and again: with the word "paused", only the processors are paused
//!                                         and resumed (Vmm.Pause, Vmm.Resume); with "saved", the state is taken in
//!                                         between too (Vmm.Save), so that the devices are made quiet and started
//!                                         again. With a region, the module's list of written pages is asked each
//!                                         time as well. For finding out which of the three makes answers slow.
//!   save-cost stands <vmm socket> <region> <bytes of the region> <owner, -, quiet or asis> <milliseconds> [say]
//!                                         does anything of a machine that stands still change? With an owner the
//!                                         machine stands still for a save (Gate.Still); with - only its processors
//!                                         are paused (Vmm.Pause), which is the control; with quiet it is paused and
//!                                         its state is taken (Vmm.Save), which makes the devices of a machine quiet
//!                                         that is not strict; with asis nothing is done to the machine at all,
//!                                         for one that is said to stand already. The memory is copied, that many
//!                                         milliseconds pass, it is copied again and compared byte by byte.
//!                                         With "say" a line "copied" comes after the first copy, for who wants to
//!                                         send the machine something between the two copies and not before.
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
use virtax_vmm::proto::gate::{CloseRequest, GoOnRequest, LookRequest, OpenRequest, StillRequest};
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

/// The machine that the vmm at `socket` has, as its gate says: each word to the gate names it.
async fn machine_of(socket: &str) -> anyhow::Result<String> {
    let mut gate = GateClient::new(virtax_program::unix_channel(socket));
    Ok(gate.look(LookRequest {}).await?.into_inner().machine)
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

/// Whether what the monitor writes into the machine's memory while only the processors are paused shows up in the
/// module's list of written pages. What it writes there is the used ring of a strict net, when a queue takes a
/// frame. Frames are taken the moment they are handed over, so one is made to happen between the two copies of
/// the memory: frames wait in the ring behind a buffer that is full, and the opening makes room. Then the used
/// index of that ring has to have moved, its page has to differ between the two copies, and it has to be in the
/// list. A page that changed for another reason shows nothing here.
async fn shown(socket: &str, region: &str, size: u64, owner: u64) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    let mut orders = VmmClient::new(virtax_program::unix_channel(socket));
    let mut gate =
        GateClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(usize::MAX);
    let in_the_ring = |standing: &virtax_vmm::proto::gate::Standing| -> u64 {
        let lanes = standing.lanes.iter();
        lanes.map(|lane| lane.waiting_to - lane.taken_to).sum()
    };
    let taken = |standing: &virtax_vmm::proto::gate::Standing| -> u64 {
        standing.lanes.iter().map(|lane| lane.taken_to).sum()
    };
    // An instant first: an opening names its number, the copies that the monitor held then may leave, and
    // its state says where the rings lie.
    let stilled = gate
        .still(StillRequest {
            owner,
            machine: machine_of(socket).await?,
        })
        .await
        .context("still")?
        .into_inner();
    let instant = stilled.instant;
    gate.go_on(GoOnRequest {
        owner,
        instant,
        machine: machine_of(socket).await?,
    })
    .await
    .context("go on")?;
    let state = virtax_vmm::saved::decode(&stilled.state)
        .map_err(|error| anyhow::anyhow!("the state does not decode: {error:?}"))?;
    // The used ring of each transmit queue of a net: a net has pairs of rings, the second of each sends.
    let mut used = Vec::new();
    for device in &state.devices {
        if device.kind() != virtax_vmm::proto::saved::Kind::Net || device.held.is_none() {
            continue;
        }
        let queues = device.transport.iter().flat_map(|it| it.queues.iter());
        for (ring, queue) in queues.enumerate() {
            if queue.enabled && ring % 2 == 1 {
                used.push((device.name.clone(), ring, queue.used));
            }
        }
    }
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
    let (waiting, taken_before) = (in_the_ring(&standing), taken(&standing));
    gate.open(OpenRequest {
        owner,
        instant,
        machine: machine_of(socket).await?,
    })
    .await
    .context("open")?;
    // Until the queues have taken what waited and take nothing more: two looks that say the same.
    let mut taken_after = taken_before;
    for _ in 0..300 {
        tokio::time::sleep(std::time::Duration::from_millis(10)).await;
        let now = taken(&gate.look(LookRequest {}).await?.into_inner());
        if now == taken_after && now > taken_before {
            break;
        }
        taken_after = now;
    }
    let after = memory(&control, &region, size)?;
    let told = listed(&control)?;
    let resumed = orders.resume(ResumeRequest {}).await.is_ok();
    let page = usize::try_from(PAGE)?;
    let changed: std::collections::BTreeSet<u64> = (0..size / PAGE)
        .filter(|number| {
            let at = usize::try_from(*number).unwrap_or(usize::MAX) * page;
            before[at..at + page] != after[at..at + page]
        })
        .collect();
    let untold = changed.iter().filter(|number| !told.contains(number));
    let untold = untold.count();
    // The used index of each ring in both copies: two bytes behind the ring's flags. The machine's memory
    // below 3 GiB lies in the region at the same place.
    let index = |memory: &[u8], at: u64| -> Option<u16> {
        let at = usize::try_from(at + 2).ok()?;
        Some(u16::from_le_bytes([*memory.get(at)?, *memory.get(at + 1)?]))
    };
    let (mut moved, mut rings) = (0u64, Vec::new());
    let (mut all_changed, mut all_told) = (true, true);
    for (net, ring, at) in &used {
        let (Some(was), Some(is)) = (index(&before, *at), index(&after, *at)) else {
            anyhow::bail!("the used ring of {net} at {at:#x} is not in the region");
        };
        let on = (at + 2) / PAGE;
        let by = u64::from(is.wrapping_sub(was));
        if by > 0 {
            moved += by;
            all_changed &= changed.contains(&on);
            all_told &= told.contains(&on);
        }
        rings.push(format!(
            "{{\"net\":\"{net}\",\"ring\":{ring},\"used_index_before\":{was},\"used_index_after\":{is},\"page\":{on},\"page_changed\":{},\"page_told\":{}}}",
            changed.contains(&on),
            told.contains(&on)
        ));
    }
    println!(
        "{{\"frames_in_the_ring\":{waiting},\"taken_while_paused\":{},\"used_index_moved\":{moved},\"used_index_pages_changed\":{},\"used_index_pages_told\":{},\"pages_changed\":{},\"pages_told\":{},\"changed_and_not_told\":{untold},\"stood_still_to_the_end\":{resumed},\"rings\":[{}]}}",
        taken_after - taken_before,
        moved > 0 && all_changed,
        moved > 0 && all_told,
        changed.len(),
        told.len(),
        rings.join(",")
    );
    Ok(())
}

/// Whether a machine that stands still changes, and whether the module's list says each page that did.
/// Where one ring of a net lies in the machine's memory.
struct Ring {
    net: String,
    ring: usize,
    size: u64,
    avail: u64,
    used: u64,
}

/// Reads the rings' own words from the machine's memory, without stopping the machine.
async fn rings(
    socket: &str,
    region: &str,
    size: u64,
    owner: Option<u64>,
    file: &str,
) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    if !std::path::Path::new(file).exists() {
        let mut orders = VmmClient::new(virtax_program::unix_channel(socket))
            .max_decoding_message_size(usize::MAX);
        let mut gate = GateClient::new(virtax_program::unix_channel(socket))
            .max_decoding_message_size(usize::MAX);
        let bytes = match owner {
            Some(owner) => {
                let stilled = gate
                    .still(StillRequest {
                        owner,
                        machine: machine_of(socket).await?,
                    })
                    .await
                    .context("still")?
                    .into_inner();
                let instant = stilled.instant;
                gate.go_on(GoOnRequest {
                    owner,
                    instant,
                    machine: machine_of(socket).await?,
                })
                .await
                .context("go on")?;
                stilled.state
            }
            None => {
                orders.pause(PauseRequest {}).await.context("pause")?;
                let saved = orders.save(SaveRequest {}).await;
                orders.resume(ResumeRequest {}).await.context("resume")?;
                saved.context("save")?.into_inner().bytes
            }
        };
        let state = virtax_vmm::saved::decode(&bytes)
            .map_err(|error| anyhow::anyhow!("the state does not decode: {error:?}"))?;
        let mut lines = String::new();
        for device in &state.devices {
            if device.kind() != virtax_vmm::proto::saved::Kind::Net {
                continue;
            }
            let queues = device.transport.iter().flat_map(|it| it.queues.iter());
            for (ring, queue) in queues.enumerate().filter(|(_, queue)| queue.enabled) {
                lines.push_str(&format!(
                    "{} {ring} {} {} {}\n",
                    device.name, queue.size, queue.avail, queue.used
                ));
            }
        }
        std::fs::write(file, lines)?;
    }
    let known: Vec<Ring> = std::fs::read_to_string(file)?
        .lines()
        .filter_map(|line| {
            let mut words = line.split(' ');
            Some(Ring {
                net: words.next()?.to_owned(),
                ring: words.next()?.parse().ok()?,
                size: words.next()?.parse().ok()?,
                avail: words.next()?.parse().ok()?,
                used: words.next()?.parse().ok()?,
            })
        })
        .collect();
    // Two bytes at an address of the machine. Its memory below 3 GiB lies in the region at the same place.
    let word = |at: u64| -> anyhow::Result<u16> {
        anyhow::ensure!(at + 2 <= size, "the address {at:#x} is not in the region");
        let mut page = vec![0u8; usize::try_from(PAGE)?];
        let pages = virtax_host_module::Pages {
            from: Bytes(at / PAGE * PAGE),
            size: Bytes(PAGE),
        };
        control
            .read(&region, pages, &mut page)
            .context("read")?
            .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
        let inside = usize::try_from(at % PAGE)?;
        match page.get(inside..inside + 2) {
            Some(&[low, high]) => Ok(u16::from_le_bytes([low, high])),
            // The two bytes lie on two pages: not the case for a ring that starts on a page.
            _ => anyhow::bail!("the word at {at:#x} lies on two pages"),
        }
    };
    let mut out = Vec::new();
    for ring in &known {
        out.push(format!(
            "{{\"net\":\"{}\",\"ring\":{},\"what\":\"{}\",\"avail\":{},\"used\":{},\"machine_wants_no_interrupt\":{},\"machine_wants_an_interrupt_at_used\":{},\"device_wants_no_kick\":{},\"device_wants_a_kick_at_avail\":{}}}",
            ring.net,
            ring.ring,
            match ring.ring {
                // A net has pairs of rings and one more for orders to the card.
                last if last % 2 == 0
                    && !known
                        .iter()
                        .any(|other| other.net == ring.net && other.ring > last) =>
                {
                    "control"
                }
                even if even % 2 == 0 => "receive",
                _ => "transmit",
            },
            word(ring.avail + 2)?,
            word(ring.used + 2)?,
            word(ring.avail)? & 1,
            word(ring.avail + 4 + 2 * ring.size)?,
            word(ring.used)? & 1,
            word(ring.used + 4 + 8 * ring.size)?,
        ));
    }
    println!("[{}]", out.join(","));
    Ok(())
}

/// How a machine is made to stand for [`stands`].
#[derive(Clone, Copy)]
enum Stands {
    Still(u64),
    Paused,
    Quiet,
    AsIs,
}

async fn stands(
    socket: &str,
    region: &str,
    size: u64,
    how: Stands,
    wait: std::time::Duration,
    says: bool,
) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    let mut orders =
        VmmClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(usize::MAX);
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
    let mut instant = 0;
    match how {
        Stands::Still(owner) => {
            let stilled = gate
                .still(StillRequest {
                    owner,
                    machine: machine_of(socket).await?,
                })
                .await
                .context("still")?;
            instant = stilled.into_inner().instant;
        }
        Stands::Paused => drop(orders.pause(PauseRequest {}).await.context("pause")?),
        Stands::Quiet => {
            orders.pause(PauseRequest {}).await.context("pause")?;
            orders.save(SaveRequest {}).await.context("save")?;
        }
        Stands::AsIs => {}
    }
    listed(&control)?;
    let before = memory(&control, &region, size)?;
    if says {
        // For who wants to do something to the machine between the two copies, and not before the first.
        println!("copied");
        std::io::stdout().flush()?;
    }
    tokio::time::sleep(wait).await;
    let after = memory(&control, &region, size)?;
    let told = listed(&control)?;
    let went_on = match how {
        Stands::Still(owner) => gate
            .go_on(GoOnRequest {
                owner,
                instant,
                machine: machine_of(socket).await?,
            })
            .await
            .is_ok(),
        Stands::Paused | Stands::Quiet => orders.resume(ResumeRequest {}).await.is_ok(),
        Stands::AsIs => true,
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
        match how {
            Stands::Still(_) => "still for a save",
            Stands::Paused => "processors paused only",
            Stands::Quiet => "paused and its state taken",
            Stands::AsIs => "as it is",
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
    listed: bool,
) -> anyhow::Result<()> {
    let region = RegionName::try_from(region).context("the region's name")?;
    let control = Control::open().context("the host module")?;
    let mut gate =
        GateClient::new(virtax_program::unix_channel(socket)).max_decoding_message_size(usize::MAX);
    // The machine that this monitor has: each word names it.
    let machine = machine_of(socket).await?;
    let mut out = std::io::stdout().lock();
    // The list is emptied first: what it says after the first instant is what was written since now.
    control
        .written(&region, Bytes(size))
        .context("written")?
        .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
    let mut left_before = None;
    for _ in 0..saves {
        let whole = Instant::now();
        let stilled = match gate
            .still(StillRequest {
                owner,
                machine: machine.clone(),
            })
            .await
        {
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
        // Without the list this is no saver's work: it is for finding out what the asking costs the machine.
        let runs = match listed {
            true => control
                .written(&region, Bytes(size))
                .context("written")?
                .map_err(|missing| anyhow::anyhow!("{missing:?}"))?,
            false => Vec::new(),
        };
        let written_us = us(started);
        let pages: u64 = runs.iter().map(|run| run.size.0 / PAGE).sum();
        let started = Instant::now();
        let instant = stilled.instant;
        let went_on = gate
            .go_on(GoOnRequest {
                owner,
                instant,
                machine: machine.clone(),
            })
            .await;
        let go_on_us = us(started);
        // Both orders and what lies between them, as seen from here: longer than the machine stood, by the
        // way of each order. How long it stood is what the vmm says in the answer of the second one.
        let orders_us = us(whole);
        let stood_us = went_on
            .as_ref()
            .map_or(0, |standing| standing.get_ref().stood_us);
        // What the state of this instant holds, and what the gate said in the same answer: they have to agree.
        let state = virtax_vmm::saved::decode(&stilled.state)
            .map_err(|error| anyhow::anyhow!("the state does not decode: {error:?}"))?;
        let standing = stilled.standing.unwrap_or_default();
        let (mut nets, mut waiting, mut differ, mut queues) = (0u32, 0u64, 0u32, 0usize);
        // The copies that the monitor holds at this instant: an opening that names it reaches all of them.
        let copies: u64 = standing
            .lanes
            .iter()
            .map(|lane| lane.taken_to.saturating_sub(lane.next))
            .sum();
        let buffered: u64 = standing.lanes.iter().map(|lane| lane.buffered_bytes).sum();
        // The frames that have left since the machine was made, as the gate counts them at this instant: the
        // difference to the instant before is what really left meanwhile, not what was allowed to.
        let left_so_far: u64 = standing.lanes.iter().map(|lane| lane.next).sum();
        let left = left_so_far.saturating_sub(left_before.unwrap_or(left_so_far));
        left_before = Some(left_so_far);
        for device in &state.devices {
            let Some(held) = &device.held else { continue };
            nets += 1;
            for queue in &held.queues {
                queues += 1;
                waiting += queue.end.saturating_sub(queue.next);
                let said = standing
                    .lanes
                    .iter()
                    .find(|lane| lane.net == device.name && lane.queue == queue.queue);
                // A state holds what the monitor has taken as sent: its copies are no part of it.
                if said
                    .is_none_or(|lane| lane.taken_to != queue.next || lane.waiting_to != queue.end)
                {
                    differ += 1;
                }
            }
        }
        // A queue that the gate knows and the state says nothing of differs too.
        differ += u32::try_from(standing.lanes.len().saturating_sub(queues)).unwrap_or(u32::MAX);
        let opened = match went_on {
            Ok(_) => gate
                .open(OpenRequest {
                    owner,
                    instant,
                    machine: machine.clone(),
                })
                .await
                .map(|_| copies)
                .map_err(|status| status.message().to_owned()),
            Err(status) => Err(format!("go on: {}", status.message())),
        };
        match opened {
            Ok(frames) => writeln!(
                out,
                "{{\"still_us\":{still_us},\"pause_us\":{},\"state_us\":{},\"state_bytes\":{},\"written_us\":{written_us},\"runs\":{},\"pages\":{pages},\"go_on_us\":{go_on_us},\"stood_us\":{stood_us},\"orders_us\":{orders_us},\"nets_with_a_gate\":{nets},\"frames_opened\":{frames},\"frames_in_the_ring\":{waiting},\"buffered_bytes\":{buffered},\"frames_left_since_the_instant_before\":{left},\"frames_left_so_far\":{left_so_far},\"state_and_gate_differ\":{differ},\"instant\":{instant},\"steps\":\"{}\"}}",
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
            if !standing.no_life.is_empty() {
                // Said beside the queues, on the other output: who reads the lines of JSON reads only those.
                eprintln!("the gate has no life: {}", standing.no_life);
            }
            for lane in standing.lanes {
                println!(
                    "{{\"owner\":{},\"instant\":{},\"net\":\"{}\",\"queue\":{},\"next\":{},\"open_to\":{},\"taken_to\":{},\"waiting_to\":{},\"buffered_bytes\":{},\"thrown_away\":{},\"lost\":{}}}",
                    standing.owner,
                    standing.instant,
                    lane.net,
                    lane.queue,
                    lane.next,
                    lane.open_to,
                    lane.taken_to,
                    lane.waiting_to,
                    lane.buffered_bytes,
                    lane.thrown_away,
                    lane.lost
                );
            }
            return Ok(());
        }
        // An instant and nothing else: its number. What the monitor holds then is what an opening that names
        // the number lets leave.
        ["instant", socket, owner] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket))
                .max_decoding_message_size(usize::MAX);
            let owner = owner.parse()?;
            let instant = gate
                .still(StillRequest {
                    owner,
                    machine: machine_of(socket).await?,
                })
                .await?
                .into_inner()
                .instant;
            gate.go_on(GoOnRequest {
                owner,
                instant,
                machine: machine_of(socket).await?,
            })
            .await?;
            println!("{instant}");
            return Ok(());
        }
        // The word that the save of an instant is agreed. Without a number: an instant first, and then the word
        // for it.
        ["open", socket, owner, rest @ ..] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket))
                .max_decoding_message_size(usize::MAX);
            let owner = owner.parse()?;
            let instant = match rest {
                [instant] => instant.parse()?,
                [] => {
                    let instant = gate
                        .still(StillRequest {
                            owner,
                            machine: machine_of(socket).await?,
                        })
                        .await?
                        .into_inner()
                        .instant;
                    gate.go_on(GoOnRequest {
                        owner,
                        instant,
                        machine: machine_of(socket).await?,
                    })
                    .await?;
                    instant
                }
                _ => anyhow::bail!("open <vmm socket> <owner> [instant]"),
            };
            gate.open(OpenRequest {
                owner,
                instant,
                machine: machine_of(socket).await?,
            })
            .await?;
            println!("{instant}");
            return Ok(());
        }
        ["pump", socket, owner, save, rest @ ..] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let owner = owner.parse()?;
            let save = std::time::Duration::from_micros(save.parse()?);
            // With a region and its size, the list of written pages is asked at each instant, between the
            // two orders, as a saver has to.
            let (file, listed) = match rest {
                [] => (None, None),
                [file] => (Some(file), None),
                [file, region, size] => (
                    Some(file),
                    Some((
                        Control::open().context("the host module")?,
                        RegionName::try_from(*region).context("the region's name")?,
                        Bytes(size.parse()?),
                    )),
                ),
                _ => anyhow::bail!(
                    "pump <vmm socket> <owner> <microseconds> [file [<region> <bytes of the region>]]"
                ),
            };
            let mut rounds = match file {
                Some(file) => Some(std::fs::File::create(file)?),
                None => None,
            };
            let started = Instant::now();
            let mut unanswered = 0;
            loop {
                // A stand-in that is started before its monitor listens waits for it: without that it ended
                // at its first look, unseen, and the machine that came later had nothing to open its gate.
                let standing = match gate.look(LookRequest {}).await {
                    Ok(standing) => {
                        unanswered = 0;
                        standing.into_inner()
                    }
                    Err(status) => {
                        unanswered += 1;
                        anyhow::ensure!(
                            unanswered < 600,
                            "the monitor at {socket} has not answered for a minute: {}",
                            status.message()
                        );
                        tokio::time::sleep(std::time::Duration::from_millis(100)).await;
                        continue;
                    }
                };
                // A word names the machine: the one that this monitor has now.
                let machine = standing.machine.clone();
                let waits = standing
                    .lanes
                    .iter()
                    .any(|lane| lane.waiting_to > lane.open_to);
                if !waits {
                    tokio::time::sleep(std::time::Duration::from_micros(200)).await;
                    continue;
                }
                // Output waits, in the monitor's buffer or behind it in the ring: that begins an instant. A copy
                // leaves when an opening names the instant after which it was taken, or a later one.
                let stilled = match gate
                    .still(StillRequest {
                        owner,
                        machine: machine.clone(),
                    })
                    .await
                {
                    Ok(stilled) => stilled.into_inner(),
                    // A machine that does not run yet, or that something else holds: try again.
                    Err(_) => {
                        tokio::time::sleep(std::time::Duration::from_micros(1000)).await;
                        continue;
                    }
                };
                let instant = stilled.instant;
                let mut pages = 0;
                if let Some((control, region, size)) = &listed {
                    let runs = control
                        .written(region, *size)
                        .context("written")?
                        .map_err(|missing| anyhow::anyhow!("{missing:?}"))?;
                    pages = runs.iter().map(|run| run.size.0 / PAGE).sum();
                }
                // A word that the gate does not take is no end of a saver. The machine can be built anew
                // between two of its words, and then the instant is one of a life that is over: the gate
                // says so by name, and the saver goes on with the next instant.
                if let Err(refused) = gate
                    .go_on(GoOnRequest {
                        owner,
                        instant,
                        machine: machine.clone(),
                    })
                    .await
                {
                    eprintln!("go on {instant}: {}", refused.message());
                    continue;
                }
                // The copies that the monitor held at the instant: they leave one save later, and nothing that
                // the machine hands over meanwhile.
                let frames: u64 = stilled
                    .standing
                    .iter()
                    .flat_map(|standing| &standing.lanes)
                    .map(|lane| lane.taken_to.saturating_sub(lane.next))
                    .sum();
                tokio::time::sleep(save).await;
                if let Err(refused) = gate
                    .open(OpenRequest {
                        owner,
                        instant,
                        machine,
                    })
                    .await
                {
                    eprintln!("open {instant}: {}", refused.message());
                    continue;
                }
                if let Some(rounds) = &mut rounds {
                    writeln!(rounds, "{} {frames} {pages}", us(started))?;
                    rounds.flush()?;
                }
            }
        }
        [
            "still",
            socket,
            owner,
            region,
            size,
            saves,
            between,
            rest @ ..,
        ] => {
            let listed = match rest {
                [] => true,
                ["unlisted"] => false,
                _ => anyhow::bail!("still ... [unlisted]"),
            };
            return still(
                socket,
                owner.parse()?,
                region,
                size.parse()?,
                saves.parse()?,
                std::time::Duration::from_micros(between.parse()?),
                listed,
            )
            .await;
        }
        ["go-on", socket, owner] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let owner = owner.parse()?;
            // The instant for which it stands, as the gate says it: this helper comes after a stand-in
            // that was ended and took the number with it.
            let instant = gate.look(LookRequest {}).await?.into_inner().stands;
            match gate
                .go_on(GoOnRequest {
                    owner,
                    instant,
                    machine: machine_of(socket).await?,
                })
                .await
            {
                Ok(_) => println!("it stood still and goes on"),
                Err(status) => println!("{}", status.message()),
            }
            return Ok(());
        }
        ["leave", socket, owner] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket))
                .max_decoding_message_size(usize::MAX);
            let owner = owner.parse()?;
            match gate
                .still(StillRequest {
                    owner,
                    machine: machine_of(socket).await?,
                })
                .await
            {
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
        ["rings", socket, region, size, owner, file] => {
            let owner = match *owner {
                "-" => None,
                owner => Some(owner.parse()?),
            };
            return rings(socket, region, size.parse()?, owner, file).await;
        }
        // With "new" and a folder this asker is who gives the owner number out, and keeps to the giver's
        // rule (virtax_vmm::hold::given): the number is written down for this monitor, file and folder
        // synced, before it is said to be new, and a number that is not above the last one written is not.
        ["close", socket, owner, rest @ ..] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let owner = owner.parse()?;
            // `new` is the caller's own word that the number was never used for the machine that this
            // monitor gets next. No record is kept here: this monitor has no machine yet, and a record is
            // kept under a machine's id (`virtax_vmm::hold::given`). So it is said only where it is true
            // without one: on a server made for one round, for a machine that is made after this word and
            // given to no second monitor.
            let owner_is_new = match rest {
                [] => false,
                ["new"] => true,
                _ => anyhow::bail!("close <vmm socket> <owner> [new]"),
            };
            let closing = CloseRequest {
                owner,
                owner_is_new,
            };
            match gate.close(closing).await {
                Ok(_) => println!("closed"),
                Err(status) => println!("{}", status.message()),
            }
            return Ok(());
        }
        ["word", socket, owner] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let owner = owner.parse()?;
            match gate
                .go_on(GoOnRequest {
                    owner,
                    instant: 0,
                    machine: machine_of(socket).await?,
                })
                .await
            {
                Ok(_) => println!("taken"),
                Err(status) => println!("{}", status.message()),
            }
            return Ok(());
        }
        ["gate", socket] => {
            let mut gate = GateClient::new(virtax_program::unix_channel(*socket));
            let standing = gate.look(LookRequest {}).await?.into_inner();
            println!(
                "{{\"owner\":{},\"is_refused\":{},\"refused\":{:?},\"stands\":{},\"instant\":{}}}",
                standing.owner,
                standing.is_refused,
                standing.refused,
                standing.stands,
                standing.instant
            );
            return Ok(());
        }
        ["quiet", socket] => {
            let mut orders = VmmClient::new(virtax_program::unix_channel(*socket))
                .max_decoding_message_size(usize::MAX);
            let paused = orders.pause(PauseRequest {}).await;
            let saved = orders.save(SaveRequest {}).await;
            match (paused, saved) {
                (Ok(_), Ok(_)) => println!("it is paused and its devices are quiet"),
                (paused, saved) => println!(
                    "pause: {}; save: {}",
                    paused.map_or_else(|status| status.message().to_owned(), |_| "done".into()),
                    saved.map_or_else(|status| status.message().to_owned(), |_| "done".into())
                ),
            }
            return Ok(());
        }
        ["blink", socket, times, between, how, rest @ ..] => {
            // With a region and its size, the list of written pages is asked each time too, and thrown away.
            let listed = match rest {
                [] => None,
                [region, size] => Some((
                    Control::open().context("the host module")?,
                    RegionName::try_from(*region).context("the region's name")?,
                    Bytes(size.parse()?),
                )),
                _ => anyhow::bail!("blink ... [<region> <bytes of the region>]"),
            };
            let mut orders = VmmClient::new(virtax_program::unix_channel(*socket))
                .max_decoding_message_size(usize::MAX);
            let between = std::time::Duration::from_micros(between.parse()?);
            let saved = match *how {
                "saved" => true,
                "paused" => false,
                other => anyhow::bail!("blink ... paused or saved, not {other}"),
            };
            let (mut whole, mut broken, mut stood) = (0u64, 0u64, Vec::new());
            for _ in 0..times.parse::<u64>()? {
                let started = Instant::now();
                let mut well = orders.pause(PauseRequest {}).await.is_ok();
                if saved {
                    well &= orders.save(SaveRequest {}).await.is_ok();
                }
                if let Some((control, region, size)) = &listed {
                    well &= matches!(control.written(region, *size), Ok(Ok(_)));
                }
                well &= orders.resume(ResumeRequest {}).await.is_ok();
                stood.push(us(started));
                if well {
                    whole += 1;
                } else {
                    broken += 1;
                }
                // One line for every 200 times, so that whoever ends this still knows how it went.
                if (whole + broken) % 200 == 0 {
                    stood.sort_unstable();
                    println!(
                        "{{\"how\":\"{how}\",\"list_asked\":{},\"whole\":{whole},\"broken\":{broken},\"stood_us_middle\":{}}}",
                        listed.is_some(),
                        stood.get(stood.len() / 2).copied().unwrap_or(0)
                    );
                    stood.clear();
                }
                tokio::time::sleep(between).await;
            }
            return Ok(());
        }
        // An order pauses the machine: its processors stand, and its devices go on.
        ["pause", socket] => {
            let mut orders = VmmClient::new(virtax_program::unix_channel(*socket));
            match orders.pause(PauseRequest {}).await {
                Ok(_) => println!("paused"),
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
        ["stands", socket, region, size, owner, wait, rest @ ..] => {
            let says = match rest {
                [] => false,
                ["say"] => true,
                _ => anyhow::bail!("stands <vmm socket> <region> <bytes> <owner> <ms> [say]"),
            };
            let how = match *owner {
                "-" => Stands::Paused,
                "quiet" => Stands::Quiet,
                "asis" => Stands::AsIs,
                owner => Stands::Still(owner.parse()?),
            };
            let wait = std::time::Duration::from_millis(wait.parse()?);
            return stands(socket, region, size.parse()?, how, wait, says).await;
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
            "usage: save-cost regions | busy <vmm socket>... | run <vmm socket> <region> <bytes of the region> [file] | look <vmm socket> | instant <vmm socket> <owner> | open <vmm socket> <owner> [instant] | pump <vmm socket> <owner> <microseconds> [file [<region> <bytes of the region>]] | shown <vmm socket> <region> <bytes of the region> <owner> | still <vmm socket> <owner> <region> <bytes of the region> <saves> <microseconds between> [unlisted] | go-on <vmm socket> <owner> | leave <vmm socket> <owner> | resume <vmm socket> | pause <vmm socket> | phase <vmm socket> | close <vmm socket> <owner> [new] | word <vmm socket> <owner> | gate <vmm socket> | quiet <vmm socket> | rings <vmm socket> <region> <bytes of the region> <owner or -> <file> | blink <vmm socket> <times> <microseconds between> <paused or saved> | stands <vmm socket> <region> <bytes of the region> <owner, - or quiet> <milliseconds>"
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
