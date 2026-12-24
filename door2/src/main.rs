// SPDX-License-Identifier: Apache-2.0
use door2::{
    card::{Gone, Real},
    keeper::{Config, serve},
};
fn run() -> Result<(), Gone> {
    #[cfg(feature = "rig")]
    if std::env::args().nth(1).as_deref() == Some("round") {
        return door2::round::run();
    }
    let cfg = Config::from_env()?;
    match std::env::args().nth(1).as_deref() {
        Some("serve") => serve(cfg),
        Some("prepare") => Real::prepare(&cfg),
        _ => Err(Gone::Configuration),
    }
}
fn main() -> std::process::ExitCode {
    if let Err(err) = run() {
        eprintln!("keeper refused: {err:?}");
        return std::process::ExitCode::FAILURE;
    }
    std::process::ExitCode::SUCCESS
}
