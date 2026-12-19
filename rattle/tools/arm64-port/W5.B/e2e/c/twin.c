// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// W5.B's C twin of the Rattle program in e2e/app/main.rt: `prog::main` and its exports, step for step in C,
// built by clang alone with driver.c. Its output is what the Rattle program has to print.

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct SDL { double d; long l; };
struct H3 { double a, b, c; };
struct S24 { long a, b, c; };

void report(int id, long value);
void report_f(int id, double value);
double sdl(struct SDL s);
struct H3 h3(double x);
long *c_array(void);
void print_array(const long *items, size_t count);
long many(long, long, long, long, long, long, long, long, long, long, double, double, double, double,
          double, double, double, double, double);
int ext(signed char a, short b, bool c, unsigned char d);
long s24(struct S24 s);
struct S24 mk24(long x);
void c_driver(void);

static _Thread_local long ORDER;
static _Thread_local long CALLS;

static uint64_t bits(double value) { uint64_t out; memcpy(&out, &value, 8); return out; }

static int cmp(const void *a, const void *b) {
  long x = *(const long *)a, y = *(const long *)b;
  long sign = x > y ? 1 : x < y ? -1 : 0;
  CALLS += 1;
  return (int)(sign * ORDER);
}

int rattle_twice(int x) { return (int)(2 * (long)x + ORDER); }

long rattle_sum10(long a1, long a2, long a3, long a4, long a5, long a6, long a7, long a8, long a9, long a10) {
  return a1 + 2 * a2 + 3 * a3 + 4 * a4 + 5 * a5 + 6 * a6 + 7 * a7 + 8 * a8 + 9 * a9 + 10 * a10;
}

struct S24 rattle_mk24(long x) { struct S24 s = {x, 3 * x, -x}; return s; }

long rattle_hfa_bits(struct H3 h) { return (long)(bits(h.a) + 2 * bits(h.b) + 3 * bits(h.c)); }

long rattle_sdl(struct SDL s) { return (long)(bits(s.d) + 5 * (uint64_t)s.l); }

double rattle_fmix(double a, float b, double c) { return a * c + (double)b; }

int main(void) {
  ORDER = -1;
  report(1, (long)strlen("hello, world"));
  struct SDL s = {1.5, 7};
  report_f(2, sdl(s));
  struct H3 h = h3(0.5);
  report(3, (long)bits(h.a));
  report(4, (long)bits(h.b));
  report(5, (long)bits(h.c));
  report(6, printf("printf a: %d %f\n", 42, 2.5));
  long *items = c_array();
  qsort(items, 6, 8, cmp);
  print_array(items, 6);
  report(7, CALLS);
  report(8, many(11, 22, 33, 44, 55, 66, 77, 88, 99, 110, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5));
  report(9, ext(-3, -300, true, 200));
  struct S24 arg = {5, 6, 7};
  report(10, s24(arg));
  struct S24 m = mk24(9);
  report(11, m.a);
  report(12, m.b);
  report(13, m.c);
  report(14, printf("printf b: %s %d %.3f %ld\n", "word", 7, 1.25, -5L));
  c_driver();
  return 0;
}
