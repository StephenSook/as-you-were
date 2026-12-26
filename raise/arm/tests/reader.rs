//! What becomes of `raise` when whoever reads its words has gone, as with `raise ... | head`. A word that only tells ends
//! there. One that changes something goes on to its end, because half of it is worse than none or all.

use std::io;
use std::os::unix::process::ExitStatusExt;
use std::process::{Command, ExitStatus};

/// With an option that there is not, so that nothing happens before the first line but reading the words.
fn unread(words: &[&str]) -> ExitStatus {
    let (reader, writer) = io::pipe().expect("a pipe");
    drop(reader);
    let mut raise = Command::new(env!("CARGO_BIN_EXE_raise"));
    raise.args(words).stdout(writer).status().expect("raise runs")
}

#[test]
fn raise_grow_goes_on_when_nobody_reads() {
    let done = unread(&["grow", "--early", "--no-such-option"]);
    assert_eq!((done.code(), done.signal()), (Some(1), None));
}

#[test]
fn a_word_that_only_tells_ends_like_any_other_program() {
    assert_eq!(unread(&["old"]).signal(), Some(libc::SIGPIPE));
}
