// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
// Windows: no Linux personality exists yet. This answers the few calls that the study's programs make
// (write to standard output or error, exit) over Win32, and ENOSYS (-38) for every other.
#include <stdint.h>
#include <windows.h>
int64_t rattle_os_syscall(int64_t n, int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5) {
    (void)a3, (void)a4, (void)a5;
    switch (n) {
    case 1: { // write(fd, buffer, size)
        HANDLE h = GetStdHandle(a0 == 2 ? STD_ERROR_HANDLE : STD_OUTPUT_HANDLE);
        DWORD done = 0;
        if (a0 < 1 || a0 > 2 || !WriteFile(h, (const void *)a1, (DWORD)a2, &done, NULL)) return -9;
        return (int64_t)done;
    }
    case 20: { // writev(fd, iov, count)
        int64_t total = 0;
        const int64_t *iov = (const int64_t *)a1;
        for (int64_t i = 0; i < a2; i++) {
            int64_t r = rattle_os_syscall(1, a0, iov[2 * i], iov[2 * i + 1], 0, 0, 0);
            if (r < 0) return total ? total : r;
            total += r;
        }
        return total;
    }
    case 60: case 231: ExitProcess((UINT)a0);
    }
    return -38;
}
