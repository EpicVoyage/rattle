// C reference for the Rattle crate compiler/backend/arm64/encode (P3.2 + P3.3).
//
// Each function here has a twin of the same name in the crate. A C name `imm_x` is `imm::x` there; the
// others keep their names (they are unique across data.rt, branch.rt, memory.rt and float.rt).
//
// Rattle checks nothing at run time and its operators need a proof: no overflow in + - *, a shift amount
// below the width, a cast that fits. The macros below assert exactly those obligations, so a test run
// with them on shows that the Rattle translation meets them on every input the tests reach. Where the
// crate wraps on purpose it calls `wrapping_*`, and so does this file.

#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef uint32_t u32;
typedef uint64_t u64;
typedef int64_t i64;

// ---- Obligations

static inline u64 shl64(u64 a, u32 n) { assert(n < 64); return a << n; }
static inline u64 shr64(u64 a, u32 n) { assert(n < 64); return a >> n; }
static inline u32 shl32(u32 a, u32 n) { assert(n < 32); return a << n; }
static inline u32 shr32(u32 a, u32 n) { assert(n < 32); return a >> n; }
static inline u32 as_u32(u64 x) { assert(x <= 0xFFFFFFFFu); return (u32)x; }
static inline i64 as_i64(u64 x) { assert(x <= 0x7FFFFFFFFFFFFFFFu); return (i64)x; }
static inline u64 add64(u64 a, u64 b) { u64 r; assert(!__builtin_add_overflow(a, b, &r)); return r; }
static inline u64 sub64(u64 a, u64 b) { assert(a >= b); return a - b; }
static inline u32 add32(u32 a, u32 b) { u32 r; assert(!__builtin_add_overflow(a, b, &r)); return r; }
static inline u32 sub32(u32 a, u32 b) { assert(a >= b); return a - b; }
static inline u32 mul32(u32 a, u32 b) { u32 r; assert(!__builtin_mul_overflow(a, b, &r)); return r; }
static inline i64 addi(i64 a, i64 b) { i64 r; assert(!__builtin_add_overflow(a, b, &r)); return r; }
static inline i64 subi(i64 a, i64 b) { i64 r; assert(!__builtin_sub_overflow(a, b, &r)); return r; }
static inline u64 wrapping_sub64(u64 a, u64 b) { return a - b; }
static inline u64 cast_unsigned(i64 x) { return (u64)x; }  // i64::cast_unsigned
static inline u32 count_ones(u64 x) { return (u32)__builtin_popcountll(x); }
static inline u32 trailing_zeros(u64 x) { return x == 0 ? 64 : (u32)__builtin_ctzll(x); }
static inline u32 leading_zeros(u64 x) { return x == 0 ? 64 : (u32)__builtin_clzll(x); }
static inline u32 leading_zeros32(u32 x) { return x == 0 ? 32 : (u32)__builtin_clz(x); }
static inline u64 rotate_right64(u64 x, u32 n) { n &= 63; return n == 0 ? x : (x >> n) | (x << (64 - n)); }

typedef struct { bool some; u32 value; } OptU32;
typedef struct { bool some; u64 value; } OptU64;
static const OptU32 NONE32 = {false, 0};
static inline OptU32 some32(u32 v) { OptU32 o = {true, v}; return o; }
static inline OptU64 some64(u64 v) { OptU64 o = {true, v}; return o; }

// =====================================================================================================
// lib.rt: what every format names
// =====================================================================================================

typedef enum { W, X } Size;
typedef enum { Eq, Ne, Hs, Lo, Mi, Pl, Vs, Vc, Hi, Ls, Ge, Lt, Gt, Le, Al, Nv } Cond;
typedef enum { Lsl, Lsr, Asr, Ror } Shift;
typedef enum { Uxtb, Uxth, Uxtw, Uxtx, Sxtb, Sxth, Sxtw, Sxtx } Extend;
typedef enum { FS, FD } Float;  // Float::S, Float::D

#define SP 31u
#define ZR 31u
#define LR 30u
#define FP 29u

// The low `bits` bits of a field; bits < 32.
u32 field(u32 value, u32 bits) { return value & sub32(shl32(1, bits), 1); }

u32 reg(u32 n) { return n & 31; }

u32 sf(Size s) { return s == X ? 0x80000000u : 0; }

u32 size_bits(Size s) { return s == X ? 64 : 32; }

u32 cond_bits(Cond c) {
    switch (c) {
    case Eq: return 0; case Ne: return 1; case Hs: return 2; case Lo: return 3;
    case Mi: return 4; case Pl: return 5; case Vs: return 6; case Vc: return 7;
    case Hi: return 8; case Ls: return 9; case Ge: return 10; case Lt: return 11;
    case Gt: return 12; case Le: return 13; case Al: return 14; default: return 15;
    }
}

// The opposite condition. `Al` and `Nv` both mean always, so they have none.
Cond invert(Cond c) {
    switch (c) {
    case Eq: return Ne; case Ne: return Eq; case Hs: return Lo; case Lo: return Hs;
    case Mi: return Pl; case Pl: return Mi; case Vs: return Vc; case Vc: return Vs;
    case Hi: return Ls; case Ls: return Hi; case Ge: return Lt; case Lt: return Ge;
    case Gt: return Le; case Le: return Gt; case Al: return Nv; default: return Al;
    }
}

u32 shift_bits(Shift s) {
    switch (s) { case Lsl: return 0; case Lsr: return 1; case Asr: return 2; default: return 3; }
}

u32 extend_bits(Extend e) {
    switch (e) {
    case Uxtb: return 0; case Uxth: return 1; case Uxtw: return 2; case Uxtx: return 3;
    case Sxtb: return 4; case Sxth: return 5; case Sxtw: return 6; default: return 7;
    }
}

u32 ftype(Float f) { return f == FD ? 1 : 0; }

// =====================================================================================================
// data.rt: data processing, immediate and register
// =====================================================================================================

typedef enum { Add, Adds, Sub, Subs } Arith;
typedef enum { And, Orr, Eor, Ands } Logic;
typedef enum { Movn, Movz, Movk } Wide;
typedef enum { Sbfm, Bfm, Ubfm } Bitfield;
typedef enum { Udiv, Sdiv, Lslv, Lsrv, Asrv, Rorv } TwoSource;
typedef enum { Rbit, Rev16, Rev32, Rev, Clz, Cls } OneSource;
typedef enum { Madd, Msub, Smaddl, Smsubl, Smulh, Umaddl, Umsubl, Umulh } ThreeSource;
typedef enum { Csel, Csinc, Csinv, Csneg } Select;

// op and S, at bits 30 and 29.
u32 arith_bits(Arith op) {
    switch (op) {
    case Add: return 0;
    case Adds: return 0x20000000;
    case Sub: return 0x40000000;
    case Subs: return 0x60000000;
    }
    return 0;
}

// opc at bits 30 and 29.
u32 logic_bits(Logic op) {
    switch (op) {
    case And: return 0;
    case Orr: return 0x20000000;
    case Eor: return 0x40000000;
    case Ands: return 0x60000000;
    }
    return 0;
}

// `imm` has sh:imm12, as imm::arith gives it.
u32 arith_imm(Size s, Arith op, u32 rd, u32 rn, u32 imm) {
    return sf(s) | arith_bits(op) | 0x11000000 | shl32(field(imm, 13), 10) | shl32(reg(rn), 5) | reg(rd);
}

// `imm` has N:immr:imms, as imm::bitmask gives it.
u32 logic_imm(Size s, Logic op, u32 rd, u32 rn, u32 imm) {
    return sf(s) | logic_bits(op) | 0x12000000 | shl32(field(imm, 13), 10) | shl32(reg(rn), 5) | reg(rd);
}

// `hw` counts 16 bits: 0 or 1 on W, up to 3 on X.
u32 move_wide(Size s, Wide op, u32 rd, u32 hw, u32 imm16) {
    u32 opc;
    switch (op) {
    case Movn: opc = 0; break;
    case Movz: opc = 0x40000000; break;
    default: opc = 0x60000000; break;
    }
    return sf(s) | opc | 0x12800000 | shl32(field(hw, 2), 21) | shl32(field(imm16, 16), 5) | reg(rd);
}

u32 bitfield(Size s, Bitfield op, u32 rd, u32 rn, u32 immr, u32 imms) {
    u32 opc;
    switch (op) {
    case Sbfm: opc = 0; break;
    case Bfm: opc = 0x20000000; break;
    default: opc = 0x40000000; break;
    }
    // N is sf.
    u32 n = s == X ? 0x00400000 : 0;
    return sf(s) | opc | 0x13000000 | n | shl32(field(immr, 6), 16) | shl32(field(imms, 6), 10) | shl32(reg(rn), 5)
           | reg(rd);
}

u32 extr(Size s, u32 rd, u32 rn, u32 rm, u32 lsb) {
    u32 n = s == X ? 0x00400000 : 0;
    return sf(s) | 0x13800000 | n | shl32(reg(rm), 16) | shl32(field(lsb, 6), 10) | shl32(reg(rn), 5) | reg(rd);
}

// The shifts by a constant, below the width.
u32 lsl_imm(Size s, u32 rd, u32 rn, u32 amount) {
    u32 bits = size_bits(s);
    u32 by = field(amount, 6) & sub32(bits, 1);
    return bitfield(s, Ubfm, rd, rn, sub32(bits, by) & sub32(bits, 1), sub32(sub32(bits, 1), by));
}

u32 lsr_imm(Size s, u32 rd, u32 rn, u32 amount) {
    u32 bits = size_bits(s);
    return bitfield(s, Ubfm, rd, rn, field(amount, 6) & sub32(bits, 1), sub32(bits, 1));
}

u32 asr_imm(Size s, u32 rd, u32 rn, u32 amount) {
    u32 bits = size_bits(s);
    return bitfield(s, Sbfm, rd, rn, field(amount, 6) & sub32(bits, 1), sub32(bits, 1));
}

u32 ror_imm(Size s, u32 rd, u32 rn, u32 amount) { return extr(s, rd, rn, rn, amount); }

// `width` bits from `lsb`; 1 ≤ width and lsb + width ≤ the size's bits.
u32 ubfx(Size s, u32 rd, u32 rn, u32 lsb, u32 width) {
    return bitfield(s, Ubfm, rd, rn, lsb, sub32(add32(lsb, width), 1));
}

u32 sbfx(Size s, u32 rd, u32 rn, u32 lsb, u32 width) {
    return bitfield(s, Sbfm, rd, rn, lsb, sub32(add32(lsb, width), 1));
}

// The low `width` bits of rn into rd at `lsb`.
u32 bfi(Size s, u32 rd, u32 rn, u32 lsb, u32 width) {
    u32 bits = size_bits(s);
    u32 at = field(lsb, 6) & sub32(bits, 1);
    return bitfield(s, Bfm, rd, rn, sub32(bits, at) & sub32(bits, 1), sub32(width, 1));
}

// `offset` is the 21-bit field from imm::adr, or the page count from imm::adrp.
static u32 pc_relative(u32 op, u32 rd, u32 offset) {
    u32 low = field(offset, 2);
    u32 high = field(shr32(offset, 2), 19);
    return op | shl32(low, 29) | shl32(high, 5) | reg(rd);
}

u32 adr(u32 rd, u32 offset) { return pc_relative(0x10000000, rd, offset); }

u32 adrp(u32 rd, u32 pages) { return pc_relative(0x90000000, rd, pages); }

// `invert` gives BIC, ORN, EON and BICS. ROR is a shift that the logical forms have and the others lack.
u32 logic_reg(Size s, Logic op, bool inverted, u32 rd, u32 rn, u32 rm, Shift shift, u32 amount) {
    u32 n = inverted ? 0x00200000 : 0;
    return sf(s) | logic_bits(op) | 0x0A000000 | shl32(shift_bits(shift), 22) | n | shl32(reg(rm), 16)
           | shl32(field(amount, 6), 10) | shl32(reg(rn), 5) | reg(rd);
}

u32 arith_reg(Size s, Arith op, u32 rd, u32 rn, u32 rm, Shift shift, u32 amount) {
    return sf(s) | arith_bits(op) | 0x0B000000 | shl32(shift_bits(shift), 22) | shl32(reg(rm), 16)
           | shl32(field(amount, 6), 10) | shl32(reg(rn), 5) | reg(rd);
}

// `amount` is 0 to 4. Here 31 is sp in rd (but for Adds and Subs) and rn.
u32 arith_ext(Size s, Arith op, u32 rd, u32 rn, u32 rm, Extend ext, u32 amount) {
    return sf(s) | arith_bits(op) | 0x0B200000 | shl32(reg(rm), 16) | shl32(extend_bits(ext), 13)
           | shl32(field(amount, 3), 10) | shl32(reg(rn), 5) | reg(rd);
}

// ADC, ADCS, SBC and SBCS, named by the Arith of the same shape.
u32 carry(Size s, Arith op, u32 rd, u32 rn, u32 rm) {
    return sf(s) | arith_bits(op) | 0x1A000000 | shl32(reg(rm), 16) | shl32(reg(rn), 5) | reg(rd);
}

u32 two_source(Size s, TwoSource op, u32 rd, u32 rn, u32 rm) {
    u32 opcode;
    switch (op) {
    case Udiv: opcode = 2; break;
    case Sdiv: opcode = 3; break;
    case Lslv: opcode = 8; break;
    case Lsrv: opcode = 9; break;
    case Asrv: opcode = 10; break;
    default: opcode = 11; break;
    }
    return sf(s) | 0x1AC00000 | shl32(reg(rm), 16) | shl32(opcode, 10) | shl32(reg(rn), 5) | reg(rd);
}

// Rev32 is only on X; on W, Rev reverses the 4 bytes.
u32 one_source(Size s, OneSource op, u32 rd, u32 rn) {
    u32 opcode;
    switch (op) {
    case Rbit: opcode = 0; break;
    case Rev16: opcode = 1; break;
    case Rev32: opcode = 2; break;
    case Rev: opcode = s == X ? 3 : 2; break;
    case Clz: opcode = 4; break;
    default: opcode = 5; break;
    }
    return sf(s) | 0x5AC00000 | shl32(opcode, 10) | shl32(reg(rn), 5) | reg(rd);
}

// The long and high forms are always X. Smulh and Umulh take ra = 31.
u32 three_source(Size s, ThreeSource op, u32 rd, u32 rn, u32 rm, u32 ra) {
    u32 bits;
    switch (op) {
    case Madd: bits = sf(s); break;
    case Msub: bits = sf(s) | 0x8000; break;
    case Smaddl: bits = 0x80200000; break;
    case Smsubl: bits = 0x80208000; break;
    case Smulh: bits = 0x80400000; break;
    case Umaddl: bits = 0x80A00000; break;
    case Umsubl: bits = 0x80A08000; break;
    default: bits = 0x80C00000; break;
    }
    return bits | 0x1B000000 | shl32(reg(rm), 16) | shl32(reg(ra), 10) | shl32(reg(rn), 5) | reg(rd);
}

u32 mul(Size s, u32 rd, u32 rn, u32 rm) { return three_source(s, Madd, rd, rn, rm, ZR); }

u32 select_(Size s, Select op, u32 rd, u32 rn, u32 rm, Cond cond) {
    u32 bits;
    switch (op) {
    case Csel: bits = 0; break;
    case Csinc: bits = 0x400; break;
    case Csinv: bits = 0x40000000; break;
    default: bits = 0x40000400; break;
    }
    return sf(s) | bits | 0x1A800000 | shl32(reg(rm), 16) | shl32(cond_bits(cond), 12) | shl32(reg(rn), 5) | reg(rd);
}

// 1 where `cond` holds, else 0; `cond` is not Al or Nv.
u32 cset(Size s, u32 rd, Cond cond) { return select_(s, Csinc, rd, ZR, ZR, invert(cond)); }

// All ones where `cond` holds, else 0.
u32 csetm(Size s, u32 rd, Cond cond) { return select_(s, Csinv, rd, ZR, ZR, invert(cond)); }

// CCMP, or CCMN where `negated`. `second` is rm, or a 5-bit constant where `constant`.
u32 cond_compare(Size s, bool negated, u32 rn, u32 second, bool constant, u32 nzcv, Cond cond) {
    u32 op = negated ? 0x3A400000 : 0x7A400000;
    u32 form = constant ? 0x800 : 0;
    return sf(s) | op | form | shl32(field(second, 5), 16) | shl32(cond_bits(cond), 12) | shl32(reg(rn), 5)
           | field(nzcv, 4);
}

// mov between general registers; neither is sp.
u32 mov_reg(Size s, u32 rd, u32 rm) { return logic_reg(s, Orr, false, rd, ZR, rm, Lsl, 0); }

// mov to or from sp.
u32 mov_sp(Size s, u32 rd, u32 rn) { return arith_imm(s, Add, rd, rn, 0); }

u32 cmp_reg(Size s, u32 rn, u32 rm) { return arith_reg(s, Subs, ZR, rn, rm, Lsl, 0); }

// =====================================================================================================
// branch.rt: branches, exceptions and system instructions
// =====================================================================================================

typedef enum { Br, Blr, Ret } Jump;
typedef enum { Svc, Hvc, Brk, Hlt } Trap;
typedef enum { Dsb, Dmb, Isb } Barrier;

// Options of a barrier.
#define ISHLD 0x9u
#define ISHST 0xAu
#define ISH 0xBu
#define SY 0xFu

// System registers as o0:op1:CRn:CRm:op2, 15 bits.
#define NZCV 0x5A10u
#define FPCR 0x5A20u
#define FPSR 0x5A21u
#define TPIDR_EL0 0x5E82u
#define CNTVCT_EL0 0x5F02u

// `offset` is the 26-bit field from imm::branch26.
u32 branch(bool link, u32 offset) { return (link ? 0x94000000 : 0x14000000) | field(offset, 26); }

// `offset` is the 19-bit field from imm::branch19.
u32 branch_cond(Cond cond, u32 offset) { return 0x54000000 | shl32(field(offset, 19), 5) | cond_bits(cond); }

// CBZ, or CBNZ where `nonzero`.
u32 compare_branch(Size s, bool nonzero, u32 rt, u32 offset) {
    u32 op = nonzero ? 0x35000000 : 0x34000000;
    return sf(s) | op | shl32(field(offset, 19), 5) | reg(rt);
}

// TBZ, or TBNZ where `nonzero`. `bit` is 0 to 63, and `offset` the 14-bit field from imm::branch14.
u32 test_branch(bool nonzero, u32 rt, u32 bit, u32 offset) {
    u32 op = nonzero ? 0x37000000 : 0x36000000;
    u32 b = field(bit, 6);
    return op | shl32(shr32(b, 5), 31) | shl32(field(b, 5), 19) | shl32(field(offset, 14), 5) | reg(rt);
}

u32 branch_reg(Jump op, u32 rn) {
    u32 bits;
    switch (op) {
    case Br: bits = 0xD61F0000; break;
    case Blr: bits = 0xD63F0000; break;
    default: bits = 0xD65F0000; break;
    }
    return bits | shl32(reg(rn), 5);
}

u32 ret(void) { return branch_reg(Ret, LR); }

u32 exception(Trap op, u32 imm16) {
    u32 bits;
    switch (op) {
    case Svc: bits = 0xD4000001; break;
    case Hvc: bits = 0xD4000002; break;
    case Brk: bits = 0xD4200000; break;
    default: bits = 0xD4400000; break;
    }
    return bits | shl32(field(imm16, 16), 5);
}

// Permanently undefined: the word is its constant.
u32 udf(u32 imm16) { return field(imm16, 16); }

// NOP is 0, YIELD 1.
u32 hint(u32 n) { return 0xD503201F | shl32(field(n, 7), 5); }

u32 nop(void) { return hint(0); }

u32 barrier(Barrier op, u32 option) {
    u32 bits;
    switch (op) {
    case Dsb: bits = 0xD503309F; break;
    case Dmb: bits = 0xD50330BF; break;
    default: bits = 0xD50330DF; break;
    }
    return bits | shl32(field(option, 4), 8);
}

// MRS.
u32 system_read(u32 rt, u32 sysreg) { return 0xD5300000 | shl32(field(sysreg, 15), 5) | reg(rt); }

// MSR.
u32 system_write(u32 sysreg, u32 rt) { return 0xD5100000 | shl32(field(sysreg, 15), 5) | reg(rt); }

// =====================================================================================================
// memory.rt: loads and stores
// =====================================================================================================

// What an access does with the register. The vector forms name b, h, s, d or q registers.
typedef enum { Store, Load, LoadSigned64, LoadSigned32, StoreVector, LoadVector } Access;
// How many bytes it moves. Sixteen is only for the vector forms.
typedef enum { One, Two, Four, Eight, Sixteen } Bytes;
// How a register offset is extended. Lsl reads the whole of an X register.
typedef enum { IndexUxtw, IndexLsl, IndexSxtw, IndexSxtx } Index;
typedef enum { PairOffset, PairPre, PairPost } PairIndex;
typedef enum { LitW, LitX, LitSw, LitS, LitD, LitQ } Literal;
typedef enum { AtomAdd, AtomClr, AtomEor, AtomSet, AtomSmax, AtomSmin, AtomUmax, AtomUmin, AtomSwp } Atomic;

// log2 of the bytes, by which a scaled offset counts.
u32 scale(Bytes b) {
    switch (b) { case One: return 0; case Two: return 1; case Four: return 2; case Eight: return 3; default: return 4; }
}

// size, V and opc at bits 31-30, 26 and 23-22.
u32 access_bits(Access op, Bytes b) {
    u32 size = b == Sixteen ? 0 : scale(b);
    u32 v = 0;
    u32 opc;
    switch (op) {
    case Store: opc = 0; break;
    case Load: opc = 1; break;
    case LoadSigned64: opc = 2; break;
    case LoadSigned32: opc = 3; break;
    case StoreVector: v = 1; opc = b == Sixteen ? 2 : 0; break;
    default: v = 1; opc = b == Sixteen ? 3 : 1; break;
    }
    return shl32(size, 30) | shl32(v, 26) | shl32(opc, 22);
}

// `imm12` counts the access's bytes, as imm::offset_form gives it.
u32 load_store_scaled(Access op, Bytes b, u32 rt, u32 rn, u32 imm12) {
    return access_bits(op, b) | 0x39000000 | shl32(field(imm12, 12), 10) | shl32(reg(rn), 5) | reg(rt);
}

static u32 nine(Access op, Bytes b, u32 form, u32 rt, u32 rn, u32 imm9) {
    return access_bits(op, b) | 0x38000000 | form | shl32(field(imm9, 9), 12) | shl32(reg(rn), 5) | reg(rt);
}

// LDUR and STUR: `imm9` is a signed count of bytes.
u32 load_store_unscaled(Access op, Bytes b, u32 rt, u32 rn, u32 imm9) { return nine(op, b, 0, rt, rn, imm9); }

// Writes rn + imm9 back to rn after the access.
u32 load_store_post(Access op, Bytes b, u32 rt, u32 rn, u32 imm9) { return nine(op, b, 0x400, rt, rn, imm9); }

// Writes rn + imm9 back to rn before the access.
u32 load_store_pre(Access op, Bytes b, u32 rt, u32 rn, u32 imm9) { return nine(op, b, 0xC00, rt, rn, imm9); }

u32 index_bits(Index index) {
    switch (index) {
    case IndexUxtw: return 2;
    case IndexLsl: return 3;
    case IndexSxtw: return 6;
    default: return 7;
    }
}

// At rn + rm, rm extended and, where `scaled`, multiplied by the access's bytes.
u32 load_store_reg(Access op, Bytes b, u32 rt, u32 rn, u32 rm, Index index, bool scaled) {
    u32 s = scaled ? 0x1000 : 0;
    return access_bits(op, b) | 0x38200800 | shl32(reg(rm), 16) | shl32(index_bits(index), 13) | s | shl32(reg(rn), 5)
           | reg(rt);
}

// `offset` is the 19-bit field from imm::branch19.
u32 load_literal(Literal kind, u32 rt, u32 offset) {
    u32 bits;
    switch (kind) {
    case LitW: bits = 0x18000000; break;
    case LitX: bits = 0x58000000; break;
    case LitSw: bits = 0x98000000; break;
    case LitS: bits = 0x1C000000; break;
    case LitD: bits = 0x5C000000; break;
    default: bits = 0x9C000000; break;
    }
    return bits | shl32(field(offset, 19), 5) | reg(rt);
}

// LDP, STP and LDPSW. Four and Eight bytes for general registers, and Sixteen too for vector ones.
// `imm7` counts the bytes of one register, as imm::pair gives it.
u32 pair(Access op, Bytes b, PairIndex index, u32 rt, u32 rt2, u32 rn, u32 imm7) {
    u32 opc;
    u32 v = 0;
    u32 load = 0;
    switch (op) {
    case Store: opc = b == Eight ? 2 : 0; break;
    case Load: opc = b == Eight ? 2 : 0; load = 1; break;
    case LoadSigned64:
    case LoadSigned32: opc = 1; load = 1; break;
    case StoreVector: opc = sub32(scale(b), 2); v = 1; break;
    default: opc = sub32(scale(b), 2); v = 1; load = 1; break;
    }
    u32 form;
    switch (index) {
    case PairOffset: form = 0x01000000; break;
    case PairPre: form = 0x01800000; break;
    default: form = 0x00800000; break;
    }
    return shl32(field(opc, 2), 30) | 0x28000000 | shl32(v, 26) | form | shl32(load, 22) | shl32(field(imm7, 7), 15)
           | shl32(reg(rt2), 10) | shl32(reg(rn), 5) | reg(rt);
}

// The exclusive and ordered forms take One to Eight bytes.
static u32 ordered(Bytes b, u32 bits, u32 rs, u32 rt, u32 rn) {
    return shl32(scale(b), 30) | bits | shl32(reg(rs), 16) | 0x7C00 | shl32(reg(rn), 5) | reg(rt);
}

// LDAR.
u32 load_acquire(Bytes b, u32 rt, u32 rn) { return ordered(b, 0x08C08000, ZR, rt, rn); }

// STLR.
u32 store_release(Bytes b, u32 rt, u32 rn) { return ordered(b, 0x08808000, ZR, rt, rn); }

// LDXR, or LDAXR where `acquire`.
u32 load_exclusive(Bytes b, bool acquire, u32 rt, u32 rn) {
    return ordered(b, acquire ? 0x08408000 : 0x08400000, ZR, rt, rn);
}

// STXR, or STLXR where `release`; rs gets 0 on success.
u32 store_exclusive(Bytes b, bool release, u32 rs, u32 rt, u32 rn) {
    return ordered(b, release ? 0x08008000 : 0x08000000, rs, rt, rn);
}

// CAS, CASA, CASL and CASAL: compares [rn] with rs, stores rt if equal, and leaves the old value in rs.
u32 compare_swap(Bytes b, bool acquire, bool release, u32 rs, u32 rt, u32 rn) {
    u32 a = acquire ? 0x00400000 : 0;
    u32 r = release ? 0x8000 : 0;
    return ordered(b, 0x08A00000 | a | r, rs, rt, rn);
}

// The LSE memory operations: [rn] op= rs, the old value to rt.
u32 atomic(Atomic op, Bytes b, bool acquire, bool release, u32 rs, u32 rt, u32 rn) {
    u32 bits;
    switch (op) {
    case AtomAdd: bits = 0; break;
    case AtomClr: bits = 0x1000; break;
    case AtomEor: bits = 0x2000; break;
    case AtomSet: bits = 0x3000; break;
    case AtomSmax: bits = 0x4000; break;
    case AtomSmin: bits = 0x5000; break;
    case AtomUmax: bits = 0x6000; break;
    case AtomUmin: bits = 0x7000; break;
    default: bits = 0x8000; break;
    }
    u32 a = acquire ? 0x00800000 : 0;
    u32 r = release ? 0x00400000 : 0;
    return shl32(scale(b), 30) | 0x38200000 | a | r | shl32(reg(rs), 16) | bits | shl32(reg(rn), 5) | reg(rt);
}

// =====================================================================================================
// float.rt: scalar floats and the few vector forms the backend uses
// =====================================================================================================

typedef enum { FMul, FDiv, FAdd, FSub, FMax, FMin, FMaxNm, FMinNm, FNmul } FloatTwo;
typedef enum { FMov, FAbs, FNeg, FSqrt, FToS, FToD, FRoundN, FRoundP, FRoundM, FRoundZ, FRoundA, FRoundX, FRoundI } FloatOne;
typedef enum { FMadd, FMsub, FNmadd, FNmsub } FloatThree;
typedef enum { Scvtf, Ucvtf, Fcvtzs, Fcvtzu, Fcvtns, Fcvtas, Fcvtms, Fcvtps, ToGeneral, FromGeneral } Convert;

u32 float_two(Float f, FloatTwo op, u32 rd, u32 rn, u32 rm) {
    u32 opcode;
    switch (op) {
    case FMul: opcode = 0; break;
    case FDiv: opcode = 1; break;
    case FAdd: opcode = 2; break;
    case FSub: opcode = 3; break;
    case FMax: opcode = 4; break;
    case FMin: opcode = 5; break;
    case FMaxNm: opcode = 6; break;
    case FMinNm: opcode = 7; break;
    default: opcode = 8; break;
    }
    return 0x1E200800 | shl32(ftype(f), 22) | shl32(reg(rm), 16) | shl32(opcode, 12) | shl32(reg(rn), 5) | reg(rd);
}

u32 float_one(Float f, FloatOne op, u32 rd, u32 rn) {
    u32 opcode;
    switch (op) {
    case FMov: opcode = 0; break;
    case FAbs: opcode = 1; break;
    case FNeg: opcode = 2; break;
    case FSqrt: opcode = 3; break;
    case FToS: opcode = 4; break;
    case FToD: opcode = 5; break;
    case FRoundN: opcode = 8; break;
    case FRoundP: opcode = 9; break;
    case FRoundM: opcode = 10; break;
    case FRoundZ: opcode = 11; break;
    case FRoundA: opcode = 12; break;
    case FRoundX: opcode = 14; break;
    default: opcode = 15; break;
    }
    return 0x1E204000 | shl32(ftype(f), 22) | shl32(opcode, 15) | shl32(reg(rn), 5) | reg(rd);
}

// FCMP, or FCMPE where `signaling`; with 0.0 where `zero`, and then rm is 0.
u32 float_compare(Float f, bool signaling, u32 rn, u32 rm, bool zero) {
    u32 e = signaling ? 0x10 : 0;
    u32 z = zero ? 0x8 : 0;
    u32 m = zero ? 0 : reg(rm);
    return 0x1E202000 | shl32(ftype(f), 22) | shl32(m, 16) | shl32(reg(rn), 5) | e | z;
}

u32 float_select(Float f, u32 rd, u32 rn, u32 rm, Cond cond) {
    return 0x1E200C00 | shl32(ftype(f), 22) | shl32(reg(rm), 16) | shl32(cond_bits(cond), 12) | shl32(reg(rn), 5)
           | reg(rd);
}

u32 float_three(Float f, FloatThree op, u32 rd, u32 rn, u32 rm, u32 ra) {
    u32 bits;
    switch (op) {
    case FMadd: bits = 0; break;
    case FMsub: bits = 0x8000; break;
    case FNmadd: bits = 0x00200000; break;
    default: bits = 0x00208000; break;
    }
    return 0x1F000000 | shl32(ftype(f), 22) | bits | shl32(reg(rm), 16) | shl32(reg(ra), 10) | shl32(reg(rn), 5)
           | reg(rd);
}

// `imm8` is from imm::float8.
u32 float_imm(Float f, u32 rd, u32 imm8) {
    return 0x1E201000 | shl32(ftype(f), 22) | shl32(field(imm8, 8), 13) | reg(rd);
}

// Between a general register of size `s` and a float. ToGeneral and FromGeneral are FMOV of the bits,
// and need W with S or X with D.
u32 convert(Size s, Float f, Convert op, u32 rd, u32 rn) {
    u32 bits;
    switch (op) {
    case Scvtf: bits = 0x20000; break;
    case Ucvtf: bits = 0x30000; break;
    case Fcvtzs: bits = 0x180000; break;
    case Fcvtzu: bits = 0x190000; break;
    case Fcvtns: bits = 0; break;
    case Fcvtas: bits = 0x40000; break;
    case Fcvtms: bits = 0x100000; break;
    case Fcvtps: bits = 0x80000; break;
    case ToGeneral: bits = 0x60000; break;
    default: bits = 0x70000; break;
    }
    return sf(s) | 0x1E200000 | shl32(ftype(f), 22) | bits | shl32(reg(rn), 5) | reg(rd);
}

// FMOV of the high 64 bits of a vector register: to x rd where `to_general`, else from x rn.
u32 move_high(bool to_general, u32 rd, u32 rn) {
    u32 bits = to_general ? 0x9EAE0000 : 0x9EAF0000;
    return bits | shl32(reg(rn), 5) | reg(rd);
}

// CNT of the low 8 bytes.
u32 count_bytes(u32 rd, u32 rn) { return 0x0E205800 | shl32(reg(rn), 5) | reg(rd); }

// ADDV of the low 8 bytes into byte 0.
u32 add_bytes(u32 rd, u32 rn) { return 0x0E31B800 | shl32(reg(rn), 5) | reg(rd); }

// ORR of the 16 bytes; with rm = rn it is MOV.
u32 vector_orr(u32 rd, u32 rn, u32 rm) { return 0x4EA01C00 | shl32(reg(rm), 16) | shl32(reg(rn), 5) | reg(rd); }

u32 vector_eor(u32 rd, u32 rn, u32 rm) { return 0x6E201C00 | shl32(reg(rm), 16) | shl32(reg(rn), 5) | reg(rd); }

// MOVI of 0 to all 16 bytes.
u32 vector_zero(u32 rd) { return 0x6F00E400 | reg(rd); }

// INS of x rn into 64-bit lane `lane` (0 or 1).
u32 insert_d(u32 rd, u32 lane, u32 rn) {
    return 0x4E081C00 | shl32(field(lane, 1), 20) | shl32(reg(rn), 5) | reg(rd);
}

// UMOV of 64-bit lane `lane` to x rd.
u32 extract_d(u32 rd, u32 rn, u32 lane) {
    return 0x4E083C00 | shl32(field(lane, 1), 20) | shl32(reg(rn), 5) | reg(rd);
}

// =====================================================================================================
// imm.rt: immediates and legalization
// =====================================================================================================

// All ones in the low `bits` bits, 1 ≤ bits ≤ 64.
u64 imm_ones(u32 bits) { return bits >= 64 ? ~(u64)0 : sub64(shl64(1, bits), 1); }

// The same for 0 ≤ bits < 64.
u64 imm_low(u32 bits) { return sub64(shl64(1, bits), 1); }

// Rotates the low `e` bits of x right by r, where r < e ≤ 64.
u64 imm_rotate(u64 x, u32 e, u32 r) {
    u64 m = imm_ones(e);
    if (r == 0) return x & m;
    return (shr64(x & m, r) | shl64(x, sub32(e, r))) & m;
}

// The N:immr:imms field of a logical immediate, if `value` has one at that size. On W it is a value
// below 2^32.
OptU32 imm_bitmask(u64 value, Size s) {
    u64 v = value;
    if (s == W) {
        if (shr64(v, 32) != 0) return NONE32;
        v = v | shl64(v, 32);
    }
    if (v == 0 || v == ~(u64)0) return NONE32;
    // The smallest element whose copies make v.
    u32 e = 64;
    while (e > 2) {
        u32 half = e / 2;
        if (rotate_right64(v, half) != v) break;
        e = half;
    }
    u64 elem = v & imm_ones(e);
    u32 count = count_ones(elem);
    u32 r;
    if ((elem & 1) == 0) {
        // One run, not wrapped, from bit t.
        u32 t = trailing_zeros(elem);
        if (shr64(elem, t) != imm_ones(count)) return NONE32;
        // It is the run at 0 rotated right by e - t; t ≥ 1, since bit 0 is clear.
        r = sub32(e, t);
    } else {
        // A run that may wrap: its low part has `start` ones, and the zeros are contiguous.
        u32 start = trailing_zeros(~elem);
        u64 zeros = ~elem & imm_ones(e);
        if (shr64(zeros, start) != imm_ones(sub32(e, count))) return NONE32;
        r = sub32(count, start);
    }
    u32 n = e == 64 ? 1 : 0;
    u32 prefix = ~sub32(shl32(e, 1), 1) & 0x3F;
    u32 imms = prefix | sub32(count, 1);
    return some32(shl32(n, 12) | shl32(r, 6) | imms);
}

// The value of a N:immr:imms field, if it is one at that size, as the processor reads it: immr's bits
// above the element are ignored.
OptU64 imm_bitmask_value(u32 imm, Size s) {
    OptU64 none = {false, 0};
    u32 n = field(shr32(imm, 12), 1);
    u32 immr = field(shr32(imm, 6), 6);
    u32 imms = field(imm, 6);
    if (s == W && n == 1) return none;
    u32 combined = shl32(n, 6) | (~imms & 0x3F);
    if (combined == 0) return none;
    u32 len = sub32(31, leading_zeros32(combined));
    if (len == 0) return none;
    u32 e = shl32(1, len);
    u32 levels = sub32(e, 1);
    u32 count = imms & levels;
    if (count == levels) return none;
    u64 elem = imm_rotate(imm_ones(add32(count, 1)), e, immr & levels);
    u64 v = elem;
    u32 k = e;
    while (k < 64) {
        v = v | shl64(v, k);
        k = mul32(k, 2);
    }
    if (s == W) v = v & imm_ones(32);
    return some64(v);
}

// The sh:imm12 field of an ADD or SUB constant: below 2^12, or a multiple of 2^12 below 2^24.
OptU32 imm_arith(u64 value) {
    if (value < 0x1000) return some32(as_u32(value));
    if ((value & 0xFFF) == 0 && value < 0x1000000) return some32(0x1000 | as_u32(shr64(value, 12)));
    return NONE32;
}

// A constant below 2^24 as two ADD or SUB fields: the high part shifted, then the low.
typedef struct { u32 high; u32 low; } Split;
typedef struct { bool some; Split value; } OptSplit;

OptSplit imm_split_arith(u64 value) {
    OptSplit none = {false, {0, 0}};
    if (value >= 0x1000000) return none;
    OptSplit it = {true, {0x1000 | as_u32(shr64(value, 12)), as_u32(value & 0xFFF)}};
    return it;
}

// One MOVZ, MOVN or MOVK.
typedef struct { Wide op; u32 hw; u32 imm16; } WideMove;
// Up to four, in order.
typedef struct { size_t count; WideMove moves[4]; } Moves;

// The 16 bits of `value` at `hw`.
u32 imm_half(u64 value, u32 hw) { return as_u32(shr64(value, mul32(hw, 16)) & 0xFFFF); }

// The shortest MOVZ or MOVN start, and the MOVKs that follow, that make `value` (below 2^32 on W).
Moves imm_wide_moves(u64 value, Size s) {
    u32 halves = s == X ? 4 : 2;
    u32 zeros = 0;
    u32 ones = 0;
    u32 hw = 0;
    while (hw < halves) {
        u32 h = imm_half(value, hw);
        if (h == 0) zeros = add32(zeros, 1);
        if (h == 0xFFFF) ones = add32(ones, 1);
        hw = add32(hw, 1);
    }
    // MOVN starts from all ones, MOVZ from zeros; skip what the start already has.
    bool inverted = ones > zeros;
    u32 skip = inverted ? 0xFFFF : 0;
    Moves out;
    out.count = 0;
    hw = 0;
    while (hw < halves) {
        u32 h = imm_half(value, hw);
        if (h != skip) {
            if (out.count == 0) {
                WideMove m = {inverted ? Movn : Movz, hw, inverted ? (~h & 0xFFFF) : h};
                out.moves[0] = m;
            } else {
                WideMove m = {Movk, hw, h};
                out.moves[out.count] = m;
            }
            out.count = out.count + 1;
        }
        hw = add32(hw, 1);
    }
    if (out.count == 0) {
        // All zeros or all ones.
        WideMove m = {inverted ? Movn : Movz, 0, 0};
        out.moves[0] = m;
        out.count = 1;
    }
    return out;
}

// No constant takes more words.
#define MAX_MATERIALIZE 4

// Writes the words that put `value` in rd (not 31) at `at`, where MAX_MATERIALIZE words are free, and
// answers the end: one ORR where a bitmask fits and moves would take more, else the moves.
size_t imm_materialize(u32 rd, u64 value, Size s, u32 *out, size_t at) {
    Moves moves = imm_wide_moves(value, s);
    if (moves.count > 1) {
        OptU32 mask = imm_bitmask(value, s);
        if (mask.some) {
            out[at] = logic_imm(s, Orr, rd, ZR, mask.value);
            return at + 1;
        }
    }
    size_t i = 0;
    while (i < moves.count) {
        WideMove m = moves.moves[i];
        out[at + i] = move_wide(s, m.op, rd, m.hw, m.imm16);
        i = i + 1;
    }
    return at + moves.count;
}

// Whether a signed value fits in `bits` bits, 1 ≤ bits ≤ 63.
bool imm_fits_signed(i64 value, u32 bits) {
    i64 limit = as_i64(shl64(1, sub32(bits, 1)));
    return -limit <= value && value < limit;
}

// The low `bits` bits of a signed value, which fits.
u32 imm_signed_field(i64 value, u32 bits) { return as_u32(cast_unsigned(value) & imm_ones(bits)); }

// A byte distance that is a multiple of 4, as a signed count of words in `bits` bits.
static OptU32 words(i64 offset, u32 bits) {
    if ((cast_unsigned(offset) & 3) != 0) return NONE32;
    i64 count = offset / 4;
    if (!imm_fits_signed(count, bits)) return NONE32;
    return some32(imm_signed_field(count, bits));
}

// B and BL: ±128 MiB.
OptU32 imm_branch26(i64 offset) { return words(offset, 26); }

// B.cond, CBZ, CBNZ and LDR literal: ±1 MiB.
OptU32 imm_branch19(i64 offset) { return words(offset, 19); }

// TBZ and TBNZ: ±32 KiB.
OptU32 imm_branch14(i64 offset) { return words(offset, 14); }

// ADR: ±1 MiB, in bytes.
OptU32 imm_adr(i64 offset) {
    if (!imm_fits_signed(offset, 21)) return NONE32;
    return some32(imm_signed_field(offset, 21));
}

// ADRP at `from` to the page of `to`: ±4 GiB, in pages of 4 KiB. Addresses below 2^62.
OptU32 imm_adrp(u64 from, u64 to) {
    i64 here = as_i64(shr64(from, 12));
    i64 there = as_i64(shr64(to, 12));
    i64 pages = subi(there, here);
    if (!imm_fits_signed(pages, 21)) return NONE32;
    return some32(imm_signed_field(pages, 21));
}

// Which load or store form reaches base + offset.
typedef enum { OffScaled, OffUnscaled, OffRegister } OffsetKind;
typedef struct { OffsetKind kind; u32 imm; } Offset;  // Offset::Scaled { imm12 }, Unscaled { imm9 }, Register

// A scaled field where the offset is a multiple of the bytes below 4096 of them, else LDUR's within
// ±256, else neither: the offset goes to a register.
Offset imm_offset_form(i64 offset, Bytes b) {
    u32 sc = scale(b);
    if (offset >= 0) {
        u64 distance = cast_unsigned(offset);
        if ((distance & imm_low(sc)) == 0 && shr64(distance, sc) < 4096) {
            Offset it = {OffScaled, as_u32(shr64(distance, sc))};
            return it;
        }
    }
    if (imm_fits_signed(offset, 9)) {
        Offset it = {OffUnscaled, imm_signed_field(offset, 9)};
        return it;
    }
    Offset it = {OffRegister, 0};
    return it;
}

// The encoded load or store at a form that has one.
OptU32 load_store_offset(Access op, Bytes b, u32 rt, u32 rn, Offset form) {
    switch (form.kind) {
    case OffScaled: return some32(load_store_scaled(op, b, rt, rn, form.imm));
    case OffUnscaled: return some32(load_store_unscaled(op, b, rt, rn, form.imm));
    default: return NONE32;
    }
}

// The imm7 field of a pair at `offset`: a multiple of the bytes of one register within ±64 of them.
OptU32 imm_pair(i64 offset, Bytes b) {
    u32 sc = scale(b);
    if ((cast_unsigned(offset) & imm_low(sc)) != 0) return NONE32;
    // The offset is a multiple, so the quotient is exact.
    i64 count = offset / as_i64(shl64(1, sc));
    if (!imm_fits_signed(count, 7)) return NONE32;
    return some32(imm_signed_field(count, 7));
}

// The imm8 of FMOV (scalar, immediate) for a double's bits: ±(16 to 31)/16 × 2^(-3 to 4).
OptU32 imm_float8(u64 bits) {
    // The low 48 bits of the fraction are 0.
    if ((bits & imm_ones(48)) != 0) return NONE32;
    u32 sign = as_u32(shr64(bits, 63));
    u32 exponent = as_u32(shr64(bits, 52) & 0x7FF);
    u32 fraction = as_u32(shr64(bits, 48) & 0xF);
    // The exponent is 1023 - 3 to 1023 + 4, that is 0x3FC to 0x403.
    if (exponent < 0x3FC || exponent > 0x403) return NONE32;
    // imm8 is sign:b:c:d:fraction, and the exponent NOT(b), then b eight times, then c:d; so b:c:d is
    // (exponent - 0x3FC + 4) mod 8.
    u32 low3 = add32(sub32(exponent, 0x3FC), 4) & 7;
    return some32(shl32(sign, 7) | shl32(low3, 4) | fraction);
}

// The same for a float's bits.
OptU32 imm_float8_single(u32 bits) {
    if ((bits & 0x7FFFF) != 0) return NONE32;
    u32 sign = shr32(bits, 31);
    u32 exponent = shr32(bits, 23) & 0xFF;
    u32 fraction = shr32(bits, 19) & 0xF;
    if (exponent < 0x7C || exponent > 0x83) return NONE32;
    u32 low3 = add32(sub32(exponent, 0x7C), 4) & 7;
    return some32(shl32(sign, 7) | shl32(low3, 4) | fraction);
}
