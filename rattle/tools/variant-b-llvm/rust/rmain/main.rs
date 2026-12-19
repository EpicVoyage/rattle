// variant B: the other direction. A Rust program (its own main) links a Rattle object made through
// LLVM (tests/ffi_rust.rt) and calls Rattle's exported `rattle_square`; Rattle's `rust_mix` and
// `rust_sum` imports are defined here, and rust_sum calls back into Rattle. Exits 42 if all agree.
unsafe extern "C" {
    fn rattle_square(x: u32) -> u64;
}

#[unsafe(no_mangle)]
pub extern "C" fn rust_mix(a: u64, b: u64) -> u64 {
    a * 2 + b
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn rust_sum(values: *const u32, count: usize) -> u64 {
    (0..count).map(|i| unsafe { rattle_square(*values.add(i)) }).sum()
}

fn main() {
    let direct = unsafe { rattle_square(9) };
    let values = [1u32, 2, 3, 4];
    let summed = unsafe { rust_sum(values.as_ptr(), values.len()) };
    println!("rust main: rattle_square(9) = {direct}, sum of squares = {summed}");
    std::process::exit(if direct == 81 && summed == 30 { 42 } else { 1 });
}
