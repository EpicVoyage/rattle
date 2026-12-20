//! (a) The example builds and runs: the binary, end to end.

use std::process::Command;

fn run(args: &[&str]) -> (i32, String, String) {
    let out = Command::new(env!("CARGO_BIN_EXE_cli-parser")).args(args).output().unwrap();
    (out.status.code().unwrap_or(-1), String::from_utf8_lossy(&out.stdout).into(), String::from_utf8_lossy(&out.stderr).into())
}

#[test]
fn sums_a_list() {
    let (code, out, _) = run(&["3,10,250"]);
    assert_eq!(code, 0);
    assert_eq!(out, "numbers: [3, 10, 250]\ncount: 3\nsum: 263\n");
}

#[test]
fn refuses_with_the_position() {
    let (code, _, err) = run(&["12,x4"]);
    assert_eq!(code, 2);
    assert!(err.starts_with("error: byte 3 is neither a digit nor a comma\n"), "{err}");
    let (code, _, err) = run(&["1,2,3", "--max", "2"]);
    assert_eq!(code, 2);
    assert!(err.contains("more than 2 numbers"), "{err}");
    let (code, _, err) = run(&["4294967296"]);
    assert_eq!(code, 2);
    assert!(err.contains("above 4294967295"), "{err}");
}

#[test]
fn clap_still_works() {
    let (code, out, _) = run(&["--help"]);
    assert_eq!(code, 0);
    assert!(out.contains("proved Rattle crate"), "{out}");
}
