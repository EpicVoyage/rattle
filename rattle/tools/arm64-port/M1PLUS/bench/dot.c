// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
//
// dot.c: peak throughput, on one core, of the dot-product and matrix-multiply instructions that M2+
// add (I8MM's SMMLA, BF16's BFDOT and BFMMLA) against what M1 has (SDOT, FMLA in f32 and f16).
// Each loop runs 12 independent accumulators, so latency does not limit it; the result is
// multiply-adds per nanosecond. Built by bench/run.sh with -march=armv8.6-a+i8mm+bf16 and run only on a
// chip that has them (hw.optional.arm.FEAT_I8MM and FEAT_BF16), never as part of Rattle.
#include <arm_neon.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>

#define N 200000000ull
#define K 12

static double now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + t.tv_nsec * 1e-9;
}

#define REPEAT12(X) X(0) X(1) X(2) X(3) X(4) X(5) X(6) X(7) X(8) X(9) X(10) X(11)

static float sdot(int8x16_t a, int8x16_t b) {
  int32x4_t acc[K];
  for (int i = 0; i < K; i++) acc[i] = vdupq_n_s32(i);
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = vdotq_s32(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  int32x4_t s = acc[0];
  for (int i = 1; i < K; i++) s = vaddq_s32(s, acc[i]);
  return (float)vaddvq_s32(s);
}

static float smmla(int8x16_t a, int8x16_t b) {
  int32x4_t acc[K];
  for (int i = 0; i < K; i++) acc[i] = vdupq_n_s32(i);
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = vmmlaq_s32(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  int32x4_t s = acc[0];
  for (int i = 1; i < K; i++) s = vaddq_s32(s, acc[i]);
  return (float)vaddvq_s32(s);
}

static float fmla32(float32x4_t a, float32x4_t b) {
  float32x4_t acc[K];
  for (int i = 0; i < K; i++) acc[i] = vdupq_n_f32(i);
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = vfmaq_f32(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  float32x4_t s = acc[0];
  for (int i = 1; i < K; i++) s = vaddq_f32(s, acc[i]);
  return vaddvq_f32(s);
}

static float fmadd(float a, float b) {
  float acc[K];
  for (int i = 0; i < K; i++) acc[i] = (float)i;
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = __builtin_fmaf(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  float s = 0;
  for (int i = 0; i < K; i++) s += acc[i];
  return s;
}

static float fmla16(float16x8_t a, float16x8_t b) {
  float16x8_t acc[K];
  for (int i = 0; i < K; i++) acc[i] = vdupq_n_f16(i);
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = vfmaq_f16(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  float16x8_t s = acc[0];
  for (int i = 1; i < K; i++) s = vaddq_f16(s, acc[i]);
  return (float)vgetq_lane_f16(s, 0);
}

static float bfdot(bfloat16x8_t a, bfloat16x8_t b) {
  float32x4_t acc[K];
  for (int i = 0; i < K; i++) acc[i] = vdupq_n_f32(i);
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = vbfdotq_f32(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  float32x4_t s = acc[0];
  for (int i = 1; i < K; i++) s = vaddq_f32(s, acc[i]);
  return vaddvq_f32(s);
}

static float bfmmla(bfloat16x8_t a, bfloat16x8_t b) {
  float32x4_t acc[K];
  for (int i = 0; i < K; i++) acc[i] = vdupq_n_f32(i);
  for (uint64_t n = 0; n < N / K; n++) {
#define X(i) acc[i] = vbfmmlaq_f32(acc[i], a, b);
    REPEAT12(X)
#undef X
    __asm__ volatile("" : "+w"(a));
  }
  float32x4_t s = acc[0];
  for (int i = 1; i < K; i++) s = vaddq_f32(s, acc[i]);
  return vaddvq_f32(s);
}

int main(void) {
  int8x16_t a8 = vdupq_n_s8(1), b8 = vdupq_n_s8(2);
  float32x4_t a32 = vdupq_n_f32(1e-9f), b32 = vdupq_n_f32(1e-9f);
  float16x8_t a16 = vdupq_n_f16(0), b16 = vdupq_n_f16(0);
  bfloat16x8_t abf = vreinterpretq_bf16_u16(vdupq_n_u16(0)), bbf = abf;
  struct { const char *name; int macs; const char *feature; } rows[] = {
    {"sdot   (i8 -> i32, DotProd, M1)", 16, "M1"},  {"smmla  (i8 -> i32, I8MM, M2+)", 32, "M2+"},
    {"fmadd  (f32 scalar, as Rattle's Simd lanes today)", 1, "M1"},
    {"fmla   (f32, M1)", 4, "M1"},                 {"fmla   (f16, FP16, M1)", 8, "M1"},
    {"bfdot  (bf16 -> f32, BF16, M2+)", 8, "M2+"}, {"bfmmla (bf16 -> f32, BF16, M2+)", 16, "M2+"},
  };
  volatile float sink = 0;
  for (int r = 0; r < 7; r++) {
    double t0 = now();
    switch (r) {
      case 0: sink += sdot(a8, b8); break;
      case 1: sink += smmla(a8, b8); break;
      case 2: sink += fmadd(1e-9f, 1e-9f); break;
      case 3: sink += fmla32(a32, b32); break;
      case 4: sink += fmla16(a16, b16); break;
      case 5: sink += bfdot(abf, bbf); break;
      case 6: sink += bfmmla(abf, bbf); break;
    }
    double s = now() - t0;
    printf("%-50s %6.2f Ginstr/s  %7.1f G multiply-adds/s\n", rows[r].name, N / s * 1e-9, N * rows[r].macs / s * 1e-9);
  }
  return sink == 12345.0f;
}
