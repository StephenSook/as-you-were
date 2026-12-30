//! Has this Linux take the dead one's memory and load the next second one, before the server's own system starts: that
//! needs more memory than there is right after a crash.

use crate::steps::Steps;
use std::fs::{self, File};
use std::path::Path;
use std::process::Command;
use std::time::{Duration, Instant};

/// raise/arm. It lies on the server's own drive.
const PROGRAM: &str = "/usr/lib/raise/raise";
/// How it begins each of its reasons.
const MISSING: &str = "NOT PROTECTED: ";
const LOG: &str = "/run/raise/grow.txt";
/// How long the server's own system waits for it. The kernel can be stuck in it, and nobody could log in then.
const PATIENCE: Duration = Duration::from_secs(60);

pub fn grow(steps: &Steps) {
    match run(Command::new(PROGRAM).args(["grow", "--early"]), Path::new(LOG), PATIENCE) {
        Ok(said) => said.lines().for_each(|line| steps.done(line)),
        Err(why) => steps.done(&format!("{MISSING}{PROGRAM}: {why}")),
    }
}

/// What it said. It is not ended when it takes too long: half of the memory is no better than all of it a little later,
/// and until it is done `raise loaded` says that this server is not protected.
fn run(command: &mut Command, log: &Path, most: Duration) -> Result<String, String> {
    let failed = |error: std::io::Error| format!("{}: {error}", log.display());
    // A file, because nobody may be there any more to read a pipe.
    let file = File::create(log).map_err(failed)?;
    let errors = file.try_clone().map_err(failed)?;
    let mut program = command.stdout(file).stderr(errors).spawn().map_err(|error| error.to_string())?;
    let begun = Instant::now();
    let ended = loop {
        if let Some(ended) = program.try_wait().map_err(|error| error.to_string())? {
            break ended;
        }
        if begun.elapsed() > most {
            return Err(format!("not done after {} ms, it goes on beside the server's own system", most.as_millis()));
        }
        std::thread::sleep(Duration::from_millis(2));
    };
    let said = fs::read_to_string(log).map_err(failed)?;
    // It ends with an error when something is missing, and each reason is a line of what it said. One that was killed, or
    // that could not begin, has said no reason.
    if ended.success() || said.lines().any(|line| line.starts_with(MISSING)) {
        Ok(said)
    } else {
        Err([&*format!("it ended with {ended}")].into_iter().chain(said.lines()).collect::<Vec<_>>().join("; "))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn log(name: &str) -> std::path::PathBuf {
        std::env::temp_dir().join(format!("raise-next-grow-{name}-{}", std::process::id()))
    }

    #[test]
    fn what_it_says_is_heard_also_when_it_fails() {
        let log = log("said");
        let mut program = Command::new("sh");
        program.args(["-c", "echo 'this Linux has more'; echo 'NOT PROTECTED: so' >&2; exit 1"]);
        let said = run(&mut program, &log, Duration::from_secs(10));
        fs::remove_file(&log).expect("removed");
        assert_eq!(said.as_deref(), Ok("this Linux has more\nNOT PROTECTED: so\n"));
        // An end without a reason is one itself, whether it said nothing or something else.
        for (words, why) in [
            ("exit 1", "it ended with exit status: 1"),
            ("echo 'this Linux has more'; exit 2", "it ended with exit status: 2; this Linux has more"),
            ("kill -9 $$", "it ended with signal: 9 (SIGKILL)"),
        ] {
            let said = run(Command::new("sh").args(["-c", words]), &log, Duration::from_secs(10));
            assert_eq!(said, Err(why.into()));
        }
        assert_eq!(run(Command::new("sh").args(["-c", "true"]), &log, PATIENCE), Ok(String::new()));
        assert!(run(&mut Command::new("/no/such/program"), &log, PATIENCE).is_err());
        fs::remove_file(&log).expect("removed");
    }

    #[test]
    fn one_that_is_stuck_holds_nothing_up_and_goes_on() {
        let (log, after) = (log("stuck"), log("after"));
        let words = format!("sleep 1; echo done > {}", after.display());
        let begun = Instant::now();
        let said = run(Command::new("sh").args(["-c", &words]), &log, Duration::from_millis(50));
        assert!(said.expect_err("too late").starts_with("not done after 50 ms"));
        assert!(begun.elapsed() < Duration::from_millis(900));
        while !fs::read_to_string(&after).is_ok_and(|text| text == "done\n") {
            assert!(begun.elapsed() < Duration::from_secs(20), "it was ended");
            std::thread::sleep(Duration::from_millis(10));
        }
        [log, after].iter().for_each(|file| fs::remove_file(file).expect("removed"));
    }
}
