// variant B: the Rust half of tests/ffi_rust.rt. A plain Rust staticlib with a C ABI.
#![no_std]

extern "C" {
    fn rattle_square(x: u32) -> u64;
}

#[no_mangle]
pub extern "C" fn rust_mix(a: u64, b: u64) -> u64 {
    a * 2 + b
}

/// Calls back into Rattle for each value.
#[no_mangle]
pub unsafe extern "C" fn rust_sum(values: *const u32, count: usize) -> u64 {
    let mut total = 0;
    for i in 0..count {
        total += rattle_square(*values.add(i));
    }
    total
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}
