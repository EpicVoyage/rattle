// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! The operating system's layer, which std's platform code calls. The target picks it: this file is
//! a `.rs` file only so that it can say `cfg(target_os)`, which a `.rt` file can't.
//!
//! - `x86_64-linux`: `linux`, the very system calls that std has always made. Each name there is a
//!   `use` of the same item in `intrinsics` or `os::linux`, so the code and the proofs are as before.
//! - `aarch64-macos`: `macos`, the same names and signatures, made with C calls into libSystem
//!   (`darwin` declares them, with Darwin's own constants, errno values and layouts). On macOS raw
//!   system calls are no stable ABI; Apple supports only libSystem. A call that isn't here yet still
//!   goes through `os::linux`'s `#[system_call]` and the runtime's Linux-over-libSystem shim.
//!
//! Each answer is Linux's: the result, or minus a Linux errno, which `io::decode` reads.

#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "linux")]
pub(crate) use linux::*;

#[cfg(target_os = "macos")]
pub(crate) mod darwin;
#[cfg(target_os = "macos")]
mod macos;
#[cfg(target_os = "macos")]
pub(crate) use macos::*;
