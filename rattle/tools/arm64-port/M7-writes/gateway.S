// SPDX-License-Identifier: Apache-2.0
// Original long site. Only its unconditional word is shared.
.text
.p2align 2
.globl _original_site
_original_site:
    cmp w0, #0
    b.ne Loriginal_miss
Lgateway:
    b Ldistant
Loriginal_miss:
    mov w0, #11
    ret

// New site tests the opposite condition to ensure the first test isn't reused.
.globl _compact_site
_compact_site:
    cmp w0, #0
    b.ne Lgateway
    mov w0, #22
    ret

.space 1048576
Ldistant:
    mov w0, #33
    ret
