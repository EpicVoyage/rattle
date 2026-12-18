// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// Stand-ins for compiled programs, one per -DMODE, for run.sh's self-test: selftest.sh builds them with cc.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
#if defined(HELLO)
    // tests/programs/hello's output.
    fputs("hello\n", stdout);
    return 0;
#elif defined(EXIT42)
    return 42;
#elif defined(SPIN)
    for (;;) {
    }
#elif defined(TRAP)
    // A brk, as the arm64 port's overflow check: SIGTRAP, which a shell reports as 133.
    __builtin_trap();
#elif defined(ECHO)
    // Prints its arguments after the first (the scratch folder), one per line, then its stdin.
    for (int i = 1; i < argc; i++) printf("%s\n", argv[i]);
    char buffer[4096];
    size_t got;
    while ((got = fread(buffer, 1, sizeof buffer, stdin)) > 0) fwrite(buffer, 1, got, stdout);
    const char *variable = getenv("LADDER_SELFTEST");
    if (variable) printf("LADDER_SELFTEST=%s\n", variable);
    return 0;
#elif defined(WAITER)
    // Prints, then waits for the signal that the catalog names.
    fputs("ready\n", stdout);
    fflush(stdout);
    for (;;) pause();
#elif defined(REFERENCE)
    // A reference case: prints "9 1" and returns 0, so "9 1 returns 0" matches without spaces.
    fputs("9\n1\n", stdout);
    return 0;
#else
#error "give -DHELLO, -DEXIT42, -DSPIN, -DTRAP, -DECHO, -DWAITER or -DREFERENCE"
#endif
}
