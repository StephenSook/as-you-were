//! What goes on with the machines of a server whose Linux crashed. The first program of the second Linux (raise/first)
//! runs it once nobody can write into their memory any more, and starts the server's own system beside the machines
//! when it ends well. As `/mount` it only mounts that system, for a server on which no machine goes on.

mod drive;
mod files;
mod machines;
mod programs;
mod raid;
mod steps;

use drive::{REAL, SETTING, Setting};
use files::Files;
use programs::MACHINES;
use raise_first::host;
use raise_first::order::Order;
use raise_state::room::Room;
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::os::unix::fs::{PermissionsExt, symlink};
use std::path::Path;
use std::process::{Child, Command, ExitCode};
use std::sync::Arc;
use std::time::Duration;
use steps::Steps;

const USAGE: &str = "usage: raise-next check\n\
                     Whether this server's own system could be brought back in the second Linux: nothing, or one line that \
                     says why not.\n\
                     usage: raise-next image <folder>\n\
                     It puts this program and what it has to know of this server into a folder for the image of the \
                     second Linux\n(raise/image/build.sh --add <folder>), and prints the drivers that the image needs \
                     for it.";
/// Brings the network back (raise/net), and what it goes by. Its two outputs go into the file.
const NET: &str = "/bin/raise-net";
const NET_FILE: &str = "/keep/raise/net.json";
const NET_LOG: &str = "/run/raise/net.txt";
/// What the server's own system shares with this one. The first program takes the same along when it goes over there.
const ALONG: [&str; 5] = ["/dev", "/proc", "/sys", "/run", "/keep"];
/// How long one machine may take.
const PATIENCE: Duration = Duration::from_secs(30);

fn main() -> ExitCode {
    let words: Vec<String> = std::env::args().collect();
    let words: Vec<&str> = words.iter().map(String::as_str).collect();
    let name = Path::new(words.first().unwrap_or(&"")).file_name().unwrap_or_default();
    let done = match (name.to_str(), &words[1..]) {
        (Some("next"), []) => next(),
        (Some("mount"), []) => mount(),
        (_, ["check"]) => describe().map(|_| ()),
        (_, ["image", folder]) => image(Path::new(folder)),
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    };
    match done {
        Ok(()) => ExitCode::SUCCESS,
        Err(why) => {
            println!("raise-next: {why}");
            ExitCode::FAILURE
        }
    }
}

fn read(path: &str) -> Result<String, String> {
    fs::read_to_string(path).map(|text| text.trim().to_owned()).map_err(|error| format!("{path}: {error}"))
}

/// Without machines. The server is restarted soon after it, so what it needs for long is left to its next start.
fn mount() -> Result<(), String> {
    Setting::read(Path::new(SETTING))?.mount()?.iter().for_each(|wrong| println!("raise-next: {wrong}"));
    Ok(())
}

/// On the running server.
fn describe() -> Result<Setting, String> {
    let mounts = read("/proc/self/mountinfo")?;
    drive::describe(&mounts, &drive::NEEDED, Path::new("/sys"), Path::new("/dev"))
}

/// On the running server.
fn image(folder: &Path) -> Result<(), String> {
    let setting = describe()?;
    let write = || -> std::io::Result<()> {
        fs::create_dir_all(folder.join("raise"))?;
        fs::write(drive::under(folder, Path::new(SETTING)), serde_json::to_vec_pretty(&setting)?)?;
        fs::copy(std::env::current_exe()?, folder.join("next"))?;
        fs::set_permissions(folder.join("next"), fs::Permissions::from_mode(0o755))?;
        let mount = folder.join("mount");
        if mount.symlink_metadata().is_ok() {
            fs::remove_file(&mount)?;
        }
        symlink("next", mount)
    };
    write().map_err(|error| format!("{}: {error}", folder.display()))?;
    setting.drivers.iter().for_each(|driver| println!("{driver}"));
    Ok(())
}

fn next() -> Result<(), String> {
    let order = Order::read(&read("/proc/cmdline")?)?;
    let room = Path::new(host::ROOM);
    let steps = Steps::begin(room, order.number, Path::new(steps::FILE))?;
    let kept = machines::kept(Path::new(MACHINES))?;
    if kept.is_empty() {
        return Err("no machine was kept".into());
    }
    let boot = read("/proc/sys/kernel/random/boot_id")?;
    let files = Files { folder: files::FOLDER.into(), from: order.boot.clone(), boot };
    // Before anything can go wrong with one of them, and without it none may go on.
    kept.iter().try_for_each(|machine| files.write(machine, None, Some(&programs::socket(machine))))?;
    steps.done(&format!("the worker is told of {} machines", kept.len()));

    let done = go_on(&order, room, &kept, &files, &steps);
    if let Err(why) = &done {
        for machine in &kept {
            if let Err(error) = files.write(machine, Some(why), None) {
                steps.done(&error);
            }
        }
        steps.done(why);
    }
    done
}

fn go_on(order: &Order, room: &Path, kept: &[String], files: &Files, steps: &Steps) -> Result<(), String> {
    let network = network();
    let setting = Setting::read(Path::new(SETTING))?;
    setting.mount()?.iter().for_each(|wrong| steps.done(wrong));
    for from in ALONG {
        // What the network's program mounts there from now on is at both places.
        drive::attach(Path::new("none"), Path::new(from), "", libc::MS_SHARED | libc::MS_REC)?;
        let to = drive::under(Path::new(REAL), Path::new(from));
        drive::attach(Path::new(from), &to, "", libc::MS_BIND | libc::MS_REC)?;
    }
    // Everything has the name that it had in the dead Linux from here on, for this program and for what it starts.
    let over = std::os::unix::fs::chroot(REAL).and_then(|()| std::env::set_current_dir("/"));
    over.map_err(|error| format!("{REAL}: {error}"))?;
    steps.done("the server's own drives are there");

    // There is one processor yet, and no machine waits for the reading of another one.
    let mut runtime = tokio::runtime::Builder::new_multi_thread();
    let runtime = runtime.worker_threads(4).enable_all().build().map_err(|error| format!("no runtime: {error}"))?;
    let refused = runtime.block_on(async {
        let mut storage = programs::storage();
        steps.done(storage.as_ref().map_or_else(|why| &**why, |_| "the storage server is started"));
        let network = tokio::task::spawn_blocking(move || network.and_then(wait)).await;
        let network = network.unwrap_or_else(|error| Err(error.to_string()));
        // A machine without a network goes on all the same. The monitor refuses one whose way is not there.
        steps.done(network.as_ref().map_or_else(|why| &**why, |()| "the network is there"));
        let record = Arc::new(Room::open(room)?.to_vec());
        let said = |machine: &str, result: &Result<(), String>| match result {
            Ok(()) => steps.done(&format!("machine {machine} goes on")),
            Err(why) => {
                steps.done(&format!("machine {machine} does NOT go on: {why}"));
                if let Err(error) = files.write(machine, Some(why), None) {
                    steps.done(&error);
                }
            }
        };
        let one = |machine: String| machines::go_on(machine, record.clone(), order.number);
        let refused = machines::each(kept, PATIENCE, one, said).await;
        if let Ok(server) = &mut storage
            && let Ok(Some(status)) = server.try_wait()
        {
            steps.done(&format!("the storage server ended: {status}"));
        }
        Ok::<_, String>(refused)
    })?;
    if refused.len() == kept.len() {
        return Err(none(&refused));
    }
    // Only now, because it takes much of what the drives can do.
    if let Err(why) = setting.release() {
        steps.done(&format!("the server's drives are NOT made equal again: {why}"));
    }
    Ok(())
}

/// Why the server starts again although machines were kept.
fn none(refused: &BTreeMap<String, String>) -> String {
    let each: Vec<_> = refused.iter().map(|(machine, why)| format!("{machine}: {why}")).collect();
    format!("no machine goes on: {}", each.join("; "))
}

/// Starts to bring the network back. It has to be there before the first machine: a packet for one whose way is not
/// there yet is answered with an error.
fn network() -> Result<Child, String> {
    let failed = |error: std::io::Error| format!("{NET}: {error}");
    let log = File::create(NET_LOG).map_err(failed)?;
    let errors = log.try_clone().map_err(failed)?;
    Command::new(NET).args(["put", NET_FILE]).stdout(log).stderr(errors).spawn().map_err(failed)
}

fn wait(mut program: Child) -> Result<(), String> {
    match program.wait() {
        Ok(status) if status.success() => Ok(()),
        Ok(status) => {
            let said = fs::read_to_string(NET_LOG).unwrap_or_default();
            Err(format!("the network does not come back, {status}: {}", said.lines().last().unwrap_or_default()))
        }
        Err(error) => Err(format!("{NET}: {error}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_server_that_starts_again_says_why_for_each_machine() {
        let refused = [("one", "its tap is not there"), ("two", "the machine was still being started")];
        let refused = refused.map(|(machine, why)| (machine.into(), why.into())).into();
        assert_eq!(
            none(&refused),
            "no machine goes on: one: its tap is not there; two: the machine was still being started"
        );
    }

    #[test]
    fn a_folder_for_the_image_has_all_that_this_program_needs_there() {
        let folder = std::env::temp_dir().join(format!("raise-next-image-{}", std::process::id()));
        // This computer's own drive may be one that the program refuses; then it says so and leaves no folder.
        match image(&folder) {
            Err(why) => {
                println!("{why}");
                assert!(!folder.exists(), "{why}");
            }
            Ok(()) => {
                let setting = Setting::read(&drive::under(&folder, Path::new(SETTING))).expect("a setting");
                assert_eq!(setting.mounts[0].at, Path::new("/"));
                assert!(!setting.cards.is_empty());
                assert_eq!(fs::read_link(folder.join("mount")).expect("a link"), Path::new("next"));
                assert_eq!(fs::metadata(folder.join("next")).expect("a program").permissions().mode() & 0o777, 0o755);
                fs::remove_dir_all(folder).expect("removed");
            }
        }
    }
}
