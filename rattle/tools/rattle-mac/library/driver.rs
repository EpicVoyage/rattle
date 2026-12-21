// SPDX-License-Identifier: Apache-2.0
fn main() -> Result<(), String> {
    let args: Vec<_> = std::env::args().collect();
    rattle_build::Config::new()
        .crate_(&args[1], &args[2])
        .deps(&["std"])
        .out_dir(&args[3])
        .unproved()
        .try_compile()?;
    Ok(())
}
