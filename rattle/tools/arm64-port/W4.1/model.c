// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// W4.1: does the interpreter's simulated platform (compiler/interpreter/src/machine/{platform,
// clock,memory,world,atomics}.rt) still describe what a Rattle program sees on aarch64-macos?
//
// There, std is unchanged and makes Linux calls that compiler/backend/runtime/darwin/shim.c
// answers. So the oracle is the shim: for each rule of the interpreter (transcribed below as
// `interp_*`, with the file and line it comes from), the same inputs go through
// rattle_linux_call, and the check is that every answer the interpreter can give for a run that
// it accepts is the shim's answer too. Where the interpreter is stricter (it faults and the shim
// doesn't), that is fine for a reference: a run it accepts is still a run of the target.
//
// Build and run: tools/arm64-port/W4.1/run.sh [SCRATCH]. Exits 0 if every check passed.

#define _DARWIN_C_SOURCE 1

#include "../../../compiler/backend/runtime/darwin/shim.h"

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static int checks, failures;

#define CHECK(condition, ...)                                              \
    do {                                                                   \
        checks++;                                                          \
        if (!(condition)) {                                                \
            failures++;                                                    \
            printf("FAIL %s:%d: %s: ", __FILE__, __LINE__, #condition);    \
            printf(__VA_ARGS__);                                           \
            printf("\n");                                                  \
        }                                                                  \
    } while (0)

#define EQ(actual, expected)                                                    \
    do {                                                                        \
        long actual_ = (long)(actual), expected_ = (long)(expected);            \
        CHECK(actual_ == expected_, "got %ld, wanted %ld", actual_, expected_); \
    } while (0)

#define L(name, ...) call(RATTLE_LINUX_SYS_##name, (long[6]){__VA_ARGS__})
#define A(x) ((long)(uintptr_t)(x))

static long call(long number, const long *a) {
    return rattle_linux_call(a[0], a[1], a[2], a[3], a[4], a[5], number);
}

// ---- The interpreter's rules, transcribed. ------------------------------------------------

// platform.rt:23-29.
// With -DNEGATIVE, two rules are deliberately wrong, so the run has to fail (a negative control).
#ifdef NEGATIVE
enum { I_EINTR = 4, I_EBADF = 8, I_EFAULT = 14, I_EINVAL = 22 };
#else
enum { I_EINTR = 4, I_EBADF = 9, I_EFAULT = 14, I_EINVAL = 22 };
#endif

// memory.rt:18.
static const uint64_t I_PAGE_SIZE = 4096;

// memory.rt:135-144, Block::unmap, with the page size as a parameter. Whether unmapping `hole`
// of the mapping [start, start + size) is allowed; otherwise the run faults (InvalidFree).
static int interp_may_unmap(uint64_t page, uint64_t start, uint64_t size, uint64_t hole_start,
                            uint64_t hole_size) {
    if (hole_start < start || hole_start + hole_size > start + size) return 0;
    int ends_a_page = hole_size % page == 0 || hole_start + hole_size == start + size;
    return hole_start % page == 0 && ends_a_page;
}

// clock.rt:26 and :47-51: clocks 0..=7 are read, a later one faults (InvalidSystemCall).
static int interp_reads_clock(long id) { return id >= 0 && id <= 7; }

// clock.rt:66-80 (sleep), with the run reliable: 0, or -EINVAL for a bad time, or -EFAULT for no
// time at all.
static long interp_sleep(const long *time) {
    if (!time) return -I_EFAULT;
    uint64_t seconds = (uint64_t)time[0], rest = (uint64_t)time[1];
    if (seconds > (uint64_t)INT64_MAX || rest >= 1000000000u) return -I_EINVAL;
    return 0;
}

// platform.rt:145: exit_group ends the run with its status modulo 256.
#ifdef NEGATIVE
static int interp_exit_status(long status) { return (int)((uint64_t)status % 128); }
#else
static int interp_exit_status(long status) { return (int)((uint64_t)status % 256); }
#endif

// ---- Checks. ---------------------------------------------------------------------------------

static void errnos(void) {
    // The interpreter's answers are Linux errnos; the shim gives Linux errnos for Darwin's.
    EQ(rattle_linux_errno(EINTR), I_EINTR);
    EQ(rattle_linux_errno(EBADF), I_EBADF);
    EQ(rattle_linux_errno(EFAULT), I_EFAULT);
    EQ(rattle_linux_errno(EINVAL), I_EINVAL);
}

// platform.rt:90-121: a read from anything but stdin, or a write to anything but stdout and
// stderr, is EBADF. On the target, a read of a write-only stream and a write to a closed one are
// EBADF too; fds the interpreter has no streams for don't exist in its runs.
static void streams(const char *dir) {
    char path[1024];
    snprintf(path, sizeof path, "%s/w4.1-out", dir);
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    CHECK(fd >= 0, "open %s", path);
    char buffer[8] = "abcdefg";
    EQ(L(read, fd, A(buffer), 1), -I_EBADF);
    EQ(L(write, 9999, A(buffer), 1), -I_EBADF);
    EQ(L(read, 9999, A(buffer), 1), -I_EBADF);
    // A whole write, as the reliable interpreter gives (choose_count).
    EQ(L(write, fd, A(buffer), 7), 7);
    close(fd);
}

static void clocks(void) {
    for (long id = -1; id <= 12; id++) {
        unsigned char t[16];
        memset(t, 0xee, sizeof t);
        long got = L(clock_gettime, id, A(t));
        if (interp_reads_clock(id)) {
            // The interpreter gives 0 and a 16-byte timespec, seconds then nanoseconds.
            EQ(got, 0);
            uint64_t ns;
            memcpy(&ns, t + 8, 8);
            CHECK(ns < 1000000000u, "clock %ld: nanoseconds %llu", id, (unsigned long long)ns);
        } else {
            // The interpreter faults: stricter than any answer the shim gives, so nothing to match.
            CHECK(got == 0 || got == -I_EINVAL, "clock %ld: %ld", id, got);
        }
    }
}

static void sleeps(void) {
    long cases[][2] = {
        {0, 0}, {0, 1000}, {0, 999999999}, {0, 1000000000}, {-1, 0}, {0, -1},
        {INT64_MAX, 1000000000}, {(long)0x8000000000000000ull, 0},
    };
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        long wanted = interp_sleep(cases[i]);
        long left[2] = {0, 0};
        if (wanted == 0 && (cases[i][0] != 0 || cases[i][1] > 1000000)) continue;  // no long sleeps
        EQ(L(nanosleep, A(cases[i]), A(left)), wanted);
    }
    // No time at all: the interpreter (and Linux) answer EFAULT. The shim reads the pointer and
    // faults instead (shim.c's CONVENTIONS: "a bad one faults instead of giving EFAULT"). std
    // always passes a timespec, so this is recorded, not required.
    pid_t child = fork();
    if (child == 0) {
        long got = L(nanosleep, 0, 0);
        _exit(got == -I_EFAULT ? 0 : 1);
    }
    int status = 0;
    waitpid(child, &status, 0);
    printf("note: nanosleep(NULL): interpreter %d, shim %s\n", -I_EFAULT,
           WIFSIGNALED(status) ? "faults (signal)" : WEXITSTATUS(status) == 0 ? "EFAULT" : "other");
}

static void exits(void) {
    long statuses[] = {0, 1, 42, 255, 256, 300, -1};
    for (size_t i = 0; i < sizeof statuses / sizeof statuses[0]; i++) {
        pid_t child = fork();
        if (child == 0) {
            L(exit_group, statuses[i]);
            _exit(200);
        }
        int status = 0;
        waitpid(child, &status, 0);
        CHECK(WIFEXITED(status), "exit_group %ld", statuses[i]);
        EQ(WEXITSTATUS(status), interp_exit_status(statuses[i]));
    }
}

// world.rt:215-220 maps pages aligned to PAGE_SIZE; memory.rt:135-144 allows unmapping a run of
// pages. On the target, pages are 16 KiB.
static void pages(void) {
    const long PROT_RW = 3, MAP_PRIVATE_ANONYMOUS = 0x22;
    long page = getpagesize();
    printf("note: host page size %ld, interpreter PAGE_SIZE %llu\n", page,
           (unsigned long long)I_PAGE_SIZE);
    CHECK(page % (long)I_PAGE_SIZE == 0, "page %ld", page);

    // Every mapping the target gives meets the interpreter's alignment, for any size.
    long sizes[] = {1, 4096, 4097, 16384, 65536, 1 << 20};
    for (size_t i = 0; i < sizeof sizes / sizeof sizes[0]; i++) {
        long got = L(mmap, 0, sizes[i], PROT_RW, MAP_PRIVATE_ANONYMOUS, -1, 0);
        CHECK(got > 0, "mmap %ld: %ld", sizes[i], got);
        CHECK(got % (long)I_PAGE_SIZE == 0, "mmap %ld at %lx", sizes[i], got);
        // Fresh pages are zeros, as BlockKind::Pages' initial byte (memory.rt:68-72).
        CHECK(((unsigned char *)got)[sizes[i] - 1] == 0, "zeros");
        EQ(L(munmap, got, sizes[i]), 0);
    }

    // Partial unmaps of a 64 KiB mapping, at each 4 KiB offset and size. The interpreter allows
    // every one. The shim does one of three things with each:
    //   same:    unmaps just the hole (16 KiB-aligned start; a 16 KiB multiple or to the end);
    //   refused: EINVAL, as the start isn't 16 KiB-aligned. The runtime then leaks the pages
    //            (pages.rt:98-99), every byte stays, so a run the interpreter accepts (which
    //            never touches the hole again) behaves the same;
    //   wider:   unmaps the hole rounded up to 16 KiB (shim.c HANDLER(munmap), round_to_pages),
    //            so bytes after the hole that the run may still use are gone: it crashes where
    //            the interpreter's run goes on. A divergence.
    // With a page size of 16384 the interpreter's own rule would fault (InvalidFree) on exactly
    // the refused and the wider ones, so that is the rule that matches the target.
    const uint64_t size = 65536;
    int same = 0, refused = 0, wider = 0, wider_lost = 0, refused_intact = 0, rule16_matches = 0;
    for (uint64_t at = 0; at < size; at += 4096) {
        for (uint64_t length = 4096; at + length <= size; length += 4096) {
            long got = L(mmap, 0, size, PROT_RW, MAP_PRIVATE_ANONYMOUS, -1, 0);
            unsigned char *base = (unsigned char *)got;
            memset(base, 0x5a, size);
            uint64_t start = (uint64_t)got;
            int interp = interp_may_unmap(I_PAGE_SIZE, start, size, start + at, length);
            int interp16 = interp_may_unmap((uint64_t)page, start, size, start + at, length);
            CHECK(interp, "interpreter refuses a 4 KiB-aligned hole");
            long answer = L(munmap, got + at, length);
            int kind;  // 0 same, 1 refused, 2 wider
            if (answer != 0) {
                EQ(answer, -I_EINVAL);
                kind = 1;
                refused++;
                int intact = 1;
                for (uint64_t k = 0; k < size; k++) intact &= base[k] == 0x5a;
                refused_intact += intact;
            } else if ((at + length) % (uint64_t)page == 0 || at + length == size) {
                kind = 0;
                same++;
            } else {
                kind = 2;
                wider++;
                // The byte just after the hole: the interpreter's run may still read it.
                pid_t child = fork();
                if (child == 0) _exit(base[at + length] == 0x5a ? 0 : 1);
                int status = 0;
                waitpid(child, &status, 0);
                wider_lost += WIFSIGNALED(status);
            }
            rule16_matches += interp16 == (kind == 0);
            for (uint64_t off = 0; off < size; off += (uint64_t)page) L(munmap, got + off, page);
        }
    }
    int holes = same + refused + wider;
    EQ(refused_intact, refused);
    EQ(wider_lost, wider);
    EQ(rule16_matches, holes);
    printf("note: %d holes of 4 KiB multiples in 64 KiB: shim unmaps %d as asked, refuses %d "
           "(bytes kept), unmaps %d wider (bytes after the hole lost). PAGE_SIZE 4096 accepts "
           "all %d; PAGE_SIZE %ld would accept exactly the %d.\n",
           holes, same, refused, wider, holes, page, same);
}

int main(int argc, char **argv) {
    const char *dir = argc > 1 ? argv[1] : "/tmp";
    errnos();
    streams(dir);
    clocks();
    sleeps();
    exits();
    pages();
    printf("%d checks, %d failures\n", checks, failures);
    return failures != 0;
}
