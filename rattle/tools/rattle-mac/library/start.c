// SPDX-License-Identifier: Apache-2.0
#include "rattle.h"
#include <crt_externs.h>
#include <errno.h>
#include <pthread.h>

extern int rattle_build_start(int, char **, char **);

static pthread_once_t once = PTHREAD_ONCE_INIT;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static int ready;
static int error;

static void finish(int status) {
    pthread_mutex_lock(&lock);
    error = status;
    ready = 1;
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&lock);
}

// Called from Rattle main. Returning would terminate the host process.
void rattle_build_park(void) {
    finish(0);
    pthread_mutex_lock(&lock);
    for (;;) pthread_cond_wait(&changed, &lock);
}

static void *start(void *unused) {
    rattle_build_start(*_NSGetArgc(), *_NSGetArgv(), *_NSGetEnviron());
    finish(EIO);
    return NULL;
}

static void launch(void) {
    pthread_t thread;
    int status = pthread_create(&thread, NULL, start, NULL);
    if (status) finish(status);
    else pthread_detach(thread);
}

int rattle_library_init(void) {
    int status = pthread_once(&once, launch);
    if (status) return status;
    // Cancellation at cond_wait reacquires the mutex before unwinding.
    // Defer it until after unlock so other initializers cannot be stranded.
    int previous;
    status = pthread_setcancelstate(PTHREAD_CANCEL_DISABLE, &previous);
    if (status) return status;
    pthread_mutex_lock(&lock);
    while (!ready) pthread_cond_wait(&changed, &lock);
    status = error;
    pthread_mutex_unlock(&lock);
    pthread_setcancelstate(previous, NULL);
    return status;
}
