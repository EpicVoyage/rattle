// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// The zero-fill of a backend-a64 image: [bss, end) (bss, tables and locals), in __RATTLE_DATA right
// after data.bin. link.sh assembles it with -DZERO_SIZE=end-bss and puts it FIRST on the ld line.
//
// The empty __RATTLE_TEXT section only makes ld meet that segment first: ld orders new segments by
// first appearance, and with __RATTLE_DATA first it fails with "segment __RATTLE_TEXT address is
// out of order". It must not carry code attributes (pure_instructions), or ld's compact-unwind
// writer asserts that a function offset doesn't fit in 24 bits. (P1.1/NOTE.md, gotchas 1 and 2.)
.section __RATTLE_TEXT,__image
.zerofill __RATTLE_DATA,__zero,_rattle_zero,ZERO_SIZE,14
