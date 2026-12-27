//! virtax's own description of a saved machine: what is read here has to fit its restore.

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let proto = "../../virtax/worker/vmm/proto";
    println!("cargo::rerun-if-changed={proto}/virtax/vmm/saved.proto");
    prost_build::Config::new().compile_fds(protox::compile(["virtax/vmm/saved.proto"], [proto])?)?;
    Ok(())
}
