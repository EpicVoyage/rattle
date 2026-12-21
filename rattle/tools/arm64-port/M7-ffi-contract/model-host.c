// SPDX-License-Identifier: Apache-2.0
// A controllable substitute for the renamed Rattle entry point.
#include "rattle.h"
#include <assert.h>
#include <errno.h>
#include <stdatomic.h>
#include <stdlib.h>

extern void rattle_build_park(void);

static atomic_int attempts;
static int mode;

int rattle_build_start(int argc, char **argv, char **envp) {
    atomic_fetch_add(&attempts, 1);
    if (mode == 0) rattle_build_park();
    return mode == 1 ? 0 : 17;
}

int main(int argc, char **argv) {
    assert(argc == 2);
    mode = atoi(argv[1]);
    for (int i = 0; i < 8; ++i) {
        assert(rattle_library_init() == (mode == 0 ? 0 : EIO));
        assert(atomic_load(&attempts) == 1);
    }
}
