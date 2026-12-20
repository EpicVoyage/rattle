//! cli-parser: reads a comma-separated list of numbers from the command line (parsed by the proved
//! Rattle crate in rattle/parser) and prints them, their count and their sum.

use clap::Parser;
use std::process::ExitCode;

#[derive(Parser)]
#[command(version, about = "Sums a comma-separated list of numbers; the parsing is a proved Rattle crate")]
struct Arguments {
    /// The numbers, such as 3,10,250
    numbers: String,
    /// At most this many numbers
    #[arg(long, default_value_t = 64)]
    max: usize,
    /// Print only the sum
    #[arg(long)]
    quiet: bool,
}

fn main() -> ExitCode {
    let arguments = Arguments::parse();
    match cli_parser::parse_numbers(&arguments.numbers, arguments.max) {
        Ok(numbers) => {
            let sum: u64 = numbers.iter().map(|&n| n as u64).sum();
            if !arguments.quiet {
                println!("numbers: {numbers:?}");
                println!("count: {}", numbers.len());
            }
            println!("sum: {sum}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("error: {error}");
            eprintln!("  {}", arguments.numbers);
            eprintln!("  {}^", " ".repeat(error.position()));
            ExitCode::from(2)
        }
    }
}
