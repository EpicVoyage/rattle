// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// P5.2's micro benchmark of the shim alone, in C: a clock read and a 1-byte write to /dev/null, each
// N times through rattle_linux_call (Linux's numbers and layouts, as a Rattle routine makes the call)
// and N times directly with libSystem. Prints ns per call, the best of ROUNDS rounds.
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

long rattle_linux_call(long a0, long a1, long a2, long a3, long a4, long a5, long number);

static double now(void) {
  struct timespec t;
  clock_gettime(CLOCK_UPTIME_RAW, &t);
  return t.tv_sec * 1e9 + t.tv_nsec;
}

int main(int argc, char **argv) {
  long n = argc > 1 ? atol(argv[1]) : 1000000, rounds = 5;
  int fd = open("/dev/null", O_WRONLY);
  unsigned char buffer[16];
  double best[4] = {1e30, 1e30, 1e30, 1e30};
  for (long r = 0; r < rounds; r++) {
    double t0 = now();
    for (long i = 0; i < n; i++) rattle_linux_call(1, (long)buffer, 0, 0, 0, 0, 228);  // MONOTONIC
    double t1 = now();
    for (long i = 0; i < n; i++) {
      struct timespec t;
      clock_gettime(CLOCK_UPTIME_RAW, &t);
      __asm__ volatile("" : : "r"(&t) : "memory");
    }
    double t2 = now();
    for (long i = 0; i < n; i++) rattle_linux_call(fd, (long)"x", 1, 0, 0, 0, 1);
    double t3 = now();
    for (long i = 0; i < n; i++) (void)write(fd, "x", 1);
    double t4 = now();
    double d[4] = {t1 - t0, t2 - t1, t3 - t2, t4 - t3};
    for (int k = 0; k < 4; k++) if (d[k] < best[k]) best[k] = d[k];
  }
  printf("clock_gettime: shim %.1f ns, direct %.1f ns\n", best[0] / n, best[1] / n);
  printf("write 1 byte to /dev/null: shim %.1f ns, direct %.1f ns\n", best[2] / n, best[3] / n);
  return 0;
}
