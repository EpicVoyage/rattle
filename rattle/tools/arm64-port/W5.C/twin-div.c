// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// W5.C: the C twin of long/division.rt's divide_wide on A64 (third_party/compiler-builtins/compiler/
// backend/codegen/baseline/src/long/division.rt), run natively in a MAP_JIT page on this Mac.
//
// The x86-shaped instructions are lowered by tools/x86-oracle/replay/lower.c, the C twin of
// compiler/backend/arm64/assembler/src/encode.rt (as in P3.6's twin.c, whose helpers are copied here).
// It checks, against unsigned __int128 division:
//   - divide_wide alone (rdx:rax / r8 and / r9 with rdx < divisor): the quotient, the remainder, and
//     that rcx, rsi, rdi, r8, r9, r10 and r11 come back unchanged, on edge and random inputs of every
//     path (high word 0; divisor under 2^32; Knuth D, with each normalizing shift 0..63);
//   - divide_naturals (by_one_word and the wide path, which use divide_wide on r8 and on r9), all
//     128-by-128 cases on edges and random inputs;
// for both the new form (udiv, in a frame temporary at rbp - 56) and P3.6's bit loop (HEAD).
//   twin-div [time] [mutant N]
// `time` also times divide_wide per path (ns per call) and C's own u128 / u64. `mutant N` breaks the
// new form on purpose (the negative control): 1 skips the digit correction, 2 shifts the low bits of
// rax by s instead of 64 - s, 3 forgets to restore r11. Exit status 1 if any check fails.

#include "../../x86-oracle/replay/lower.c"

#include <libkern/OSCacheControl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <time.h>

static int mutant;

// ---- P3.6's frame pairs and emitting helpers (tools/arm64-port/P3.6/twin.c)

#define PAIR_DOWN 0x7Eu
#define PAIR_UP 2u
static void lower_push_frame(Buf *out) { put(out, pair(Store, Eight, PairPre, FP, LR, SP, PAIR_DOWN)); }
static void lower_pop_frame(Buf *out) { put(out, pair(Load, Eight, PairPost, FP, LR, SP, PAIR_UP)); }

static Instruction ins(IKind k) {
  Instruction i;
  memset(&i, 0, sizeof i);
  i.kind = k;
  return i;
}
static Source sreg(Register r) { Source s = {SrcReg, r, {Rax, 0}, 0}; return s; }
static Source simm(int32_t n) { Source s = {SrcImm, Rax, {Rax, 0}, n}; return s; }
static Source smem(Address a) { Source s = {SrcMem, Rax, a, 0}; return s; }
static Address at(Register base, int32_t offset) { Address a = {base, offset}; return a; }

static void emit(Assembler *a, Instruction i) { encode(&a->out, &a->flags, i); }
static void e_mov(Assembler *a, Register r, Source s) { Instruction i = ins(IMov); i.r = r; i.src = s; emit(a, i); }
static void e_lea(Assembler *a, Register r, Address x) { Instruction i = ins(ILea); i.r = r; i.at = x; emit(a, i); }
static void e_store(Assembler *a, Width w, Address x, Register r) {
  Instruction i = ins(IStore); i.r = r; i.width = w; i.at = x; emit(a, i);
}
static void e_alu(Assembler *a, AluOp op, Register r, Source s) {
  Instruction i = ins(IAlu); i.alu = op; i.r = r; i.src = s; emit(a, i);
}
static void e_imul(Assembler *a, Register r, Source s) { Instruction i = ins(IImul); i.r = r; i.src = s; emit(a, i); }
static void e_mul(Assembler *a, Register r) { Instruction i = ins(IMul); i.r = r; emit(a, i); }
static void e_div(Assembler *a, Register r) { Instruction i = ins(IDiv); i.r = r; emit(a, i); }
static void e_shift(Assembler *a, ShiftOp op, Register r) { Instruction i = ins(IShift); i.shift = op; i.r = r; emit(a, i); }
static void e_shift_imm(Assembler *a, ShiftOp op, Register r, u32 n) {
  Instruction i = ins(IShiftImm); i.shift = op; i.r = r; i.n = n; emit(a, i);
}
static void e_bits(Assembler *a, BitsOp op, Register r, Register from) {
  Instruction i = ins(IBits); i.bits = op; i.r = r; i.from = from; emit(a, i);
}
static void e_zero_extend(Assembler *a, Register r, Width w) { Instruction i = ins(IZeroExtend); i.r = r; i.width = w; emit(a, i); }
static void e_ret(Assembler *a) { emit(a, ins(IRet)); }
static RelativeOp rel(RelativeKind k) { RelativeOp op = {k, Below, Rax}; return op; }
static RelativeOp rel_if(Condition c) { RelativeOp op = {RelJumpIf, c, Rax}; return op; }
static void jump(Assembler *a, u32 label) { asm_jump(a, rel(RelJump), label); }
static void jump_if(Assembler *a, Condition c, u32 label) { asm_jump(a, rel_if(c), label); }
// Codegen::jump_if: cmp, then a conditional jump.
static void cmp_jump(Assembler *a, Register left, Condition c, Source right, u32 label) {
  e_alu(a, AluCmp, left, right);
  jump_if(a, c, label);
}

// ---- division.rt: P3.6's bit loop (divide_wide_by_bits; HEAD's divide_wide on A64)

static void divide_wide_by_bits(Assembler *a, Register divisor) {
  u32 take = asm_new_label(a);
  u32 next = asm_new_label(a);
  e_store(a, Bits64, at(Rsp, -8), Rcx);
  e_mov(a, Rcx, simm(64));
  u32 turn = asm_label_here(a);
  e_alu(a, AluAdd, Rax, sreg(Rax));
  e_alu(a, AluAdc, Rdx, sreg(Rdx));
  jump_if(a, Below, take);
  e_alu(a, AluCmp, Rdx, sreg(divisor));
  jump_if(a, Below, next);
  asm_bind(a, take);
  e_alu(a, AluSub, Rdx, sreg(divisor));
  e_alu(a, AluOr, Rax, simm(1));
  asm_bind(a, next);
  e_alu(a, AluSub, Rcx, simm(1));
  jump_if(a, NotEqual, turn);
  e_mov(a, Rcx, smem(at(Rsp, -8)));
}

// ---- division.rt: the new divide_wide_a64, line by line

static Address word_of(Address slot, int index) { return at(slot.base, slot.offset + 8 * index); }

static void restore(Assembler *a, Address slot) {
  e_mov(a, Rcx, smem(word_of(slot, 0)));
  e_mov(a, Rsi, smem(word_of(slot, 1)));
  e_mov(a, Rdi, smem(word_of(slot, 2)));
  e_mov(a, R10, smem(word_of(slot, 3)));
  if (mutant != 3) e_mov(a, R11, smem(word_of(slot, 4)));
}

static void by_digits(Assembler *a, Register divisor) {
  e_mov(a, Rcx, sreg(Rax));
  e_shift_imm(a, Shl, Rdx, 32);
  e_shift_imm(a, Shr, Rax, 32);
  e_alu(a, AluOr, Rax, sreg(Rdx));
  e_div(a, divisor);
  e_mov(a, Rsi, sreg(Rax));
  e_shift_imm(a, Shl, Rdx, 32);
  e_mov(a, Rax, sreg(Rcx));
  e_zero_extend(a, Rax, Bits32);
  e_alu(a, AluOr, Rax, sreg(Rdx));
  e_div(a, divisor);
  e_shift_imm(a, Shl, Rsi, 32);
  e_alu(a, AluOr, Rax, sreg(Rsi));
}

static void with_next_digit(Assembler *a, Register to, bool high) {
  e_mov(a, to, sreg(Rdx));
  e_shift_imm(a, Shl, to, 32);
  e_mov(a, Rcx, sreg(Rdi));
  if (high) e_shift_imm(a, Shr, Rcx, 32);
  else e_zero_extend(a, Rcx, Bits32);
  e_alu(a, AluOr, to, sreg(Rcx));
}

static void low_product(Assembler *a) {
  e_mov(a, Rcx, sreg(Rsi));
  e_zero_extend(a, Rcx, Bits32);
  e_imul(a, Rcx, sreg(Rax));
}

static void correct_digit(Assembler *a, bool high) {
  if (mutant == 1) return;
  u32 smaller = asm_new_label(a);
  u32 right = asm_new_label(a);
  u32 test = asm_label_here(a);
  e_mov(a, Rcx, sreg(Rax));
  e_shift_imm(a, Shr, Rcx, 32);
  cmp_jump(a, Rcx, NotEqual, simm(0), smaller);
  with_next_digit(a, R11, high);
  low_product(a);
  cmp_jump(a, Rcx, BelowOrEqual, sreg(R11), right);
  asm_bind(a, smaller);
  e_alu(a, AluSub, Rax, simm(1));
  e_alu(a, AluAdd, Rdx, sreg(R10));
  e_mov(a, Rcx, sreg(Rdx));
  e_shift_imm(a, Shr, Rcx, 32);
  cmp_jump(a, Rcx, Equal, simm(0), test);
  asm_bind(a, right);
}

static void normalized(Assembler *a, Register divisor, Address slot) {
  e_bits(a, Lzcnt, Rcx, divisor);
  e_store(a, Bits64, word_of(slot, 5), Rcx);
  e_mov(a, Rsi, sreg(divisor));
  e_shift(a, Shl, Rsi);
  e_shift(a, Shl, Rdx);
  e_mov(a, Rdi, sreg(Rax));
  e_shift(a, Shl, Rdi);
  if (mutant != 2) {
    e_mov(a, R11, sreg(Rcx));
    e_mov(a, Rcx, simm(63));
    e_alu(a, AluSub, Rcx, sreg(R11));
    e_shift_imm(a, Shr, Rax, 1);
  }
  e_shift(a, Shr, Rax);
  e_alu(a, AluOr, Rdx, sreg(Rax));
  e_mov(a, R10, sreg(Rsi));
  e_shift_imm(a, Shr, R10, 32);

  e_mov(a, Rax, sreg(Rdx));
  e_div(a, R10);
  correct_digit(a, true);
  with_next_digit(a, R11, true);
  low_product(a);
  e_alu(a, AluSub, R11, sreg(Rcx));
  e_store(a, Bits64, word_of(slot, 6), Rax);

  e_mov(a, Rax, sreg(R11));
  e_div(a, R10);
  correct_digit(a, false);
  with_next_digit(a, R11, false);
  low_product(a);
  e_alu(a, AluSub, R11, sreg(Rcx));
  e_mov(a, Rcx, smem(word_of(slot, 5)));
  e_shift(a, Shr, R11);
  e_mov(a, Rdx, sreg(R11));
  e_mov(a, Rcx, smem(word_of(slot, 6)));
  e_shift_imm(a, Shl, Rcx, 32);
  e_alu(a, AluOr, Rax, sreg(Rcx));
}

static void divide_wide_a64(Assembler *a, Register divisor, Address slot) {
  u32 general = asm_new_label(a);
  u32 large = asm_new_label(a);
  u32 done = asm_new_label(a);
  cmp_jump(a, Rdx, NotEqual, simm(0), general);
  e_div(a, divisor);
  jump(a, done);
  asm_bind(a, general);
  e_store(a, Bits64, word_of(slot, 0), Rcx);
  e_store(a, Bits64, word_of(slot, 1), Rsi);
  e_store(a, Bits64, word_of(slot, 2), Rdi);
  e_store(a, Bits64, word_of(slot, 3), R10);
  e_store(a, Bits64, word_of(slot, 4), R11);
  e_mov(a, Rcx, sreg(divisor));
  e_shift_imm(a, Shr, Rcx, 32);
  cmp_jump(a, Rcx, NotEqual, simm(0), large);
  by_digits(a, divisor);
  restore(a, slot);
  jump(a, done);
  asm_bind(a, large);
  normalized(a, divisor, slot);
  restore(a, slot);
  asm_bind(a, done);
}

// Which divide_wide the rest uses: 1 the new one, 0 the bit loop. Each statement's temporaries are
// fresh in the real code (Codegen::temporary); here every call gets the slot at rbp - 56.
static int use_new = 1;
#define SLOT at(Rbp, -56)
static void divide_wide(Assembler *a, Register divisor) {
  if (use_new) divide_wide_a64(a, divisor, SLOT);
  else divide_wide_by_bits(a, divisor);
}

// ---- the rest of division.rt, as in P3.6's twin

static void flip_count(Assembler *a) {
  e_mov(a, Rdx, simm(63));
  e_alu(a, AluSub, Rdx, sreg(Rcx));
  e_mov(a, Rcx, sreg(Rdx));
}

static void by_one_word(Assembler *a) {
  e_mov(a, Rax, sreg(Rdi));
  e_mov(a, Rdx, simm(0));
  e_div(a, R8);
  e_mov(a, Rdi, sreg(Rax));
  e_mov(a, Rax, sreg(Rsi));
  divide_wide(a, R8);
  e_mov(a, Rsi, sreg(Rdx));
  e_mov(a, Rdx, sreg(Rdi));
  e_mov(a, Rdi, simm(0));
}

static void raise_divisor(Assembler *a) {
  e_bits(a, Lzcnt, Rcx, R9);
  e_shift(a, Shl, R9);
  flip_count(a);
  e_mov(a, Rax, sreg(R8));
  e_shift_imm(a, Shr, Rax, 1);
  e_shift(a, Shr, Rax);
  e_alu(a, AluAdd, R9, sreg(Rax));
}

static void halve_dividend(Assembler *a) {
  e_mov(a, Rax, sreg(Rsi));
  e_shift_imm(a, Shr, Rax, 1);
  e_mov(a, Rdx, sreg(Rdi));
  e_shift_imm(a, Shl, Rdx, 63);
  e_alu(a, AluAdd, Rax, sreg(Rdx));
  e_mov(a, Rdx, sreg(Rdi));
  e_shift_imm(a, Shr, Rdx, 1);
}

static void guess_quotient(Assembler *a) {
  divide_wide(a, R9);
  e_shift(a, Shr, Rax);
  flip_count(a);
  e_shift(a, Shr, R9);
  e_alu(a, AluSub, Rax, simm(1));
  e_alu(a, AluAdc, Rax, simm(0));
}

static void take_product(Assembler *a) {
  e_mov(a, Rcx, sreg(Rax));
  e_mul(a, R8);
  e_alu(a, AluSub, Rsi, sreg(Rax));
  e_alu(a, AluSbb, Rdi, sreg(Rdx));
  e_mov(a, Rax, sreg(Rcx));
  e_imul(a, Rax, sreg(R9));
  e_alu(a, AluSub, Rdi, sreg(Rax));
}

static void try_subtracting(Assembler *a) {
  e_mov(a, Rax, sreg(Rcx));
  e_alu(a, AluAdd, Rax, simm(1));
  e_mov(a, Rdx, simm(0));
  e_alu(a, AluSub, Rsi, sreg(R8));
  e_alu(a, AluSbb, Rdi, sreg(R9));
}

static void add_back(Assembler *a) {
  e_mov(a, Rax, sreg(Rcx));
  e_alu(a, AluAdd, Rsi, sreg(R8));
  e_alu(a, AluAdc, Rdi, sreg(R9));
}

static void divide_naturals(Assembler *a) {
  u32 wide = asm_new_label(a);
  u32 done = asm_new_label(a);
  e_mov(a, Rsi, sreg(Rax));
  e_mov(a, Rdi, sreg(Rdx));
  cmp_jump(a, R9, NotEqual, simm(0), wide);
  by_one_word(a);
  jump(a, done);
  asm_bind(a, wide);
  raise_divisor(a);
  halve_dividend(a);
  guess_quotient(a);
  take_product(a);
  try_subtracting(a);
  jump_if(a, AboveOrEqual, done);
  add_back(a);
  asm_bind(a, done);
}

// ---- JIT

static unsigned char *jit_base;
static size_t jit_used;
#define JIT_BYTES (1u << 20)

static void *install(Assembler *a) {
  size_t len;
  unsigned char *bytes = asm_finish(a, &len);
  if (!bytes) { fprintf(stderr, "asm_finish failed\n"); exit(2); }
  if (jit_used + len > JIT_BYTES) { fprintf(stderr, "JIT full\n"); exit(2); }
  unsigned char *where = jit_base + jit_used;
  pthread_jit_write_protect_np(0);
  memcpy(where, bytes, len);
  pthread_jit_write_protect_np(1);
  sys_icache_invalidate(where, len);
  jit_used = (jit_used + len + 15) & ~(size_t)15;
  free(bytes);
  return where;
}

static Assembler A;
static Assembler *fresh(void) {
  if (!A.out.bytes) { A.out.cap = 1 << 20; A.out.bytes = malloc(A.out.cap); }
  asm_new(&A);
  return &A;
}

// A frame for the code: stp x29, x30, [sp, #-16]!; mov x29, sp; sp -= 64 (the slot is x29 - 56).
static void open_test_frame(Assembler *a) {
  lower_push_frame(&a->out);
  e_lea(a, Rbp, at(Rsp, 0));
  e_lea(a, Rsp, at(Rsp, -64));
}
static void close_test_frame(Assembler *a) {
  e_lea(a, Rsp, at(Rbp, 0));
  lower_pop_frame(&a->out);
}

static u64 rng = 0x9E3779B97F4A7C15ull;
static u64 next64(void) {
  rng ^= rng << 13;
  rng ^= rng >> 7;
  rng ^= rng << 17;
  return rng;
}

static int failures;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; if (failures < 20) { printf("FAIL: "); printf(__VA_ARGS__); printf("\n"); } } } while (0)

// x0 rdi, x1 rsi, x2 rdx, x3 rcx, x4 r8, x5 r9, x6 rax, x7 r10 (the out array).
typedef void (*Fn)(u64 rdi, u64 rsi, u64 rdx, u64 rcx, u64 r8, u64 r9, u64 rax, u64 *out);

// divide_wide alone by `divisor` (r8 or r9). r11 gets r9's value first, so that all of rcx, rsi,
// rdi, r8, r9, r10 and r11 are known. out: rax, rdx, rcx, rsi, rdi, r8, r9, r11.
static Fn build_wide(Register divisor) {
  Assembler *a = fresh();
  open_test_frame(a);
  e_mov(a, R11, sreg(R9));
  divide_wide(a, divisor);
  Register regs[8] = {Rax, Rdx, Rcx, Rsi, Rdi, R8, R9, R11};
  for (int i = 0; i < 8; i++) e_store(a, Bits64, at(R10, 8 * i), regs[i]);
  close_test_frame(a);
  e_ret(a);
  return (Fn)install(a);
}

// divide_naturals: rdx:rax by r9:r8; out: the quotient rdx:rax, the remainder rdi:rsi.
static Fn build_division(void) {
  Assembler *a = fresh();
  open_test_frame(a);
  divide_naturals(a);
  e_store(a, Bits64, at(R10, 0), Rax);
  e_store(a, Bits64, at(R10, 8), Rdx);
  e_store(a, Bits64, at(R10, 16), Rsi);
  e_store(a, Bits64, at(R10, 24), Rdi);
  close_test_frame(a);
  e_ret(a);
  return (Fn)install(a);
}

static long wide_cases;
static void check_wide(Fn f, Register divisor, u64 hi, u64 lo, u64 d) {
  if (d == 0 || hi >= d) return;
  wide_cases++;
  u64 out[8] = {0};
  u64 rdi = next64(), rsi = next64(), rcx = next64(), other = next64();
  u64 r8 = divisor == R8 ? d : other, r9 = divisor == R9 ? d : other;
  f(rdi, rsi, hi, rcx, r8, r9, lo, out);
  unsigned __int128 n = ((unsigned __int128)hi << 64) | lo;
  CHECK(out[0] == (u64)(n / d) && out[1] == (u64)(n % d) && out[2] == rcx && out[3] == rsi && out[4] == rdi &&
            out[5] == r8 && out[6] == r9 && out[7] == r9,
        "wide by %s %016llx:%016llx / %016llx: q %016llx (want %016llx) r %016llx (want %016llx) kept %d%d%d%d%d%d",
        divisor == R8 ? "r8" : "r9", (unsigned long long)hi, (unsigned long long)lo, (unsigned long long)d,
        (unsigned long long)out[0], (unsigned long long)(u64)(n / d), (unsigned long long)out[1],
        (unsigned long long)(u64)(n % d), out[2] == rcx, out[3] == rsi, out[4] == rdi, out[5] == r8, out[6] == r9,
        out[7] == r9);
}

static long full_cases;
static void check_division(Fn f, unsigned __int128 n, unsigned __int128 d) {
  if (d == 0) return;
  full_cases++;
  u64 out[8] = {0};
  f(0, 0, (u64)(n >> 64), 0, (u64)d, (u64)(d >> 64), (u64)n, out);
  unsigned __int128 q = ((unsigned __int128)out[1] << 64) | out[0];
  unsigned __int128 r = ((unsigned __int128)out[3] << 64) | out[2];
  CHECK(q == n / d && r == n % d, "u128 %016llx%016llx / %016llx%016llx: got q %016llx%016llx r %016llx%016llx",
        (unsigned long long)(n >> 64), (unsigned long long)n, (unsigned long long)(d >> 64), (unsigned long long)d,
        (unsigned long long)out[1], (unsigned long long)out[0], (unsigned long long)out[3], (unsigned long long)out[2]);
}

static const u64 edges[] = {0, 1, 2, 3, 0x7FFFFFFFull, 0x80000000ull, 0xFFFFFFFFull, 0x100000000ull, 0x100000001ull,
                            0x7FFFFFFFFFFFFFFFull, 0x8000000000000000ull, 0x8000000000000001ull,
                            0xFFFFFFFF00000000ull, 0xFFFFFFFFFFFFFFFEull, 0xFFFFFFFFFFFFFFFFull, 0x123456789ABCDEF0ull};
#define NE (sizeof edges / sizeof edges[0])

static void wide_tests(Register divisor) {
  Fn f = build_wide(divisor);
  for (size_t i = 0; i < NE; i++)
    for (size_t j = 0; j < NE; j++)
      for (size_t k = 0; k < NE; k++) {
        check_wide(f, divisor, edges[i], edges[j], edges[k]);
        // hi just below the divisor, the largest high word there is.
        if (edges[k]) check_wide(f, divisor, edges[k] - 1, edges[j], edges[k]);
      }
  for (int t = 0; t < 300000; t++) {
    int s = t % 64;  // every normalizing shift
    u64 d = next64() >> s;
    if (t % 5 == 0) d = (d >> 32) | 1;  // divisors under 2^32
    if (d == 0) d = 1;
    u64 hi = (t % 7 == 0) ? 0 : next64() % d;
    if (t % 11 == 0) hi = d - 1;
    u64 lo = next64();
    if (t % 13 == 0) lo = ~0ull;
    check_wide(f, divisor, hi, lo, d);
  }
  // Knuth D's corrections: divisors whose low digit is large and whose top digit is small after
  // normalizing, with dividends just under a multiple.
  for (int t = 0; t < 200000; t++) {
    u64 top = 0x80000000ull | (next64() & 0xFF), low = 0xFFFFFFFFull - (next64() & 0xFFFF);
    u64 d = ((top << 32) | low) >> (t % 64);
    if (d == 0) d = 1;
    unsigned __int128 q = next64(), n = q * d + (next64() % d);
    if ((u64)(n >> 64) >= d) continue;
    check_wide(f, divisor, (u64)(n >> 64), (u64)n, d);
    if (n) check_wide(f, divisor, (u64)((n - 1) >> 64), (u64)(n - 1), d);
  }
}

static void division_tests(void) {
  Fn full = build_division();
  for (size_t i = 0; i < NE; i++)
    for (size_t j = 0; j < NE; j++)
      for (size_t k = 0; k < NE; k++)
        for (size_t l = 0; l < NE; l++) {
          unsigned __int128 n = ((unsigned __int128)edges[i] << 64) | edges[j];
          unsigned __int128 d = ((unsigned __int128)edges[k] << 64) | edges[l];
          check_division(full, n, d);
        }
  for (int t = 0; t < 300000; t++) {
    unsigned __int128 n = ((unsigned __int128)next64() << 64) | next64();
    unsigned __int128 d = ((unsigned __int128)next64() << 64) | next64();
    n >>= (int)(next64() % 128);
    d >>= (int)(next64() % 128);
    check_division(full, n, d);
  }
}

static double now(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec + ts.tv_nsec * 1e-9;
}

#define TIMED 2000000
static u64 sink;
__attribute__((noinline)) static u64 c_divide(unsigned __int128 n, u64 d) { return (u64)(n / d); }

// ns per call of divide_wide by r8, for inputs of one path.
static void time_path(const char *path, Fn f, int which) {
  static u64 his[1024], los[1024], ds[1024];
  for (int i = 0; i < 1024; i++) {
    u64 d = which == 0 ? next64() | 1 : which == 1 ? (next64() >> 33) | 1 : next64() | (1ull << 40);
    ds[i] = d;
    his[i] = which == 0 ? 0 : next64() % d;
    los[i] = next64();
  }
  u64 out[8];
  double start = now();
  for (int t = 0; t < TIMED; t++) {
    int i = t & 1023;
    f(0, 0, his[i], 0, ds[i], 0, los[i], out);
    sink += out[0];
  }
  double ns = (now() - start) * 1e9 / TIMED;
  start = now();
  for (int t = 0; t < TIMED; t++) {
    int i = t & 1023;
    sink += c_divide(((unsigned __int128)his[i] << 64) | los[i], ds[i]);
  }
  double c_ns = (now() - start) * 1e9 / TIMED;
  printf("time %-10s %-18s %7.2f ns per call (C's u128 / u64: %.2f ns)\n", use_new ? "udiv" : "bit loop", path, ns,
         c_ns);
}

int main(int argc, char **argv) {
  int timing = 0;
  for (int i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "time")) timing = 1;
    else if (!strcmp(argv[i], "mutant") && i + 1 < argc) mutant = atoi(argv[++i]);
  }
  jit_base = mmap(NULL, JIT_BYTES, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON | MAP_JIT, -1, 0);
  if (jit_base == MAP_FAILED) { perror("mmap"); return 2; }
  for (use_new = 1; use_new >= 0; use_new--) {
    if (mutant && !use_new) break;
    const char *name = use_new ? "udiv" : "bit loop";
    int before = failures;
    wide_cases = full_cases = 0;
    wide_tests(R8);
    wide_tests(R9);
    printf("%s divide_wide: %ld cases\n", name, wide_cases);
    division_tests();
    printf("%s divide_naturals: %ld cases\n", name, full_cases);
    // Words of divide_wide by r8, as a measure of code size.
    Assembler *a = fresh();
    divide_wide(a, R8);
    printf("%s divide_wide by r8: %zu words; %d failures\n", name, a->out.len / 4, failures - before);
    if (timing) {
      Fn f = build_wide(R8);
      jit_used = 0;  // the JIT is reused only for timing
      f = build_wide(R8);
      time_path("high word 0", f, 0);
      time_path("divisor < 2^32", f, 1);
      time_path("divisor >= 2^32", f, 2);
    }
  }
  printf("%s: %d failures%s\n", failures ? "FAIL" : "PASS", failures, mutant ? " (mutant)" : "");
  return failures != 0;
}
