//! What one save of a running virtax machine costs, asked of virtax's own parts as they are: the vmm's Pause, Save
//! (`Vm::save_timed`) and Resume orders, and the host module's list of the pages written since it was last asked.
//!
//!   save-cost regions                     each region the module holds: name, bytes, whether a machine has it mapped
//!   save-cost busy <vmm socket>...        the sockets whose vmm holds a machine, with the machine's id
//!   save-cost run <vmm socket> <region> <bytes of the region> [file]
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
        ["run", socket, region, size] => (*socket, *region, *size),
        ["run", socket, region, size, file] => {
            listen((*socket).to_owned(), (*file).to_owned());
            (*socket, *region, *size)
        }
        _ => anyhow::bail!(
            "usage: save-cost regions | busy <vmm socket>... | run <vmm socket> <region> <bytes of the region> [file]"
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
