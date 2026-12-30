fn main() -> Result<(), Box<dyn std::error::Error>> {
    println!("cargo::rerun-if-changed=../../worker/bin/proto");
    println!("cargo::rerun-if-changed=proto");
    let files = protox::compile(
        [
            "virtax/worker/reach.proto",
            "virtax/worker/protection.proto",
            "virtax/control/leading.proto",
        ],
        ["../../worker/bin/proto", "proto"],
    )?;
    tonic_prost_build::configure().compile_fds(files)?;
    Ok(())
}
