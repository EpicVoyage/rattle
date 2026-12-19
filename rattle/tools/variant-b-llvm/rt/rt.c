// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
//
// Variant B's runtime for programs that mir2ll.py lowers through LLVM: the start, the aborts, pages,
// threads and futex-like waits, and the static that holds the program's arguments. System calls are
// in sys_*.c. Nothing here is proved; it plays the part of compiler/backend/runtime.

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#include <windows.h>
#else
#include <pthread.h>
#include <signal.h>
#include <sys/mman.h>
#include <unistd.h>
#endif

extern uint8_t rattle_main(void);
int64_t rattle_os_syscall(int64_t number, int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5);

// ItemId::input_bounds (2001): the first argument, the first variable, the end of the strings, and the
// same three for the list of their addresses (compiler/backend/runtime/src/inputs.rt).
uint64_t rattle_input_bounds[6];

// A panic dies by SIGILL and the other aborts by SIGTRAP, as with Rattle's own backends.
__attribute__((noreturn)) void rattle_rt_panic(void) {
#if defined(__aarch64__) || defined(_M_ARM64)
    __asm__ volatile("udf #0");
#else
    __asm__ volatile("ud2");
#endif
    __builtin_unreachable();
}

__attribute__((noreturn)) void rattle_rt_overflow(void) {
#if defined(__aarch64__) || defined(_M_ARM64)
    __asm__ volatile("brk #1");
#else
    __asm__ volatile("int3");
#endif
    __builtin_unreachable();
}

void *rattle_rt_mappages1(uint64_t size) {
#if defined(_WIN32)
    return VirtualAlloc(NULL, size, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
#else
    void *p = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    return p == MAP_FAILED ? NULL : p;
#endif
}

void rattle_rt_unmappages2(void *p, uint64_t size) {
#if defined(_WIN32)
    (void)size;
    VirtualFree(p, 0, MEM_RELEASE);
#else
    munmap(p, size);
#endif
}

// MIR allows a remap to be refused for no reason.
void *rattle_rt_remappages3(void *p, uint64_t old_size, uint64_t new_size) {
    (void)p, (void)old_size, (void)new_size;
    return NULL;
}

// Waits while *p holds `expected` (a u32), as Linux's futex does; spurious wakes are allowed.
#if defined(__APPLE__)
extern int __ulock_wait(uint32_t operation, void *address, uint64_t value, uint32_t timeout_us);
extern int __ulock_wake(uint32_t operation, void *address, uint64_t wake_value);
#define UL_COMPARE_AND_WAIT 1
#define ULF_WAKE_ALL 0x100
#elif defined(__linux__)
#include <linux/futex.h>
#include <sys/syscall.h>
#endif

static void wait_on(uint32_t *p, uint32_t expected, uint64_t ns, int has_timeout) {
#if defined(__APPLE__)
    __ulock_wait(UL_COMPARE_AND_WAIT, p, expected, has_timeout ? (uint32_t)(ns / 1000 + 1) : 0);
#elif defined(__linux__)
    struct timespec t = {(time_t)(ns / 1000000000), (long)(ns % 1000000000)};
    syscall(SYS_futex, p, FUTEX_WAIT_PRIVATE, expected, has_timeout ? &t : NULL, NULL, 0);
#elif defined(_WIN32)
    WaitOnAddress(p, &expected, 4, has_timeout ? (DWORD)(ns / 1000000) : INFINITE);
#endif
}

void rattle_rt_wait2(uint32_t *p, uint32_t expected) { wait_on(p, expected, 0, 0); }
void rattle_rt_wait3(uint32_t *p, uint32_t expected, uint64_t ns) { wait_on(p, expected, ns, 1); }

static void wake_on(uint32_t *p, uint32_t count) {
#if defined(__APPLE__)
    __ulock_wake(UL_COMPARE_AND_WAIT | (count > 1 ? ULF_WAKE_ALL : 0), p, 0);
#elif defined(__linux__)
    syscall(SYS_futex, p, FUTEX_WAKE_PRIVATE, count > 0x7fffffff ? 0x7fffffff : count, NULL, NULL, 0);
#elif defined(_WIN32)
    if (count > 1) WakeByAddressAll(p); else WakeByAddressSingle(p);
#endif
}

void rattle_rt_wake1(uint32_t *p) { wake_on(p, 0xffffffffu); }
void rattle_rt_wake2(uint32_t *p, uint32_t count) { wake_on(p, count); }

struct start { void (*entry)(void *); void *argument; };

#if defined(_WIN32)
static DWORD WINAPI thread_main(void *s0) {
#else
static void *thread_main(void *s0) {
#endif
    struct start s = *(struct start *)s0;
    free(s0);
    s.entry(s.argument);
    return 0;
}

// Rattle's functions take one pointer and return (); the stack size 0 means the default.
_Bool rattle_rt_spawn3(void (*entry)(void *), void *argument, uint64_t stack) {
    struct start *s = malloc(sizeof *s);
    if (!s) return 0;
    s->entry = entry, s->argument = argument;
#if defined(_WIN32)
    HANDLE h = CreateThread(NULL, (SIZE_T)stack, thread_main, s, 0, NULL);
    if (!h) { free(s); return 0; }
    CloseHandle(h);
    return 1;
#else
    pthread_attr_t a;
    pthread_attr_init(&a);
    if (stack) pthread_attr_setstacksize(&a, stack < 65536 ? 65536 : stack);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    pthread_t t;
    int r = pthread_create(&t, &a, thread_main, s);
    pthread_attr_destroy(&a);
    if (r) free(s);
    return r == 0;
#endif
}

// The arguments and the environment, copied into one block as Linux lays them out: the strings, then
// the list of their addresses with a null after each half.
static void record_inputs(int argc, char **argv, char **envp) {
    int envc = 0;
    while (envp && envp[envc]) envc++;
    size_t bytes = 0;
    for (int i = 0; i < argc; i++) bytes += strlen(argv[i]) + 1;
    for (int i = 0; i < envc; i++) bytes += strlen(envp[i]) + 1;
    char *strings = malloc(bytes + 1);
    char **list = malloc(sizeof(char *) * (argc + envc + 2));
    char *at = strings;
    for (int i = 0; i < argc; i++) { size_t n = strlen(argv[i]) + 1; memcpy(at, argv[i], n); list[i] = at; at += n; }
    char *vars = at;
    for (int i = 0; i < envc; i++) { size_t n = strlen(envp[i]) + 1; memcpy(at, envp[i], n); list[argc + 1 + i] = at; at += n; }
    list[argc] = NULL;
    list[argc + envc + 1] = NULL;
    rattle_input_bounds[0] = (uint64_t)(uintptr_t)strings;
    rattle_input_bounds[1] = (uint64_t)(uintptr_t)vars;
    rattle_input_bounds[2] = (uint64_t)(uintptr_t)at;
    rattle_input_bounds[3] = (uint64_t)(uintptr_t)list;
    rattle_input_bounds[4] = (uint64_t)(uintptr_t)(list + argc + 1);
    rattle_input_bounds[5] = (uint64_t)(uintptr_t)(list + argc + envc + 2);
}

#if !defined(_WIN32)
// A stack overflow hits the guard page: report it as Rattle's backends do, by SIGTRAP. The handler
// runs on its own stack, and any other fault keeps its own signal.
static char alt_stack[65536];
static void on_fault(int sig, siginfo_t *info, void *context) {
    (void)info, (void)context;
    signal(sig, SIG_DFL);
    signal(SIGTRAP, SIG_DFL);
    raise(SIGTRAP);
}
#endif

#if defined(_WIN32)
extern char **_environ;
#endif

// With RATTLE_NO_MAIN another language's main owns the process (tools/variant-b-llvm/rust/rmain): it
// calls Rattle's exported functions, and inputs stay empty.
#if !defined(RATTLE_NO_MAIN)
int main(int argc, char **argv
#if !defined(_WIN32)
         , char **envp
#endif
) {
#if defined(_WIN32)
    char **envp = _environ;
#else
    stack_t ss = {.ss_sp = alt_stack, .ss_size = sizeof alt_stack, .ss_flags = 0};
    sigaltstack(&ss, NULL);
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_sigaction = on_fault;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);
#endif
    record_inputs(argc, argv, envp);
    return rattle_main();
}
#endif
