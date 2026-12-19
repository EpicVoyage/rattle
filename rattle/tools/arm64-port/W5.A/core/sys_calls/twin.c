// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// The C twin of main.rt: the same calls through libSystem, each answer as Linux gives it (the value, or minus
// the error's number, which is the same on Linux and macOS for every error here). Darwin has no
// clock_nanosleep, so a relative one is nanosleep, as in the shim. It exits 42.
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static long answer(int status) { return status < 0 ? -errno : status; }
static void line(const char *what, long n) { printf("%s: %ld\n", what, n); }
static void fact(const char *what, int holds) { printf("%s: %s\n", what, holds ? "true" : "false"); }
static uint64_t ns(struct timespec t) { return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec; }

int main(void) {
    struct timespec t, left;
    line("clock_gettime monotonic", answer(clock_gettime(CLOCK_MONOTONIC, &t)));
    uint64_t start = ns(t);
    line("clock_gettime realtime", answer(clock_gettime(CLOCK_REALTIME, &t)));
    fact("realtime after 2024", ns(t) / 1000000000u > 1704067200u);

    struct timespec asked = {0, 20000000};
    line("nanosleep 20 ms", answer(nanosleep(&asked, &left)));
    clock_gettime(CLOCK_MONOTONIC, &t);
    fact("slept at least 20 ms", ns(t) >= start + 20000000u);
    struct timespec five = {0, 5000000};
    line("clock_nanosleep 5 ms", answer(nanosleep(&five, &left)));
    struct timespec wrong = {0, 1000000000};
    line("nanosleep of 10^9 ns", answer(nanosleep(&wrong, &left)));

    unsigned char bytes[32] = {0};
    line("getrandom 32", getentropy(bytes, 32) == 0 ? 32 : -errno);
    int nonzero = 0;
    for (int i = 0; i < 32; i++) nonzero += bytes[i] != 0;
    fact("random bytes not all zero", nonzero > 0);

    const char *folder = "w5a-sys-dir";
    unlinkat(AT_FDCWD, folder, AT_REMOVEDIR);
    line("mkdirat", answer(mkdirat(AT_FDCWD, folder, 0755)));
    line("mkdirat again", answer(mkdirat(AT_FDCWD, folder, 0755)));
    line("unlinkat AT_REMOVEDIR", answer(unlinkat(AT_FDCWD, folder, AT_REMOVEDIR)));
    line("unlinkat AT_REMOVEDIR again", answer(unlinkat(AT_FDCWD, folder, AT_REMOVEDIR)));
    line("mkdir", answer(mkdir(folder, 0755)));
    line("rmdir", answer(rmdir(folder)));
    line("rmdir again", answer(rmdir(folder)));
    fflush(stdout);
    return 42;
}
