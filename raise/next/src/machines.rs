//! The machines that were kept, each one brought back on its own: one that cannot go on is named with its reason and
//! holds up none of the others.

use crate::programs;
use prost::Message;
use raise_state::record::Record;
use raise_state::state;
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;
use std::sync::Arc;
use std::time::Duration;
use tokio::process::Child;
use tokio::task::JoinSet;
use virtax_vmm::RestoreRequest;
use virtax_vmm::keep::{After, load};
use virtax_vmm::proto::kept::keeping_client::KeepingClient;
use virtax_vmm::proto::kept::{ComeBack, Exit, KeepRequest};
use virtax_vmm::proto::saved;
use virtax_vmm::vmm_client::VmmClient;

/// The file without which nothing in a machine's folder is a machine (docs/KEPT.md). The folder of one that ended stays,
/// and so does the one of a machine that was never kept: they are not here to go on, and virtax starts what is to run.
const ORDER: &str = "order";

/// The names of all machines that were kept. A name that begins with a dot is none (docs/KEPT.md).
pub fn kept(folder: &Path) -> Result<Vec<String>, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", folder.display());
    let mut names = Vec::new();
    let entries = match fs::read_dir(folder) {
        // The monitor of a kept machine makes it, and none ran here yet.
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(names),
        entries => entries.map_err(failed)?,
    };
    for entry in entries {
        let entry = entry.map_err(failed)?;
        let name = entry.file_name();
        let name = name.to_str().ok_or_else(|| format!("{name:?} is no name of a machine"))?;
        if !name.starts_with('.') && entry.path().join(ORDER).exists() {
            names.push(name.to_owned());
        }
    }
    names.sort();
    Ok(names)
}

/// Has each machine go on by `go_on`, all at the same time. `said` hears of each one as soon as it is over, and the
/// answer has why the others do not go on.
pub async fn each<F, Work>(
    machines: &[String],
    patience: Duration,
    go_on: F,
    mut said: impl FnMut(&str, &Result<(), String>),
) -> BTreeMap<String, String>
where
    F: Fn(String) -> Work,
    Work: Future<Output = Result<(), String>> + Send + 'static,
{
    let mut all = JoinSet::new();
    let mut names = BTreeMap::new();
    for machine in machines {
        let work = go_on(machine.clone());
        let task = all.spawn(async move {
            let done = tokio::time::timeout(patience, work).await;
            done.unwrap_or_else(|_| Err(format!("it was not back after {} ms", patience.as_millis())))
        });
        names.insert(task.id(), machine.clone());
    }
    let mut refused = BTreeMap::new();
    while let Some(ended) = all.join_next_with_id().await {
        let (id, result) = match ended {
            Ok(ended) => ended,
            Err(error) => (error.id(), Err(format!("bringing it back broke off: {error}"))),
        };
        let Some(machine) = names.remove(&id) else { continue };
        said(&machine, &result);
        if let Err(why) = result {
            refused.insert(machine, why);
        }
    }
    refused
}

/// A monitor that is ended when nothing says that its machine runs. Not in an orderly way: that would take away what
/// is kept of the machine.
struct Monitor(Option<Child>);

impl Drop for Monitor {
    fn drop(&mut self) {
        if let Some(mut child) = self.0.take() {
            // ignored: it fails only when the monitor has ended
            let _ = child.start_kill();
        }
    }
}

fn exit(exit: state::Exit) -> Exit {
    Exit {
        processor: exit.processor,
        reason: exit.reason,
        port: exit.port,
        write: exit.write,
        place: exit.place,
        size: exit.size,
        count: exit.count,
        data: exit.data,
        part: exit.part,
        parts: exit.parts,
        open: exit.open,
        instruction: exit.instruction,
        inside: exit.inside,
    }
}

/// Brings one machine back: what the monitor kept of it, what the crash wrote down of its processors, and a new
/// monitor that goes on with both (docs/KEPT.md). `number` is the one of the record that counts.
pub async fn go_on(machine: String, room: Arc<Vec<u8>>, number: u64) -> Result<(), String> {
    let directory = Path::new(programs::MACHINES).join(&machine);
    let kept = load(&directory, After::Panic).map_err(|why| why.to_string())?;
    let record = Record::read(&room, number)?;
    let left = state::machine(&record, kept.crash).map_err(|why| why.to_string())?;
    // The reader has virtax's messages from the same file, but not the same types.
    let read = saved::State::decode(&left.state.encode_to_vec()[..]).map_err(|error| error.to_string())?;
    let mut state = kept.state;
    if read.present != state.present {
        return Err(format!("the crash has its processors {:?}, and its monitor {:?}", read.present, state.present));
    }
    (state.processors, state.chips) = (read.processors, read.chips);
    let exits = left.exits.into_iter().map(exit).collect();

    let socket = programs::socket(&machine);
    let mut monitor = Monitor(Some(programs::monitor(&socket)?));
    while !socket.exists() {
        let ended = monitor.0.as_mut().and_then(|child| child.try_wait().ok()?);
        if let Some(status) = ended {
            return Err(format!("its monitor ended: {status}"));
        }
        tokio::time::sleep(Duration::from_millis(1)).await;
    }
    let refused = |what: &'static str| move |status: tonic::Status| format!("{what}: {}", status.message());
    let channel = virtax_program::unix_channel(&socket);
    let back = Some(ComeBack { exits });
    let request = KeepRequest { directory: directory.display().to_string(), back, or_unprotected: false };
    KeepingClient::new(channel.clone()).keep(request).await.map_err(refused("its monitor does not take it back"))?;
    let mut orders = VmmClient::new(channel);
    orders.prepare(kept.prepare).await.map_err(refused("it cannot be prepared"))?;
    let restore = RestoreRequest { state: virtax_vmm::saved::encode(&state), paused: Some(kept.paused) };
    orders.restore(restore).await.map_err(refused("it cannot go on"))?;
    // From here on it runs, and its monitor stays when this program ends.
    drop(monitor.0.take());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_folders_of_machines_are_machines() {
        let folder = std::env::temp_dir().join(format!("raise-next-machines-{}", std::process::id()));
        for name in ["two", "one", ".assets", "ended"] {
            fs::create_dir_all(folder.join(name)).expect("a folder");
            fs::write(folder.join(name).join(if name == "ended" { "access" } else { ORDER }), "").expect("a file");
        }
        fs::write(folder.join("note"), "").expect("a file");
        assert_eq!(kept(&folder), Ok(vec!["one".into(), "two".into()]));
        assert!(kept(&folder.join("note")).is_err_and(|why| why.contains("raise-next-machines")));
        fs::remove_dir_all(&folder).expect("removed");
        assert_eq!(kept(&folder), Ok(vec![]));
    }

    #[tokio::test]
    async fn one_machine_that_cannot_go_on_holds_up_no_other() {
        let machines = ["bad", "good", "late", "wrong"].map(String::from);
        let mut heard = Vec::new();
        let go_on = |machine: String| async move {
            match &*machine {
                "bad" => Err("its tap is not there".into()),
                "late" => std::future::pending().await,
                "wrong" => panic!("planted by this test"),
                _ => Ok(()),
            }
        };
        let said = |machine: &str, result: &Result<(), String>| heard.push((machine.to_owned(), result.is_ok()));
        let refused = each(&machines, Duration::from_millis(50), go_on, said).await;
        assert_eq!(refused.keys().collect::<Vec<_>>(), ["bad", "late", "wrong"]);
        assert_eq!(refused["bad"], "its tap is not there");
        assert_eq!(refused["late"], "it was not back after 50 ms");
        assert!(refused["wrong"].contains("broke off"), "{}", refused["wrong"]);
        // Each one is heard of once, and the good one does not wait for the late one.
        assert_eq!(heard.len(), 4);
        assert_eq!(heard.last(), Some(&("late".into(), false)));
        assert!(heard.contains(&("good".into(), true)));
    }
}
