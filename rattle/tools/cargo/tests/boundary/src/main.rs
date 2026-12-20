//! The child process of the abort tests: `boundary panic` or `boundary overflow`.

fn main() {
    let what = std::env::args().nth(1).unwrap_or_default();
    println!("before the call");
    use std::io::Write;
    std::io::stdout().flush().unwrap();
    match what.as_str() {
        "panic" => println!("kit_checked(9) = {}", unsafe { boundary::kit::kit_checked(9) }),
        "overflow" => println!("kit_depth = {}", unsafe { boundary::kit::kit_depth(100_000_000) }),
        "raw" => println!("raw = {}", unsafe { boundary::kit::ffi::kit_checked(1) }),
        _ => println!("kit_checked(2) = {}", unsafe { boundary::kit::kit_checked(2) }),
    }
    println!("after the call");
}
