// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! How expected.txt was made, with no Rattle in it: the same cases, compressed and inflated by
//! miniz_oxide 0.8.9 alone. rustc --edition 2021 -O reference.rs --extern miniz_oxide=LIB.rlib -L dependency=DEPS

fn text(copies: usize) -> Vec<u8> {
    let line = b"Rattle proves the decoder; Rust's crate does the compressing. ";
    let mut out = Vec::new();
    for i in 0..copies { out.extend_from_slice(line); out.push(b'0' + (i % 10) as u8); }
    out
}
fn main() {
    for (n, (copies, level)) in [(0usize, 6u8), (1, 0), (100, 6), (5000, 9)].into_iter().enumerate() {
        let data = text(copies);
        let z = miniz_oxide::deflate::compress_to_vec_zlib(&data, level);
        let back = miniz_oxide::inflate::decompress_to_vec_zlib(&z).unwrap();
        println!("case {}: {} bytes, level {}, zlib {} bytes, decoded {} bytes, same: {}", n + 1, data.len(), level, z.len(), back.len(), back == data);
    }
}
