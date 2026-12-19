// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! The Rust side of zlib/main.rt: the zlib compressor of miniz_oxide (crates.io, built offline), behind an
//! opaque type, since `extern "Rust"` passes scalars, slices, `&str` and opaque types.

pub struct Packed(Vec<u8>);

impl Packed {
    /// The zlib stream (RFC 1950) of `data` at `level` (0 to 10).
    pub fn compress(data: &[u8], level: u8) -> Packed {
        Packed(miniz_oxide::deflate::compress_to_vec_zlib(data, level))
    }

    pub fn bytes(&self) -> &[u8] {
        &self.0
    }
}
