// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
// Linux x86-64: std's numbers are the kernel's, so a call is the instruction itself. The answer is
// -errno on failure, which is what std expects (libc's syscall() would set errno instead).
#include <stdint.h>
int64_t rattle_os_syscall(int64_t n, int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5) {
    int64_t r;
    register int64_t r10 __asm__("r10") = a3;
    register int64_t r8 __asm__("r8") = a4;
    register int64_t r9 __asm__("r9") = a5;
    __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a0), "S"(a1), "d"(a2), "r"(r10), "r"(r8), "r"(r9)
                     : "rcx", "r11", "memory");
    return r;
}
