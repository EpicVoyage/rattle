// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

// P3.6: C twins of the A64 side of the baseline hooks, run natively in a MAP_JIT page on this Mac.
//
// The x86-shaped instructions are lowered by tools/x86-oracle/replay/lower.c, the C twin of
// compiler/backend/arm64/assembler/src/encode.rt, on the crate's tests/ref/ref.c (flags, machine,
// labels). On top of that this file has
//   - the C twin of the five arms that P3.6 added to encode.rt (LoadAcquire, StoreRelease, Fence,
//     PushFrame, PopFrame) and of the pairs that `impl Instruction` gives (fence, open_frame,
//     close_frame); `words` prints their words, which run.sh compares with clang's,
//   - the C twin of long/division.rt (divide_naturals, with divide_wide on its A64 path), checked
//     against unsigned __int128 division,
//   - the C twin of memory/routines.rt, both paths (is_a64 true and false), checked against memmove,
//     memset and memcmp, and timed,
//   - a frame test: a caller with two words on the stack, a callee that opens a frame, reads them at
//     rbp + 16 and rbp + 24, calls a leaf with `bl` and returns,
//   - an atomics test: StoreRelease, Fence and LoadAcquire at 16 and 32 bits.
// It tests the twins, not the Rattle code; the Rattle code was written from the same text.

#include "../../x86-oracle/replay/lower.c"

#include <libkern/OSCacheControl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <time.h>

// ---- The new arms of encode.rt

static void lower_load_acquire(Buf *out, Register r, Width w, Address from) {
  u32 base = machine_address(out, from);
  u32 rd = writable(r);
  put(out, load_acquire(bytes_of(w), rd, base));
  written(out, r);
}

static void lower_store_release(Buf *out, Width w, Address to, Register r) {
  u32 rt = readable(out, r, TEMP);
  u32 base = machine_address(out, to);
  put(out, store_release(bytes_of(w), rt, base));
}

#define PAIR_DOWN 0x7Eu
#define PAIR_UP 2u

static void lower_fence_word(Buf *out) { put(out, barrier(Dmb, ISH)); }
static void lower_push_frame(Buf *out) { put(out, pair(Store, Eight, PairPre, FP, LR, SP, PAIR_DOWN)); }
static void lower_pop_frame(Buf *out) { put(out, pair(Load, Eight, PairPost, FP, LR, SP, PAIR_UP)); }

// ---- The C twin of `impl Instruction` in arm64/assembler/src/instruction.rt: the pairs that the
// baseline emits with emit_pair. Flags pass through unchanged, as in the crate's `encode`.

static Flags no_flags = KUnknown;

// Instruction::fence(at) = [Mov(Rax, Imm(0)), Fence(at)]
static void lower_fence(Buf *out) {
  Instruction i;
  memset(&i, 0, sizeof i);
  i.kind = IMov; i.r = Rax; i.src.kind = SrcImm; i.src.imm = 0;
  encode(out, &no_flags, i);
  lower_fence_word(out);
}

// Instruction::open_frame() = [PushFrame, Lea(Rbp, [rsp + 0])]
static void lower_open_frame(Buf *out) {
  lower_push_frame(out);
  Instruction i;
  memset(&i, 0, sizeof i);
  i.kind = ILea; i.r = Rbp; i.at.base = Rsp; i.at.offset = 0;
  encode(out, &no_flags, i);
}

// Instruction::close_frame() = [Lea(Rsp, [rbp + 0]), PopFrame]
static void lower_close_frame(Buf *out) {
  Instruction i;
  memset(&i, 0, sizeof i);
  i.kind = ILea; i.r = Rsp; i.at.base = Rbp; i.at.offset = 0;
  encode(out, &no_flags, i);
  lower_pop_frame(out);
}

// ---- Emitting x86-shaped instructions into a twin Assembler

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
static void e_movabs(Assembler *a, Register r, u64 n) { Instruction i = ins(IMovAbs); i.r = r; i.n = n; emit(a, i); }
static void e_lea(Assembler *a, Register r, Address x) { Instruction i = ins(ILea); i.r = r; i.at = x; emit(a, i); }
static void e_load(Assembler *a, Register r, Width w, Address x) {
  Instruction i = ins(ILoad); i.r = r; i.width = w; i.at = x; emit(a, i);
}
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
static void e_set(Assembler *a, Condition c, Register r) { Instruction i = ins(ISet); i.cond = c; i.r = r; emit(a, i); }
static void e_cmov(Assembler *a, Condition c, Register r, Register from) {
  Instruction i = ins(ICmov); i.cond = c; i.r = r; i.from = from; emit(a, i);
}
static void e_ret(Assembler *a) { emit(a, ins(IRet)); }
static RelativeOp rel(RelativeKind k) { RelativeOp op = {k, Below, Rax}; return op; }
static RelativeOp rel_if(Condition c) { RelativeOp op = {RelJumpIf, c, Rax}; return op; }
static void jump(Assembler *a, u32 label) { asm_jump(a, rel(RelJump), label); }
static void jump_if(Assembler *a, Condition c, u32 label) { asm_jump(a, rel_if(c), label); }
static void call(Assembler *a, u32 label) { asm_jump(a, rel(RelCall), label); }

// ---- long/division.rt

// divide_wide, on its A64 path.
static void divide_wide(Assembler *a, Register divisor) {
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

// Codegen::jump_if: cmp, then a conditional jump.
static void cmp_jump(Assembler *a, Register left, Condition c, Source right, u32 label) {
  e_alu(a, AluCmp, left, right);
  jump_if(a, c, label);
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

// ---- memory/routines.rt, both paths

typedef enum { Up, Down, Fill } Way;
typedef enum { Narrow, WidePiece } PieceKind;
typedef struct { PieceKind kind; Width width; } Piece;
static bool A64;  // is_a64() of the routine being built

static void advance(Assembler *a, Way way, int bytes) {
  switch (way) {
    case Up: e_lea(a, Rdi, at(Rdi, bytes)); e_lea(a, Rsi, at(Rsi, bytes)); break;
    case Down: e_lea(a, Rdi, at(Rdi, -bytes)); e_lea(a, Rsi, at(Rsi, -bytes)); break;
    case Fill: e_lea(a, Rdi, at(Rdi, bytes)); break;
  }
  e_lea(a, Rdx, at(Rdx, -bytes));
}

static void read_piece(Assembler *a, Piece p, Address from) {
  if (p.kind == Narrow) e_load(a, Rax, p.width, from);
  else machine_load_wide(&a->out, from);
}
static void write_piece(Assembler *a, Piece p, Address to) {
  if (p.kind == Narrow) e_store(a, p.width, to, Rax);
  else machine_store_wide(&a->out, to);
}

static void step(Assembler *a, Way way, Piece p, int bytes, int done) {
  int ahead = done, back = -(done + bytes);
  switch (way) {
    case Up: read_piece(a, p, at(Rsi, ahead)); write_piece(a, p, at(Rdi, ahead)); break;
    case Down: read_piece(a, p, at(Rsi, back)); write_piece(a, p, at(Rdi, back)); break;
    case Fill: write_piece(a, p, at(Rdi, ahead)); break;
  }
}

static void steps(Assembler *a, Way way, Piece p, int bytes, int count) {
  step(a, way, p, bytes, 0);
  if (count == 4) {
    step(a, way, p, bytes, bytes);
    step(a, way, p, bytes, 2 * bytes);
    step(a, way, p, bytes, 3 * bytes);
  }
}

static void while_fits(Assembler *a, Way way, Piece p, int bytes, int count) {
  u32 start = asm_new_label(a);
  u32 done = asm_new_label(a);
  int total = count * bytes;
  asm_bind(a, start);
  cmp_jump(a, Rdx, Below, simm(total), done);
  steps(a, way, p, bytes, count);
  advance(a, way, total);
  jump(a, start);
  asm_bind(a, done);
}

static void until_aligned(Assembler *a, Way way, Width w, int bytes, int mask) {
  u32 start = asm_new_label(a);
  u32 done = asm_new_label(a);
  asm_bind(a, start);
  cmp_jump(a, Rdx, Below, simm(bytes), done);
  e_mov(a, Rcx, sreg(Rdi));
  e_alu(a, AluAnd, Rcx, simm(mask));
  jump_if(a, Equal, done);
  Piece p = {Narrow, w};
  step(a, way, p, bytes, 0);
  advance(a, way, bytes);
  jump(a, start);
  asm_bind(a, done);
}

static void align_long(Assembler *a, Way way) {
  u32 shortl = asm_new_label(a);
  cmp_jump(a, Rdx, Below, simm(4096), shortl);
  until_aligned(a, way, Bits8, 1, 7);
  until_aligned(a, way, Bits64, 8, 31);
  asm_bind(a, shortl);
}

static void align(Assembler *a, Way way) {
  if (A64) return;
  if (way != Down) { align_long(a, way); return; }
  u32 skip = asm_new_label(a);
  e_mov(a, Rcx, sreg(Rsi));
  e_alu(a, AluAnd, Rcx, simm(31));
  jump_if(a, Equal, skip);
  align_long(a, way);
  asm_bind(a, skip);
}

static void spread(Assembler *a, Way way) {
  if (way == Fill) {
    machine_to_xmm(&a->out, Xmm0, Rax);
    machine_spread_wide(&a->out, Xmm0);
  }
}

static const Piece WIDE = {WidePiece, Bits64};

static void wide_pieces(Assembler *a, Way way) {
  u32 few = asm_new_label(a);
  cmp_jump(a, Rdx, Below, simm(32), few);
  align(a, way);
  spread(a, way);
  while_fits(a, way, WIDE, 32, 4);
  while_fits(a, way, WIDE, 32, 1);
  // ClearHighHalves writes nothing on A64.
  asm_bind(a, few);
}

static void all_bytes(Assembler *a, Way way) {
  wide_pieces(a, way);
  Piece p64 = {Narrow, Bits64}, p32 = {Narrow, Bits32}, p8 = {Narrow, Bits8};
  while_fits(a, way, p64, 8, 1);
  while_fits(a, way, p32, 4, 1);
  while_fits(a, way, p8, 1, 1);
  e_ret(a);
}

static void both_ends(Assembler *a, Width w, int bytes) {
  u32 fewer = asm_new_label(a);
  int back = -bytes;
  cmp_jump(a, Rdx, Below, simm(bytes), fewer);
  e_load(a, Rax, w, at(Rsi, 0));
  e_alu(a, AluAdd, Rsi, sreg(Rdx));
  e_load(a, Rcx, w, at(Rsi, back));
  e_store(a, w, at(Rdi, 0), Rax);
  e_alu(a, AluAdd, Rdi, sreg(Rdx));
  e_store(a, w, at(Rdi, back), Rcx);
  e_ret(a);
  asm_bind(a, fewer);
}

static void few_bytes(Assembler *a) {
  u32 many = asm_new_label(a);
  cmp_jump(a, Rdx, AboveOrEqual, simm(17), many);
  both_ends(a, Bits64, 8);
  both_ends(a, Bits32, 4);
  both_ends(a, Bits16, 2);
  both_ends(a, Bits8, 1);
  e_ret(a);
  asm_bind(a, many);
}

static void copy_routine(Assembler *a) {
  u32 down = asm_new_label(a);
  few_bytes(a);
  e_mov(a, Rax, sreg(Rdi));
  e_alu(a, AluSub, Rax, sreg(Rsi));
  cmp_jump(a, Rax, Below, sreg(Rdx), down);
  all_bytes(a, Up);
  asm_bind(a, down);
  e_alu(a, AluAdd, Rdi, sreg(Rdx));
  e_alu(a, AluAdd, Rsi, sreg(Rdx));
  all_bytes(a, Down);
}

static void fill_routine(Assembler *a) {
  e_movabs(a, Rax, 0x0101010101010101ull);
  e_imul(a, Rax, sreg(Rsi));
  all_bytes(a, Fill);
}

static void unless_same(Assembler *a, int ahead, u32 to) {
  machine_load_wide(&a->out, at(Rdi, ahead));
  machine_equal_wide(&a->out, at(Rsi, ahead));
  machine_signs_wide(&a->out, Rax);
  cmp_jump(a, Rax, NotEqual, simm(15), to);
}

static void pass_four(Assembler *a, u32 to) {
  unless_same(a, 0, to);
  unless_same(a, 32, to);
  unless_same(a, 64, to);
  unless_same(a, 96, to);
  advance(a, Up, 128);
}

static void pass_many(Assembler *a) {
  u32 few = asm_new_label(a);
  u32 start = asm_new_label(a);
  u32 done = asm_new_label(a);
  cmp_jump(a, Rdx, Below, simm(160), few);
  asm_bind(a, start);
  pass_four(a, done);
  cmp_jump(a, Rdx, AboveOrEqual, simm(160), start);
  asm_bind(a, done);
  asm_bind(a, few);
}

static void if_block_fits(Assembler *a, u32 to) { cmp_jump(a, Rdx, AboveOrEqual, simm(32), to); }

static void unless_equal(Assembler *a, int ahead, u32 to) {
  e_load(a, Rax, Bits64, at(Rdi, ahead));
  e_alu(a, AluCmp, Rax, smem(at(Rsi, ahead)));
  jump_if(a, NotEqual, to);
}

static void pass_block(Assembler *a, u32 to) {
  unless_equal(a, 0, to);
  unless_equal(a, 8, to);
  unless_equal(a, 16, to);
  unless_equal(a, 24, to);
  advance(a, Up, 32);
}

static void pass_equal(Assembler *a, Width w, int bytes, u32 shortl, u32 differ) {
  cmp_jump(a, Rdx, Below, simm(bytes), shortl);
  e_load(a, Rax, w, at(Rdi, 0));
  e_load(a, Rcx, w, at(Rsi, 0));
  cmp_jump(a, Rax, NotEqual, sreg(Rcx), differ);
  advance(a, Up, bytes);
}

static void last_word(Assembler *a, u32 differ) {
  e_alu(a, AluAdd, Rdi, sreg(Rdx));
  e_alu(a, AluAdd, Rsi, sreg(Rdx));
  e_load(a, Rax, Bits64, at(Rdi, -8));
  e_load(a, Rcx, Bits64, at(Rsi, -8));
  cmp_jump(a, Rax, NotEqual, sreg(Rcx), differ);
}

static void while_equal(Assembler *a, u32 differ) {
  u32 start = asm_new_label(a);
  u32 done = asm_new_label(a);
  asm_bind(a, start);
  pass_equal(a, Bits64, 8, done, differ);
  cmp_jump(a, Rdx, AboveOrEqual, simm(9), start);
  last_word(a, differ);
  e_mov(a, Rax, simm(0));
  e_ret(a);
  asm_bind(a, done);
}

static void once_equal(Assembler *a, Width w, int bytes, u32 differ) {
  u32 shortl = asm_new_label(a);
  pass_equal(a, w, bytes, shortl, differ);
  asm_bind(a, shortl);
}

static void differing_bytes(Assembler *a) {
  e_mov(a, Rdx, sreg(Rcx));
  e_alu(a, AluSub, Rcx, sreg(Rax));
  e_bits(a, Tzcnt, Rcx, Rcx);
  e_shift_imm(a, Shr, Rcx, 3);
  e_shift_imm(a, Shl, Rcx, 3);
  e_shift(a, Shr, Rax);
  e_shift(a, Shr, Rdx);
  e_zero_extend(a, Rax, Bits8);
  e_zero_extend(a, Rdx, Bits8);
  e_mov(a, Rcx, sreg(Rdx));
}

static void order_words(Assembler *a) {
  e_alu(a, AluCmp, Rax, sreg(Rcx));
  e_set(a, NotEqual, Rax);
  e_zero_extend(a, Rax, Bits8);
  e_mov(a, Rcx, simm(-1));
  e_cmov(a, Below, Rax, Rcx);
}

static void compare_routine(Assembler *a) {
  u32 blocks = asm_new_label(a);
  u32 words = asm_new_label(a);
  u32 differ = asm_new_label(a);
  u32 many = asm_new_label(a);
  if_block_fits(a, many);
  asm_bind(a, words);
  while_equal(a, differ);
  once_equal(a, Bits32, 4, differ);
  once_equal(a, Bits16, 2, differ);
  once_equal(a, Bits8, 1, differ);
  e_mov(a, Rax, simm(0));
  e_ret(a);
  asm_bind(a, differ);
  differing_bytes(a);
  order_words(a);
  e_ret(a);
  asm_bind(a, many);
  if (!A64) pass_many(a);
  asm_bind(a, blocks);
  pass_block(a, words);
  if_block_fits(a, blocks);
  jump(a, words);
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
  unsigned char *at = jit_base + jit_used;
  pthread_jit_write_protect_np(0);
  memcpy(at, bytes, len);
  pthread_jit_write_protect_np(1);
  sys_icache_invalidate(at, len);
  jit_used = (jit_used + len + 15) & ~(size_t)15;
  free(bytes);
  return at;
}

static Assembler A;
static Assembler *fresh(void) {
  if (!A.out.bytes) { A.out.cap = 1 << 20; A.out.bytes = malloc(A.out.cap); }
  asm_new(&A);
  return &A;
}

// C calls this with rax's value in x0 and gets rax back in x0: the routine's result is in x6.
// glue: OpenFrame; mov x6, x0 is not needed (callers pass in x0..x7); bl body; mov x0, x6;
// CloseFrame; ret.
static void glue_call(Assembler *a, u32 body) {
  lower_open_frame(&a->out);
  call(a, body);
  put(&a->out, mov_reg(X, 0, 6));
  lower_close_frame(&a->out);
  e_ret(a);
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

// ---- Tests

static void print_words(const char *name, Buf *b) {
  printf("%s", name);
  for (size_t i = 0; i < b->len; i += 4) {
    u32 w;
    memcpy(&w, b->bytes + i, 4);
    printf(" %08x", w);
  }
  printf("\n");
}

static void new_words(void) {
  Buf b = {malloc(256), 0, 256};
#define CASE(name, code) do { b.len = 0; code; print_words(name, &b); } while (0)
  CASE("open_frame", lower_open_frame(&b));
  CASE("close_frame", lower_close_frame(&b));
  CASE("fence", lower_fence(&b));
  CASE("ldar_x6_x0", lower_load_acquire(&b, Rax, Bits64, at(Rdi, 0)));
  CASE("ldarb_w6_x0", lower_load_acquire(&b, Rax, Bits8, at(Rdi, 0)));
  CASE("ldarh_w6_x1p8", lower_load_acquire(&b, Rax, Bits16, at(Rsi, 8)));
  CASE("ldar_w6_x29m24", lower_load_acquire(&b, Rax, Bits32, at(Rbp, -24)));
  CASE("ldar_x6_spp16", lower_load_acquire(&b, Rax, Bits64, at(Rsp, 16)));
  CASE("ldar_x6_x0p0x12345", lower_load_acquire(&b, Rax, Bits64, at(Rdi, 0x12345)));
  CASE("stlr_x1_x0", lower_store_release(&b, Bits64, at(Rdi, 0), Rsi));
  CASE("stlrb_w1_x0", lower_store_release(&b, Bits8, at(Rdi, 0), Rsi));
  CASE("stlrh_w1_x0", lower_store_release(&b, Bits16, at(Rdi, 0), Rsi));
  CASE("stlr_w1_x0p4", lower_store_release(&b, Bits32, at(Rdi, 4), Rsi));
  CASE("stlr_x6_sp", lower_store_release(&b, Bits64, at(Rsp, 0), Rax));
  CASE("stlr_x8_x2", lower_store_release(&b, Bits64, at(Rdx, 0), R11));
  free(b.bytes);
  OptU32 down = imm_pair(-16, Eight), up = imm_pair(16, Eight);
  printf("imm_pair -16 %s %x, 16 %s %x\n", down.some ? "some" : "none", down.value, up.some ? "some" : "none",
         up.value);
}

typedef void (*DivFn)(u64, u64, u64 hi, u64 rcx, u64 dlo, u64 dhi, u64 lo, u64 *out);

static DivFn build_division(void) {
  Assembler *a = fresh();
  divide_naturals(a);
  Address out = {R10, 0};
  e_store(a, Bits64, out, Rax);
  out.offset = 8; e_store(a, Bits64, out, Rdx);
  out.offset = 16; e_store(a, Bits64, out, Rsi);
  out.offset = 24; e_store(a, Bits64, out, Rdi);
  e_ret(a);
  return (DivFn)install(a);
}

// divide_wide alone, with the divisor in r8 and rcx kept.
static DivFn build_wide(void) {
  Assembler *a = fresh();
  divide_wide(a, R8);
  Address out = {R10, 0};
  e_store(a, Bits64, out, Rax);
  out.offset = 8; e_store(a, Bits64, out, Rdx);
  out.offset = 16; e_store(a, Bits64, out, Rcx);
  out.offset = 24; e_store(a, Bits64, out, R8);
  e_ret(a);
  return (DivFn)install(a);
}

static void check_division(DivFn f, unsigned __int128 n, unsigned __int128 d) {
  if (d == 0) return;
  u64 out[4] = {0};
  f(0, 0, (u64)(n >> 64), 0, (u64)d, (u64)(d >> 64), (u64)n, out);
  unsigned __int128 q = ((unsigned __int128)out[1] << 64) | out[0];
  unsigned __int128 r = ((unsigned __int128)out[3] << 64) | out[2];
  CHECK(q == n / d && r == n % d, "u128 %016llx%016llx / %016llx%016llx: got q %016llx%016llx r %016llx%016llx",
        (unsigned long long)(n >> 64), (unsigned long long)n, (unsigned long long)(d >> 64),
        (unsigned long long)d, (unsigned long long)out[1], (unsigned long long)out[0],
        (unsigned long long)out[3], (unsigned long long)out[2]);
}

static void check_wide(DivFn f, u64 hi, u64 lo, u64 d) {
  if (hi >= d) return;
  u64 out[4] = {0};
  u64 rcx = next64();
  f(0, 0, hi, rcx, d, 0, lo, out);
  unsigned __int128 n = ((unsigned __int128)hi << 64) | lo;
  CHECK(out[0] == (u64)(n / d) && out[1] == (u64)(n % d) && out[2] == rcx && out[3] == d,
        "wide %016llx:%016llx / %016llx: q %016llx r %016llx rcx %d", (unsigned long long)hi,
        (unsigned long long)lo, (unsigned long long)d, (unsigned long long)out[0],
        (unsigned long long)out[1], out[2] == rcx);
}

static void division(void) {
  DivFn wide = build_wide();
  const u64 edges[] = {0, 1, 2, 3, 0x7FFFFFFFFFFFFFFFull, 0x8000000000000000ull, 0x8000000000000001ull,
                       0xFFFFFFFFFFFFFFFEull, 0xFFFFFFFFFFFFFFFFull, 0xFFFFFFFFull, 0x100000000ull};
  size_t ne = sizeof edges / sizeof edges[0];
  long wide_cases = 0;
  for (size_t i = 0; i < ne; i++)
    for (size_t j = 0; j < ne; j++)
      for (size_t k = 0; k < ne; k++) {
        if (edges[i] < edges[k]) wide_cases++;
        check_wide(wide, edges[i], edges[j], edges[k]);
      }
  for (int t = 0; t < 200000; t++) {
    u64 d = next64() >> (next64() % 64);
    if (d == 0) d = 1;
    u64 hi = next64() % d;
    if (hi < d) wide_cases++;
    check_wide(wide, hi, next64(), d);
  }
  printf("divide_wide: %ld cases\n", wide_cases);

  DivFn full = build_division();
  long cases = 0;
  for (size_t i = 0; i < ne; i++)
    for (size_t j = 0; j < ne; j++)
      for (size_t k = 0; k < ne; k++)
        for (size_t l = 0; l < ne; l++) {
          unsigned __int128 n = ((unsigned __int128)edges[i] << 64) | edges[j];
          unsigned __int128 d = ((unsigned __int128)edges[k] << 64) | edges[l];
          if (d) cases++;
          check_division(full, n, d);
        }
  for (int t = 0; t < 300000; t++) {
    unsigned __int128 n = ((unsigned __int128)next64() << 64) | next64();
    unsigned __int128 d = ((unsigned __int128)next64() << 64) | next64();
    int shift_n = (int)(next64() % 128), shift_d = (int)(next64() % 128);
    n >>= shift_n;
    d >>= shift_d;
    if (d) cases++;
    check_division(full, n, d);
  }
  printf("divide_naturals: %ld cases\n", cases);
}

typedef void (*CopyFn)(void *dst, const void *src, size_t n);
typedef void (*FillFn)(void *dst, size_t byte, size_t n);
typedef u64 (*CompareFn)(const void *a, const void *b, size_t n);

typedef struct { CopyFn copy; FillFn fill; CompareFn compare; size_t copy_bytes, fill_bytes, compare_bytes; } Routines;

static Routines build_routines(bool a64) {
  Routines r;
  A64 = a64;
  Assembler *a = fresh();
  copy_routine(a);
  r.copy_bytes = a->out.len;
  r.copy = (CopyFn)install(a);
  a = fresh();
  fill_routine(a);
  r.fill_bytes = a->out.len;
  r.fill = (FillFn)install(a);
  a = fresh();
  u32 body = asm_new_label(a);
  glue_call(a, body);
  size_t glue = a->out.len;
  asm_bind(a, body);
  compare_routine(a);
  r.compare_bytes = a->out.len - glue;
  r.compare = (CompareFn)install(a);
  return r;
}

static int sign(int x) { return x < 0 ? -1 : x > 0; }

static void routines(const char *name, Routines r) {
  enum { SIZE = 3 * 8192 };
  static unsigned char buf[SIZE], ref[SIZE], src[SIZE];
  long cases = 0;
  for (int t = 0; t < 60000; t++) {
    size_t n = (t % 3 == 0) ? next64() % 8000 : next64() % 300;
    size_t so = next64() % 8192, d_o = next64() % 8192;
    if (t % 4 == 0) d_o = so + (next64() % 80) - 40;  // overlapping, both ways
    if (d_o > 8192) d_o = 8192;
    for (size_t i = 0; i < SIZE; i++) buf[i] = (unsigned char)next64();
    memcpy(ref, buf, SIZE);
    memmove(ref + 4096 + d_o, ref + 4096 + so, n);
    r.copy(buf + 4096 + d_o, buf + 4096 + so, n);
    CHECK(memcmp(buf, ref, SIZE) == 0, "%s copy n=%zu src+%zu dst+%zu", name, n, so, d_o);
    cases++;

    unsigned char byte = (unsigned char)next64();
    memset(ref + 4096 + d_o, byte, n);
    r.fill(buf + 4096 + d_o, byte, n);
    CHECK(memcmp(buf, ref, SIZE) == 0, "%s fill n=%zu dst+%zu", name, n, d_o);
    cases++;

    for (size_t i = 0; i < n; i++) src[i] = buf[4096 + d_o + i];
    if (n && next64() % 2) src[next64() % n] ^= (unsigned char)(1 + next64() % 255);
    u64 got = r.compare(buf + 4096 + d_o, src, n);
    int want = sign(memcmp(buf + 4096 + d_o, src, n));
    CHECK((int64_t)got == want, "%s compare n=%zu: got %lld want %d", name, n, (long long)got, want);
    cases++;
  }
  printf("%s routines: %ld cases; code bytes copy %zu fill %zu compare %zu\n", name, cases, r.copy_bytes,
         r.fill_bytes, r.compare_bytes);
}

static u64 now_ns(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW); }

static void timing(const char *name, Routines r) {
  static unsigned char x[1 << 17], y[1 << 17];
  memset(x, 7, sizeof x);
  memset(y, 7, sizeof y);
  size_t sizes[] = {64, 4096, 65536};
  for (int s = 0; s < 3; s++) {
    size_t n = sizes[s];
    int reps = (int)(200000000 / (n + 64));
    u64 t0 = now_ns();
    for (int i = 0; i < reps; i++) r.copy(x + 1, y + 3, n);
    u64 t1 = now_ns();
    for (int i = 0; i < reps; i++) r.fill(x + 1, 9, n);
    u64 t2 = now_ns();
    memset(x, 7, sizeof x);
    u64 sum = 0;
    for (int i = 0; i < reps; i++) sum += r.compare(x + 1, y + 3, n);
    u64 t3 = now_ns();
    printf("%s timing n=%zu: copy %.2f fill %.2f compare %.2f ns/call (sum %llu)\n", name, n,
           (double)(t1 - t0) / reps, (double)(t2 - t1) / reps, (double)(t3 - t2) / reps, (unsigned long long)sum);
  }
}

typedef u64 (*FrameFn)(u64 first, u64 second);

static void frame(void) {
  Assembler *a = fresh();
  u32 callee = asm_new_label(a), leaf = asm_new_label(a);
  // The caller, which C calls with x0 (rdi) and x1 (rsi): it puts them on the stack as the 7th and
  // 8th words, and calls the callee.
  lower_open_frame(&a->out);
  e_lea(a, Rsp, at(Rsp, -16));
  e_store(a, Bits64, at(Rsp, 0), Rdi);
  e_store(a, Bits64, at(Rsp, 8), Rsi);
  e_mov(a, Rdi, simm(0));
  e_mov(a, Rsi, simm(0));
  call(a, callee);
  put(&a->out, mov_reg(X, 0, 6));
  lower_close_frame(&a->out);
  e_ret(a);
  // The callee: a frame of 32 bytes, as prologue.rt lowers the stack, a call, and the leave of results.rt.
  asm_bind(a, callee);
  lower_open_frame(&a->out);
  e_lea(a, Rax, at(Rbp, -32));
  e_mov(a, Rsp, sreg(Rax));
  e_mov(a, Rax, smem(at(Rbp, 16)));
  e_alu(a, AluAdd, Rax, smem(at(Rbp, 24)));
  e_store(a, Bits64, at(Rbp, -8), Rax);
  call(a, leaf);
  e_mov(a, Rax, smem(at(Rbp, -8)));
  e_alu(a, AluAdd, Rax, sreg(Rcx));
  lower_close_frame(&a->out);
  e_ret(a);
  asm_bind(a, leaf);
  e_mov(a, Rcx, simm(7));
  e_ret(a);
  FrameFn f = (FrameFn)install(a);
  long cases = 0;
  for (int t = 0; t < 1000; t++) {
    u64 x = next64(), y = next64();
    u64 got = f(x, y);
    CHECK(got == x + y + 7, "frame %llx %llx: %llx", (unsigned long long)x, (unsigned long long)y,
          (unsigned long long)got);
    cases++;
  }
  printf("frame: %ld calls\n", cases);
}

typedef u64 (*AtomicFn)(void *at, u64 value);

static void atomics(void) {
  Assembler *a = fresh();
  lower_store_release(&a->out, Bits32, at(Rdi, 4), Rsi);
  lower_fence(&a->out);
  lower_load_acquire(&a->out, Rax, Bits16, at(Rdi, 4));
  lower_load_acquire(&a->out, Rcx, Bits64, at(Rdi, 0));
  e_alu(a, AluAdd, Rax, sreg(Rcx));
  put(&a->out, mov_reg(X, 0, 6));
  e_ret(a);
  AtomicFn f = (AtomicFn)install(a);
  for (int t = 0; t < 1000; t++) {
    u64 cell[2] = {next64(), next64()};
    u64 v = next64();
    u64 before = cell[0];
    u64 got = f(cell, v);
    u64 low = (before & 0xFFFFFFFFull) | ((v & 0xFFFFFFFFull) << 32);
    CHECK(cell[0] == low && got == (v & 0xFFFF) + low, "atomics");
  }
  printf("atomics: 1000 calls\n");
}

int main(int argc, char **argv) {
  if (argc > 1 && strcmp(argv[1], "words") == 0) {
    new_words();
    return 0;
  }
  jit_base = mmap(NULL, JIT_BYTES, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON | MAP_JIT, -1, 0);
  if (jit_base == MAP_FAILED) { perror("mmap"); return 2; }
  frame();
  atomics();
  division();
  Routines a64 = build_routines(true), x86 = build_routines(false);
  routines("a64", a64);
  routines("x86-shaped", x86);
  if (argc > 1 && strcmp(argv[1], "time") == 0) {
    timing("a64", a64);
    timing("x86-shaped", x86);
  }
  printf("%s: %d failures\n", failures ? "FAIL" : "PASS", failures);
  return failures != 0;
}
