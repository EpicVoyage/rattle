// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// For prove.sh's case c: a C object that the Rattle crates don't call, so the program can still be proved, but
// build.sh must link the driver's objects with it. Its constructor says that it is linked.
#include <unistd.h>

__attribute__((constructor)) static void announce(void) {
    static const char text[] = "prove-c: the C object is linked\n";
    (void)write(2, text, sizeof text - 1);
}
