// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! Gathers what the compiler calls. Stage 1 writes the two files that this names.
//!
//! On macOS the program isn't joined to the image afterwards. Stage 1 writes it as a Mach-O object that
//! has `_main` and names the shims, and the image is linked around it, with the shim of Linux's system
//! calls, by `-Clink-arg`s: rustc would look for a `-l` of a verbatim name as a library.

#![no_main]

mod allocator;
// libSystem's memcpy, memset and memcmp are about twice as fast as memory.rs's from 1 KB on an M3, so
// macOS keeps them. musl's are the slow ones.
#[cfg(not(target_os = "macos"))]
mod memory;

#[path = "antt.shims"]
mod shims;

// This object has `main`, and a table of the shims.
#[cfg(not(target_os = "macos"))]
#[link(name = "rattle.imports", kind = "static", modifiers = "+verbatim")]
unsafe extern "C" {}

#[global_allocator]
static ALLOCATOR: allocator::Allocator = allocator::Allocator;
