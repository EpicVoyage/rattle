// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// A stand-in for the Mach-O object that stage 1 writes for the compiler on macOS (P4.2): it has
// `_main`, it calls the Rust shims by their generated names, it makes Linux system calls through the
// shim of compiler/backend/runtime/darwin, and it calls memcpy, memset and memcmp, which on macOS are
// libSystem's (main.rs leaves memory.rs out there). It prints a line per check and exits 0 only if
// each held.

#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

void *rattle_shim_stub_3a_3atext_0000000000000001(const char *, size_t);
void rattle_shim_stub_3a_3apush_0000000000000002(void *, const char *, size_t);
size_t rattle_shim_stub_3a_3alength_0000000000000003(const void *);
void rattle_shim_stub_3a_3afree_0000000000000004(void *);
uint64_t rattle_shim_stub_3a_3achurn_0000000000000005(size_t);
void rattle_shim_stub_3a_3aprint_0000000000000006(const void *);
size_t rattle_shim_stub_3a_3aarguments_0000000000000007(void);
long rattle_linux_call(long, long, long, long, long, long, long);

static int failed;

static void check(int held, const char *what) {
    char line[200];
    int length = snprintf(line, sizeof line, "%s: %s\n", held ? "ok" : "FAILED", what);
    // write(1, line, length), as Linux numbers it.
    long wrote = rattle_linux_call(1, (long)line, length, 0, 0, 0, 1);
    if (wrote != length) {
        failed = 1;
    }
    failed |= !held;
}

// What a call to `memcpy` is bound to, by dladdr.
static const char *home_of(void *function) {
    Dl_info info;
    return dladdr(function, &info) ? info.dli_fname : "?";
}

int main(void) {

    // These are libSystem's, not memory.rs's.
    void *volatile copy = (void *)memcpy, *volatile fill = (void *)memset, *volatile compare = (void *)memcmp;
    check(strcmp(home_of(copy), home_of((void *)main)) != 0 && strstr(home_of(copy), "/usr/lib/") != NULL,
          "memcpy is libSystem's");
    check(strcmp(home_of(fill), home_of(copy)) == 0 && strcmp(home_of(compare), home_of(copy)) == 0,
          "memset and memcmp are libSystem's too");
    static char from[70000], to[70000];
    for (size_t at = 0; at < sizeof from; at++) {
        from[at] = (char)(at * 31 + at / 251);
    }
    memcpy(to + 3, from + 1, 65000);
    check(memcmp(to + 3, from + 1, 65000) == 0, "a long memcpy and memcmp");
    memset(to, 0x7e, 3000);
    check(to[0] == 0x7e && to[2999] == 0x7e && memcmp(to + 3000, from + 3000 - 2, 100) == 0, "memset");
    to[50000] ^= 1;
    check(memcmp(to + 3, from + 1, 65000) != 0, "memcmp finds a difference");

    // The shim: Linux's numbers in, Linux's answers out.
    check(rattle_linux_call(0, 0, 0, 0, 0, 0, 39) == getpid(), "getpid through the shim");
    check(rattle_linux_call(-1, 0, 0, 0, 0, 0, 3) == -9, "close(-1) is -EBADF through the shim");
    long mapped = rattle_linux_call(0, 1 << 20, 3, 0x22, -1, 0, 9);
    check(mapped > 0 && (mapped & 16383) == 0, "an anonymous mmap through the shim");
    if (mapped > 0) {
        memset((void *)mapped, 1, 1 << 20);
        check(rattle_linux_call(mapped, 1 << 20, 0, 0, 0, 0, 11) == 0, "munmap through the shim");
    }

    // Rust: boxed values, the allocator from many threads, and Rust's output.
    void *text = rattle_shim_stub_3a_3atext_0000000000000001("hello, ", 7);
    rattle_shim_stub_3a_3apush_0000000000000002(text, "world ", 6);
    check(rattle_shim_stub_3a_3alength_0000000000000003(text) == 7 + 6000, "a Rust String grows");
    rattle_shim_stub_3a_3aprint_0000000000000006(text);
    rattle_shim_stub_3a_3afree_0000000000000004(text);
    uint64_t first = rattle_shim_stub_3a_3achurn_0000000000000005(16);
    uint64_t second = rattle_shim_stub_3a_3achurn_0000000000000005(16);
    check(first != 0 && first == second, "16 Rust threads hand blocks to each other");
    check(rattle_shim_stub_3a_3aarguments_0000000000000007() == 3, "std::env::args sees `first second`");

#ifdef RATTLE_STUB_CHANGED
    check(1, "this is the changed object");
#endif
    check(!failed, "all");
    return failed;
}
