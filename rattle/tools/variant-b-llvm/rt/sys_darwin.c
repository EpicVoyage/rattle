// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
// macOS: std's Linux x86-64 system calls go to the port's shim (compiler/backend/runtime/darwin/shim.c),
// which answers them over libSystem as Linux would.
#include "../../../compiler/backend/runtime/darwin/shim.h"
#include <stdint.h>
int64_t rattle_os_syscall(int64_t n, int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5) {
    return rattle_linux_call(a0, a1, a2, a3, a4, a5, n);
}
