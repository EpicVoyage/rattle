//! Types both ways, handles, owned buffers, the runtime with Rust as main, (c) a Rattle panic that
//! aborts visibly, stacks, and (d) 8 Rust threads calling Rattle at once.

use boundary::{Counter, kit, rattle_bytes};
use std::os::unix::process::ExitStatusExt;
use std::process::Command;

#[test]
fn scalars_and_structs() {
    unsafe {
        assert_eq!(kit::kit_scalars(1, -2, true, 0.5, 10), 9.5);
        assert_eq!(kit::kit_scalars(1, -2, false, 0.5, 10), 0.5);
        assert!(kit::kit_not(false) && !kit::kit_not(true));
        assert_eq!(kit::kit_char_code('ø'), 0xF8);
        assert_eq!(kit::kit_pair(5), kit::Pair { a: 5, b: 5000 });
        assert_eq!(kit::kit_swap(kit::Pair { a: 1, b: 2 }), kit::Pair { a: 2, b: 1 });
        let mut out = kit::Pair::default();
        assert!(kit::kit_out(5, &mut out));
        assert_eq!(out, kit::Pair { a: 6, b: 7 });
        assert_eq!(kit::kit_maybe(Some(&41)), 42);
        assert_eq!(kit::kit_maybe(None), 0);
    }
}

#[test]
fn slices_and_text() {
    unsafe {
        assert_eq!(kit::kit_count("a,b,,c".as_bytes(), b','), 3);
        assert_eq!(kit::kit_count(&[], b','), 0);
        let mut buffer = [0u8; 5];
        assert_eq!(kit::kit_fill(&mut buffer, 9), 5);
        assert_eq!(buffer, [9; 5]);
        assert_eq!(kit::kit_fill(&mut [], 9), 0);
    }
}

#[test]
fn handles_and_owned_buffers() {
    let mut c = Counter::new();
    for v in 1..=10 {
        c.push(v);
    }
    assert_eq!(c.sum(), 55);
    drop(c);
    let bytes = rattle_bytes(1000, 250);
    assert_eq!(bytes.len(), 1000);
    assert_eq!(&bytes[..8], &[250, 251, 252, 253, 254, 255, 0, 1]);
    // 64 MiB on Rattle's heap, freed by Rattle.
    assert_eq!(rattle_bytes(64 << 20, 0).len(), 64 << 20);
}

#[test]
fn rattle_sees_the_process_arguments() {
    let rust = std::env::args().count();
    assert_eq!(unsafe { kit::kit_argument_count() }, rust);
}

#[test]
fn rattle_spawns_threads_under_a_rust_main() {
    assert_eq!(unsafe { kit::kit_spawn_sum(1000) }, 499_500);
}

#[test]
fn rattle_runs_on_its_own_stack() {
    // 5,000 levels need far more than this thread's 64 KiB: the call runs on a stack that Rattle's
    // runtime lends the thread, not on Rust's.
    let t = std::thread::Builder::new().stack_size(64 * 1024).spawn(|| unsafe { kit::kit_depth(5000) }).unwrap();
    assert!(t.join().unwrap() > 0);
}

fn child(what: &str) -> std::process::Output {
    Command::new(env!("CARGO_BIN_EXE_boundary")).arg(what).output().unwrap()
}

#[test]
fn a_rattle_panic_aborts_visibly() {
    let ok = child("ok");
    assert!(ok.status.success());
    assert_eq!(String::from_utf8_lossy(&ok.stdout), "before the call\nkit_checked(2) = 2\nafter the call\n");

    let out = child("panic");
    let stderr = String::from_utf8_lossy(&out.stderr);
    println!("status {:?}, stdout {:?}, stderr {:?}", out.status, String::from_utf8_lossy(&out.stdout), stderr);
    assert_eq!(out.status.signal(), Some(4), "SIGILL");
    assert_eq!(String::from_utf8_lossy(&out.stdout), "before the call\n");
    assert!(stderr.contains("rattle-build: SIGILL: a Rattle function panicked"), "{stderr}");
}

#[test]
fn a_rattle_stack_overflow_aborts_visibly() {
    let out = child("overflow");
    let stderr = String::from_utf8_lossy(&out.stderr);
    println!("status {:?}, stderr {:?}", out.status, stderr);
    assert_eq!(out.status.signal(), Some(5), "SIGTRAP");
    assert!(stderr.contains("rattle-build: SIGTRAP"), "{stderr}");
}

#[test]
fn a_raw_call_before_init_traps() {
    // The ffi declarations skip init(): before the runtime starts, a call ends the process.
    let out = child("raw");
    println!("status {:?}, stderr {:?}", out.status, String::from_utf8_lossy(&out.stderr));
    assert_eq!(out.status.signal(), Some(4), "SIGILL");
}

#[test]
fn eight_threads_at_once() {
    let threads: Vec<_> = (0..8u64)
        .map(|t| {
            std::thread::spawn(move || {
                let mut total = 0u64;
                for round in 0..50u64 {
                    let mut c = Counter::new();
                    for v in 0..2_000u64 {
                        c.push(v + t + round);
                    }
                    total = total.wrapping_add(c.sum());
                    let bytes = rattle_bytes(4096 + round as usize, t as u8);
                    assert_eq!(bytes[0], t as u8);
                }
                total
            })
        })
        .collect();
    for (t, h) in threads.into_iter().enumerate() {
        let t = t as u64;
        let expected: u64 = (0..50u64).map(|r| (0..2_000u64).map(|v| v + t + r).sum::<u64>()).sum();
        assert_eq!(h.join().unwrap(), expected);
    }
}
