// SPDX-License-Identifier: Apache-2.0
#include "rattle.h"
#include <assert.h>
#include <errno.h>
#include <pthread.h>

static int starts;

#ifdef NO_THREAD
// Compiled with -Dpthread_create=fail_create, including the runtime adapter.
int fail_create(pthread_t *thread, const pthread_attr_t *attr,
                void *(*entry)(void *), void *arg) {
    ++starts;
    return EAGAIN;
}
#endif

int rattle_build_start(int argc, char **argv, char **envp) {
    ++starts;
    return 0; // Even zero means failure if control returned before parking.
}

int main(void) {
#ifdef NO_THREAD
    const int expected = EAGAIN;
#else
    const int expected = EIO;
#endif
    for (int i = 0; i < 3; ++i) assert(rattle_library_init() == expected);
    assert(starts == 1);
}
