// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// W5.B's C side of the end-to-end test: what the Rattle program (e2e/app/main.rt) imports, and the calls
// into its exports. The same file is linked with the C twin (twin.c), which is the program in C.

#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct SDL { double d; long l; };
struct H3 { double a, b, c; };
struct S24 { long a, b, c; };

// Rattle's exports (or twin.c's).
int rattle_twice(int x);
long rattle_sum10(long, long, long, long, long, long, long, long, long, long);
struct S24 rattle_mk24(long x);
long rattle_hfa_bits(struct H3 h);
long rattle_sdl(struct SDL s);
double rattle_fmix(double a, float b, double c);

void report(int id, long value) { printf("r%d %ld\n", id, value); }

void report_f(int id, double value) { printf("r%d %.17g\n", id, value); }

double sdl(struct SDL s) { return s.d * (double)s.l + 0.25; }

struct H3 h3(double x) { struct H3 h = {x, 2 * x, -3 * x}; return h; }

static long array[6] = {5, -2, 9, 0, 3, 3};

long *c_array(void) { return array; }

void print_array(const long *items, size_t count) {
  printf("array");
  for (size_t i = 0; i < count; i++) printf(" %ld", items[i]);
  printf("\n");
}

long many(long a1, long a2, long a3, long a4, long a5, long a6, long a7, long a8, long a9, long a10,
          double d1, double d2, double d3, double d4, double d5, double d6, double d7, double d8,
          double d9) {
  long words = a1 + 2 * a2 + 3 * a3 + 4 * a4 + 5 * a5 + 6 * a6 + 7 * a7 + 8 * a8 + 9 * a9 + 10 * a10;
  double floats = d1 + 2 * d2 + 3 * d3 + 4 * d4 + 5 * d5 + 6 * d6 + 7 * d7 + 8 * d8 + 9 * d9;
  return words * 1000 + (long)(floats * 10);
}

int ext(signed char a, short b, bool c, unsigned char d) { return a * 1000000 + b * 1000 + c * 100 + d; }

long s24(struct S24 s) { return s.a + 2 * s.b + 3 * s.c; }

struct S24 mk24(long x) { struct S24 s = {x, x * x, -x}; return s; }

static void *on_thread(void *unused) {
  (void)unused;
  printf("thread twice %d\n", rattle_twice(20));
  printf("thread sum10 %ld\n", rattle_sum10(2, 3, 5, 7, 11, 13, 17, 19, 23, 29));
  struct S24 m = rattle_mk24(-6);
  printf("thread mk24 %ld %ld %ld\n", m.a, m.b, m.c);
  return 0;
}

void c_driver(void) {
  printf("twice %d\n", rattle_twice(20));
  printf("sum10 %ld\n", rattle_sum10(3, 5, 7, 11, 13, 17, 19, 23, 29, 31));
  struct S24 m = rattle_mk24(4);
  printf("mk24 %ld %ld %ld\n", m.a, m.b, m.c);
  struct H3 h = {1.5, -2.25, 1e10};
  printf("hfa %lu\n", (unsigned long)rattle_hfa_bits(h));
  struct SDL s = {0.75, -9};
  printf("sdl %lu\n", (unsigned long)rattle_sdl(s));
  printf("fmix %.17g\n", rattle_fmix(1.5, 0.25f, 2.0));
  fflush(stdout);
  pthread_t thread;
  if (pthread_create(&thread, 0, on_thread, 0) != 0 || pthread_join(thread, 0) != 0) printf("no thread\n");
  printf("driver done\n");
}
