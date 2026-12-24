//! No wait of a comeback is without an end. A drive that is there and does not answer keeps a program inside the kernel
//! for ever, where no signal ends it. So nobody waits for such a program longer than this: it stays where it is.

use std::io;
use std::process::{Child, ExitStatus};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

/// How the program ended, or none when it still runs after that time.
pub fn ended(child: &mut Child, limit: Duration) -> io::Result<Option<ExitStatus>> {
    let begun = Instant::now();
    loop {
        let status = child.try_wait()?;
        if status.is_some() || begun.elapsed() >= limit {
            return Ok(status);
        }
        thread::sleep(Duration::from_millis(20));
    }
}

/// What the work gives, or none when it is not done after that time, or cannot begin.
pub fn within<T: Send + 'static>(limit: Duration, work: impl FnOnce() -> T + Send + 'static) -> Option<T> {
    let (done, wait) = mpsc::channel();
    let worker = thread::Builder::new().spawn(move || {
        // ignored: after the limit nobody waits for it any more.
        let _ = done.send(work());
    });
    worker.ok()?;
    wait.recv_timeout(limit).ok()
}

/// Whether the steps of the program that goes on with the machines name one that runs again.
pub fn one_goes_on(steps: &str) -> bool {
    // "<time> ms machine <name> goes on", and nothing behind it.
    steps
        .lines()
        .any(|line| matches!(line.split_whitespace().collect::<Vec<_>>()[..], [_, "ms", "machine", _, "goes", "on"]))
}

#[cfg(test)]
mod tests {
    use std::process::Command;

    use super::*;

    const SHORT: Duration = Duration::from_millis(100);
    const LONG: Duration = Duration::from_secs(60);

    #[test]
    fn a_program_that_does_not_end_is_left_alone_after_the_limit() -> io::Result<()> {
        let begun = Instant::now();
        let mut child = Command::new("sleep").arg("50").spawn()?;
        assert!(ended(&mut child, SHORT)?.is_none());
        assert!(begun.elapsed() < Duration::from_secs(20));
        child.kill()?;
        assert!(ended(&mut child, LONG)?.is_some_and(|status| !status.success()));
        assert!(ended(&mut Command::new("true").spawn()?, LONG)?.is_some_and(|status| status.success()));
        Ok(())
    }

    #[test]
    fn work_that_is_not_done_is_left_alone_after_the_limit() {
        assert_eq!(within(LONG, || 5), Some(5));
        let begun = Instant::now();
        assert_eq!(within(SHORT, || thread::sleep(Duration::from_secs(50))), None);
        assert!(begun.elapsed() < Duration::from_secs(20));
    }

    #[test]
    fn only_a_machine_that_runs_again_counts() {
        let some = "   812 ms the storage server is started\n  1034 ms machine web-1 goes on\n";
        assert!(one_goes_on(some));
        for none in [
            "",
            "  1034 ms machine web-1 does NOT go on: its tap is not there\n",
            "  1034 ms no machine goes on: web-1: its tap is not there\n",
            "  1034 ms machine web-1 goes on when\n",
        ] {
            assert!(!one_goes_on(none), "{none}");
        }
    }
}
