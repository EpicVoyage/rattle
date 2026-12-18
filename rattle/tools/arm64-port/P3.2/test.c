// Tests of ref.c. Properties run here; words for clang are written to out/*.s with the expected words in
// out/*.expect, and run.sh assembles and diffs them. The JIT runs the constant and load sequences.

#include "ref.c"

#include <libkern/OSCacheControl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

static int failures = 0;
#define CHECK(cond, ...)                                                                                     \
    do {                                                                                                     \
        if (!(cond)) {                                                                                       \
            if (failures < 30) { fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__); fprintf(stderr, __VA_ARGS__); fprintf(stderr, "\n"); } \
            failures++;                                                                                      \
        }                                                                                                    \
    } while (0)

static u64 rng_state = 0x0123456789ABCDEFull;
__attribute__((no_sanitize("unsigned-integer-overflow"))) static u64 next_random(void) {
    u64 z = (rng_state += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

// ---- Files for clang

typedef struct { FILE *s; FILE *expect; int count; } Golden;

static Golden open_golden(const char *name) {
    char path[256];
    Golden g;
    snprintf(path, sizeof path, "out/%s.s", name);
    g.s = fopen(path, "w");
    snprintf(path, sizeof path, "out/%s.expect", name);
    g.expect = fopen(path, "w");
    g.count = 0;
    fprintf(g.s, ".text\n");
    return g;
}

static void emit(Golden *g, u32 word, const char *fmt, ...) __attribute__((format(printf, 3, 4)));
static void emit(Golden *g, u32 word, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    vfprintf(g->s, fmt, ap);
    va_end(ap);
    fprintf(g->s, "\n");
    fprintf(g->expect, "%08x\n", word);
    g->count++;
}

static void close_golden(Golden *g, const char *name) {
    fclose(g->s);
    fclose(g->expect);
    printf("golden %s: %d words\n", name, g->count);
}

// ---- JIT

typedef u64 (*Snippet)(u64, u64);
static u32 *jit;
static const size_t JIT_WORDS = 4096;

static void jit_open(void) {
    jit = mmap(NULL, JIT_WORDS * 4, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON | MAP_JIT, -1, 0);
    if (jit == MAP_FAILED) { perror("mmap MAP_JIT"); exit(2); }
}

static u64 jit_run(const u32 *words, size_t count, u64 a, u64 b) {
    pthread_jit_write_protect_np(0);
    memcpy(jit, words, count * 4);
    pthread_jit_write_protect_np(1);
    sys_icache_invalidate(jit, count * 4);
    return ((Snippet)(void *)jit)(a, b);
}

// =====================================================================================================
// 1. Bitmask immediates
// =====================================================================================================

static int compare_u64(const void *a, const void *b) {
    u64 x = *(const u64 *)a, y = *(const u64 *)b;
    return x < y ? -1 : x > y;
}

static u64 masks_x[8192];
static size_t count_x;
static u64 masks_w[8192];
static size_t count_w;

static bool in_set(const u64 *set, size_t n, u64 v) { return bsearch(&v, set, n, 8, compare_u64) != NULL; }

// The element size that a canonical field names, and whether immr is below it.
static bool canonical(u32 imm) {
    u32 n = (imm >> 12) & 1, immr = (imm >> 6) & 63, imms = imm & 63;
    u32 combined = (n << 6) | (~imms & 63);
    if (combined == 0) return false;
    u32 len = 31 - (u32)__builtin_clz(combined);
    return immr < (1u << len);
}

static void collect(Size s, u64 *set, size_t *count) {
    size_t n = 0;
    for (u32 imm = 0; imm < 8192; imm++) {
        OptU64 v = imm_bitmask_value(imm, s);
        if (v.some) set[n++] = v.value;
    }
    qsort(set, n, 8, compare_u64);
    size_t k = 0;
    for (size_t i = 0; i < n; i++)
        if (k == 0 || set[k - 1] != set[i]) set[k++] = set[i];
    *count = k;
}

static void test_bitmask(void) {
    collect(X, masks_x, &count_x);
    collect(W, masks_w, &count_w);
    printf("bitmask: %zu distinct 64-bit patterns (expect 5334), %zu 32-bit (expect 1302)\n", count_x, count_w);
    CHECK(count_x == 5334, "count_x %zu", count_x);
    CHECK(count_w == 1302, "count_w %zu", count_w);

    // Every field: decode, encode, decode again; a canonical field comes back unchanged.
    int round = 0;
    for (int which = 0; which < 2; which++) {
        Size s = which ? W : X;
        for (u32 imm = 0; imm < 8192; imm++) {
            OptU64 v = imm_bitmask_value(imm, s);
            if (!v.some) continue;
            OptU32 back = imm_bitmask(v.value, s);
            CHECK(back.some, "no encoding for %016llx", (unsigned long long)v.value);
            if (!back.some) continue;
            CHECK(canonical(back.value), "not canonical %04x", back.value);
            OptU64 again = imm_bitmask_value(back.value, s);
            CHECK(again.some && again.value == v.value, "round trip %04x", imm);
            if (canonical(imm)) CHECK(back.value == imm, "canonical %04x became %04x", imm, back.value);
            round++;
        }
    }
    printf("bitmask: %d valid fields round-trip\n", round);

    // Values that are not patterns get none: random, sparse and near-patterns.
    long negatives = 0, positives = 0;
    for (int i = 0; i < 2000000; i++) {
        u64 r = next_random();
        u64 v;
        switch (i % 4) {
        case 0: v = r; break;
        case 1: v = masks_x[r % count_x] ^ (1ull << ((r >> 32) & 63)); break;
        case 2: v = masks_x[r % count_x]; break;
        default: v = r & next_random() & next_random(); break;
        }
        bool want = in_set(masks_x, count_x, v);
        OptU32 got = imm_bitmask(v, X);
        CHECK(got.some == want, "X %016llx want %d", (unsigned long long)v, want);
        if (got.some) {
            OptU64 dec = imm_bitmask_value(got.value, X);
            CHECK(dec.some && dec.value == v, "X decode %016llx", (unsigned long long)v);
            positives++;
        } else negatives++;
        u64 w = v & 0xFFFFFFFF;
        bool want_w = in_set(masks_w, count_w, w);
        OptU32 got_w = imm_bitmask(w, W);
        CHECK(got_w.some == want_w, "W %08llx", (unsigned long long)w);
        if (v >> 32) CHECK(!imm_bitmask(v, W).some, "W accepts high bits %016llx", (unsigned long long)v);
    }
    printf("bitmask: 2e6 probe values agree with the set (%ld in it, %ld not)\n", positives, negatives);

    // clang: every pattern as AND (X) and ORR (W).
    Golden g = open_golden("bitmask");
    for (size_t i = 0; i < count_x; i++) {
        OptU32 f = imm_bitmask(masks_x[i], X);
        emit(&g, logic_imm(X, And, 0, 1, f.value), "and x0, x1, #0x%llx", (unsigned long long)masks_x[i]);
    }
    for (size_t i = 0; i < count_w; i++) {
        OptU32 f = imm_bitmask(masks_w[i], W);
        emit(&g, logic_imm(W, Orr, 2, 3, f.value), "orr w2, w3, #0x%llx", (unsigned long long)masks_w[i]);
    }
    close_golden(&g, "bitmask");
}

// =====================================================================================================
// 2. Constants through MOVZ, MOVN, MOVK and ORR
// =====================================================================================================

static u64 interesting(u64 r) {
    switch (r % 8) {
    case 0: return next_random();
    case 1: {
        // Halves from {0, ffff, random}.
        u64 v = 0;
        for (int h = 0; h < 4; h++) {
            u64 pick = next_random() % 3;
            u64 half = pick == 0 ? 0 : pick == 1 ? 0xFFFF : (next_random() & 0xFFFF);
            v |= half << (16 * h);
        }
        return v;
    }
    case 2: return masks_x[next_random() % count_x];
    case 3: return next_random() & 0xFFFF;
    case 4: return (u64)(-(i64)(next_random() & 0xFFFFF));
    case 5: return 1ull << (next_random() & 63);
    case 6: return ~(1ull << (next_random() & 63));
    default: return next_random() & 0xFFFFFFFF;
    }
}

static size_t expected_length(u64 v, Size s) {
    int halves = s == X ? 4 : 2, zeros = 0, ones = 0;
    for (int h = 0; h < halves; h++) {
        u64 half = (v >> (16 * h)) & 0xFFFF;
        zeros += half == 0;
        ones += half == 0xFFFF;
    }
    int best = halves - (zeros > ones ? zeros : ones);
    if (best < 1) best = 1;
    if (best > 1 && imm_bitmask(v, s).some) best = 1;
    return (size_t)best;
}

// The same model of MOVZ, MOVN, MOVK and ORR as the stage0 app's `run`, to check that model here.
static bool model_run(const u32 *words, size_t count, u64 *out) {
    u64 x = 0;
    for (size_t i = 0; i < count; i++) {
        u32 w = words[i];
        bool wide = (w >> 31) == 1;
        u32 opc = (w >> 29) & 3;
        if ((w & 0x1F800000) == 0x12800000) {
            u32 shift = ((w >> 21) & 3) * 16;
            u64 imm16 = (w >> 5) & 0xFFFF;
            if (opc == 0) x = ~(imm16 << shift);
            else if (opc == 2) x = imm16 << shift;
            else if (opc == 3) x = (x & ~(0xFFFFull << shift)) | imm16 << shift;
            else return false;
        } else if ((w & 0x1F800000) == 0x12000000 && opc == 1 && ((w >> 5) & 31) == 31) {
            OptU64 v = imm_bitmask_value((w >> 10) & 0x1FFF, wide ? X : W);
            if (!v.some) return false;
            x = v.value;
        } else return false;
        if (!wide) x &= 0xFFFFFFFF;
    }
    *out = x;
    return true;
}

static void test_moves(void) {
    u32 words[8];
    long histogram[5] = {0};
    Golden g = open_golden("moves");
    int clang_samples = 0;
    for (int i = 0; i < 100000; i++) {
        u64 v = interesting(next_random());
        size_t end = imm_materialize(0, v, X, words, 0);
        CHECK(end >= 1 && end <= MAX_MATERIALIZE, "length %zu", end);
        CHECK(end == expected_length(v, X), "not shortest %016llx: %zu", (unsigned long long)v, end);
        histogram[end]++;
        words[end] = ret();
        u64 modeled;
        CHECK(model_run(words, end, &modeled) && modeled == v, "model X %016llx", (unsigned long long)v);
        u64 got = jit_run(words, end + 1, 0x5A5A5A5A5A5A5A5Aull, 0);
        CHECK(got == v, "JIT X %016llx gave %016llx", (unsigned long long)v, (unsigned long long)got);

        u64 w = v & 0xFFFFFFFF;
        size_t end_w = imm_materialize(0, w, W, words, 0);
        CHECK(end_w >= 1 && end_w <= 2, "W length %zu", end_w);
        CHECK(end_w == expected_length(w, W), "W not shortest %08llx", (unsigned long long)w);
        words[end_w] = ret();
        CHECK(model_run(words, end_w, &modeled) && modeled == w, "model W %08llx", (unsigned long long)w);
        u64 got_w = jit_run(words, end_w + 1, 0x5A5A5A5A5A5A5A5Aull, 0);
        CHECK(got_w == w, "JIT W %08llx gave %016llx", (unsigned long long)w, (unsigned long long)got_w);

        // A sample for clang, spelled with the raw mnemonics.
        if (i % 25 == 0) {
            Moves m = imm_wide_moves(v, X);
            size_t k = imm_materialize(5, v, X, words, 0);
            if (k == 1 && m.count > 1) {
                emit(&g, words[0], "orr x5, xzr, #0x%llx", (unsigned long long)v);
            } else {
                for (size_t j = 0; j < m.count; j++) {
                    const char *name = m.moves[j].op == Movz ? "movz" : m.moves[j].op == Movn ? "movn" : "movk";
                    emit(&g, words[j], "%s x5, #0x%x, lsl #%u", name, m.moves[j].imm16, 16 * m.moves[j].hw);
                }
            }
            Moves mw = imm_wide_moves(w, W);
            size_t kw = imm_materialize(6, w, W, words, 0);
            if (kw == 1 && mw.count > 1) {
                emit(&g, words[0], "orr w6, wzr, #0x%llx", (unsigned long long)w);
            } else {
                for (size_t j = 0; j < mw.count; j++) {
                    const char *name = mw.moves[j].op == Movz ? "movz" : mw.moves[j].op == Movn ? "movn" : "movk";
                    emit(&g, words[j], "%s w6, #0x%x, lsl #%u", name, mw.moves[j].imm16, 16 * mw.moves[j].hw);
                }
            }
            clang_samples++;
        }
    }
    // Edges.
    u64 edges[] = {0, ~0ull, 1, 0xFFFF, 0x10000, 0xFFFFFFFF, 0x100000000ull, 0x8000000000000000ull,
                   0x7FFFFFFFFFFFFFFFull, 0xFFFF0000FFFF0000ull, 0x0000FFFF0000FFFFull, 0x123456789ABCDEF0ull};
    for (size_t i = 0; i < sizeof edges / 8; i++) {
        size_t end = imm_materialize(0, edges[i], X, words, 0);
        words[end] = ret();
        CHECK(jit_run(words, end + 1, 7, 0) == edges[i], "edge %016llx", (unsigned long long)edges[i]);
    }
    close_golden(&g, "moves");
    printf("moves: 1e5 random X and 1e5 W constants run in the JIT; lengths X: 1:%ld 2:%ld 3:%ld 4:%ld; %d sampled for clang\n",
           histogram[1], histogram[2], histogram[3], histogram[4], clang_samples);
}

// =====================================================================================================
// 3. Load and store offsets, ADD/SUB constants, pairs, branch fields, FMOV constants
// =====================================================================================================

static i64 sign_extend(u32 value, u32 bits) {
    u64 v = value;
    if (v & (1ull << (bits - 1))) v |= ~0ull << bits;
    return (i64)v;
}

static const char *load_name(Bytes b) {
    switch (b) {
    case One: return "ldrb w0";
    case Two: return "ldrh w0";
    case Four: return "ldr w0";
    case Eight: return "ldr x0";
    default: return "ldr q0";
    }
}

static FILE *rejects;
static int reject_count;

static void check_offset(i64 off, Bytes b, Golden *g, bool to_clang) {
    i64 size = 1ll << scale(b);
    Offset f = imm_offset_form(off, b);
    bool scaled_ok = off >= 0 && off % size == 0 && off / size < 4096;
    bool unscaled_ok = off >= -256 && off <= 255;
    switch (f.kind) {
    case OffScaled:
        CHECK(scaled_ok && (i64)f.imm * size == off, "scaled %lld", (long long)off);
        break;
    case OffUnscaled:
        CHECK(!scaled_ok && unscaled_ok && sign_extend(f.imm, 9) == off, "unscaled %lld", (long long)off);
        break;
    default:
        CHECK(!scaled_ok && !unscaled_ok, "register %lld", (long long)off);
        break;
    }
    if (to_clang && f.kind != OffRegister) {
        OptU32 word = load_store_offset(b == Sixteen ? LoadVector : Load, b, 0, 1, f);
        emit(g, word.value, "%s, [x1, #%lld]", load_name(b), (long long)off);
    }
    if (to_clang && f.kind == OffRegister) {
        fprintf(rejects, "%s, [x1, #%lld]\n", load_name(b), (long long)off);
        reject_count++;
    }
}

static void test_offsets(void) {
    Golden g = open_golden("offsets");
    rejects = fopen("out/rejects.asm", "w");
    fprintf(rejects, ".text\n");
    long checked = 0;
    for (int bi = 0; bi < 5; bi++) {
        Bytes b = (Bytes)bi;
        for (i64 off = -70000; off <= 70000; off++, checked++) check_offset(off, b, &g, off % 97 == 0 || (off >= -260 && off <= 260 && off % 3 == 0));
        i64 edges[] = {INT32_MIN, INT32_MAX, (i64)INT32_MIN + 1, (i64)INT32_MAX - 1, 4095ll << bi, 4096ll << bi, (4095ll << bi) + 1, -256, -257, 255, 256};
        for (size_t i = 0; i < sizeof edges / 8; i++, checked++) check_offset(edges[i], b, &g, true);
        for (int i = 0; i < 100000; i++, checked++) {
            i64 off = (i64)(int32_t)(u32)next_random();
            check_offset(off, b, &g, false);
        }
    }
    close_golden(&g, "offsets");
    fclose(rejects);
    printf("rejects: %d offsets that need a register, for clang to refuse\n", reject_count);
    printf("offsets: %ld offset-form properties checked over ±70000 and ±2^31\n", checked);

    // ADD/SUB constants and the 24-bit split.
    for (u64 v = 0; v < (1u << 25); v += (v < 70000 ? 1 : 4093)) {
        OptU32 a = imm_arith(v);
        bool want = v < 4096 || ((v & 0xFFF) == 0 && v < (1u << 24));
        CHECK(a.some == want, "arith %llu", (unsigned long long)v);
        if (a.some) {
            u64 back = (a.value & 0x1000) ? (u64)(a.value & 0xFFF) << 12 : a.value;
            CHECK(back == v, "arith value %llu", (unsigned long long)v);
        }
        OptSplit sp = imm_split_arith(v);
        CHECK(sp.some == (v < (1u << 24)), "split %llu", (unsigned long long)v);
        if (sp.some) CHECK((((u64)(sp.value.high & 0xFFF)) << 12) + sp.value.low == v && (sp.value.high & 0x1000), "split value");
    }

    // Pairs.
    Golden p = open_golden("pairs");
    for (int bi = 2; bi < 5; bi++) {
        Bytes b = (Bytes)bi;
        i64 size = 1ll << bi;
        for (i64 off = -2000; off <= 2000; off++) {
            OptU32 f = imm_pair(off, b);
            bool want = off % size == 0 && off / size >= -64 && off / size <= 63;
            CHECK(f.some == want, "pair %lld", (long long)off);
            if (f.some) {
                CHECK(sign_extend(f.value, 7) * size == off, "pair value %lld", (long long)off);
                if (off % (size * 5) == 0 || off / size == 63 || off / size == -64) {
                    const char *r = b == Four ? "w" : b == Eight ? "x" : "q";
                    Access a = b == Sixteen ? LoadVector : Load;
                    emit(&p, pair(a, b, PairOffset, 0, 1, 2, f.value), "ldp %s0, %s1, [x2, #%lld]", r, r, (long long)off);
                }
            }
        }
    }
    close_golden(&p, "pairs");

    // Branch fields.
    for (int i = 0; i < 1000000; i++) {
        i64 off = (i64)(next_random() % (1ull << 30)) - (1ll << 29);
        if (i % 2) off &= ~3ll;
        OptU32 f26 = imm_branch26(off), f19 = imm_branch19(off), f14 = imm_branch14(off), fa = imm_adr(off);
        bool aligned = (off & 3) == 0;
        CHECK(f26.some == (aligned && off >= -(1ll << 27) && off < (1ll << 27)), "b26 %lld", (long long)off);
        CHECK(f19.some == (aligned && off >= -(1ll << 20) && off < (1ll << 20)), "b19 %lld", (long long)off);
        CHECK(f14.some == (aligned && off >= -(1ll << 15) && off < (1ll << 15)), "b14 %lld", (long long)off);
        CHECK(fa.some == (off >= -(1ll << 20) && off < (1ll << 20)), "adr %lld", (long long)off);
        if (f26.some) CHECK(sign_extend(f26.value, 26) * 4 == off, "b26 value");
        if (f19.some) CHECK(sign_extend(f19.value, 19) * 4 == off, "b19 value");
        if (f14.some) CHECK(sign_extend(f14.value, 14) * 4 == off, "b14 value");
        if (fa.some) CHECK(sign_extend(fa.value, 21) == off, "adr value");
    }
    for (int i = 0; i < 100000; i++) {
        u64 from = next_random() & ((1ull << 48) - 1), to = from + (next_random() % (1ull << 34)) - (1ull << 33);
        OptU32 f = imm_adrp(from, to);
        i64 pages = (i64)(to >> 12) - (i64)(from >> 12);
        CHECK(f.some == (pages >= -(1ll << 20) && pages < (1ll << 20)), "adrp");
        if (f.some) CHECK(sign_extend(f.value, 21) == pages, "adrp value");
    }

    // FMOV constants: all 256 imm8 values, expanded as the manual's VFPExpandImm does.
    Golden fl = open_golden("float8");
    int accepted = 0;
    for (u32 imm8 = 0; imm8 < 256; imm8++) {
        u64 a = imm8 >> 7, b6 = (imm8 >> 6) & 1, cd = (imm8 >> 4) & 3, frac = imm8 & 15;
        u64 exp = ((b6 ^ 1) << 10) | (b6 ? 0xFFull << 2 : 0) | cd;
        u64 bits = (a << 63) | (exp << 52) | (frac << 48);
        OptU32 f = imm_float8(bits);
        CHECK(f.some && f.value == imm8, "float8 %02x", imm8);
        u32 exps = (u32)(((b6 ^ 1) << 7) | (b6 ? 0x1F << 2 : 0) | cd);
        u32 sbits = (u32)((a << 31) | ((u64)exps << 23) | (frac << 19));
        OptU32 fs = imm_float8_single(sbits);
        CHECK(fs.some && fs.value == imm8, "float8 single %02x", imm8);
        double d;
        memcpy(&d, &bits, 8);
        emit(&fl, float_imm(FD, 1, imm8), "fmov d1, #%.17g", d);
        float sf_;
        memcpy(&sf_, &sbits, 4);
        emit(&fl, float_imm(FS, 2, imm8), "fmov s2, #%.10g", (double)sf_);
        accepted++;
    }
    int rejected = 0;
    for (int i = 0; i < 1000000; i++) {
        u64 bits = next_random();
        if (i % 2) bits &= ~((1ull << 48) - 1);
        OptU32 f = imm_float8(bits);
        if (f.some) {
            u64 a = f.value >> 7, b6 = (f.value >> 6) & 1, cd = (f.value >> 4) & 3, frac = f.value & 15;
            u64 exp = ((b6 ^ 1) << 10) | (b6 ? 0xFFull << 2 : 0) | cd;
            CHECK(((a << 63) | (exp << 52) | (frac << 48)) == bits, "float8 random");
        } else rejected++;
    }
    close_golden(&fl, "float8");
    printf("float8: all %d imm8 values round-trip; %d of 1e6 random doubles rejected\n", accepted, rejected);
}

// Loads at base + offset through the chosen form, run in the JIT over a 5 GiB reservation.
static void test_offset_jit(void) {
    size_t span = 5ull << 30;
    unsigned char *region = mmap(NULL, span, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    if (region == MAP_FAILED) { perror("mmap region"); return; }
    unsigned char *base = region + (5ull << 29);
    long runs = 0;
    long forms[3] = {0};
    for (int i = 0; i < 20000; i++) {
        i64 off;
        u64 r = next_random();
        switch (i % 4) {
        case 0: off = (i64)(r % 140000) - 70000; break;
        case 1: off = (i64)(r % 600) - 300; break;
        case 2: off = (i64)(int32_t)(u32)r; break;
        default: off = i % 8 == 3 ? INT32_MIN : INT32_MAX - 7; break;
        }
        Bytes b = (Bytes)((r >> 61) & 3);
        u64 size = 1ull << scale(b);
        u64 marker = next_random();
        u64 want = size == 8 ? marker : marker & ((1ull << (8 * size)) - 1);
        memcpy(base + off, &marker, size);
        u32 words[8];
        size_t n = 0;
        Offset f = imm_offset_form(off, b);
        forms[f.kind]++;
        OptU32 direct = load_store_offset(Load, b, 0, 1, f);
        if (direct.some) {
            words[n++] = direct.value;
        } else {
            n = imm_materialize(16, cast_unsigned(off), X, words, 0);
            words[n++] = load_store_reg(Load, b, 0, 1, 16, IndexLsl, false);
        }
        words[n++] = ret();
        u64 got = jit_run(words, n, 0, (u64)base);
        CHECK(got == want, "load at %lld size %llu: %016llx want %016llx", (long long)off, (unsigned long long)size,
              (unsigned long long)got, (unsigned long long)want);
        memset(base + off, 0, size);
        runs++;
    }
    munmap(region, span);
    printf("offset JIT: %ld loads at ±2^31 ran (scaled %ld, unscaled %ld, register %ld)\n", runs, forms[0], forms[1], forms[2]);
}

// =====================================================================================================
// 4. The golden table: about 280 instructions of every format
// =====================================================================================================

static u32 bm(u64 v, Size s) { OptU32 f = imm_bitmask(v, s); assert(f.some); return f.value; }
static u32 ar(u64 v) { OptU32 f = imm_arith(v); assert(f.some); return f.value; }
static u32 b26(i64 o) { OptU32 f = imm_branch26(o); assert(f.some); return f.value; }
static u32 b19(i64 o) { OptU32 f = imm_branch19(o); assert(f.some); return f.value; }
static u32 b14(i64 o) { OptU32 f = imm_branch14(o); assert(f.some); return f.value; }
static u32 ad(i64 o) { OptU32 f = imm_adr(o); assert(f.some); return f.value; }
static u32 i9(i64 o) { return imm_signed_field(o, 9); }
static u32 p7(i64 o, Bytes b) { OptU32 f = imm_pair(o, b); assert(f.some); return f.value; }
static u32 f8(double d) { u64 bits; memcpy(&bits, &d, 8); OptU32 f = imm_float8(bits); assert(f.some); return f.value; }

static void test_golden(void) {
    Golden g = open_golden("golden");
#define G(word, text) emit(&g, (word), "%s", text)
    // Data processing, immediate.
    G(arith_imm(X, Add, 0, 1, ar(42)), "add x0, x1, #42");
    G(arith_imm(W, Sub, 2, 3, ar(0x1000)), "sub w2, w3, #1, lsl #12");
    G(arith_imm(X, Adds, 4, 5, ar(4095)), "adds x4, x5, #4095");
    G(arith_imm(X, Subs, ZR, 6, ar(7)), "subs xzr, x6, #7");
    G(arith_imm(W, Subs, ZR, 6, ar(0xFFF000)), "cmp w6, #4095, lsl #12");
    G(arith_imm(X, Add, SP, SP, ar(16)), "add sp, sp, #16");
    G(arith_imm(X, Sub, SP, SP, ar(0x10000)), "sub sp, sp, #16, lsl #12");
    G(mov_sp(X, 29, SP), "mov x29, sp");
    G(mov_sp(X, SP, 29), "mov sp, x29");
    G(logic_imm(X, And, 0, 1, bm(0xFF, X)), "and x0, x1, #0xff");
    G(logic_imm(W, Orr, 2, ZR, bm(0x0F0F0F0F, W)), "orr w2, wzr, #0x0f0f0f0f");
    G(logic_imm(X, Eor, 3, 4, bm(0x5555555555555555ull, X)), "eor x3, x4, #0x5555555555555555");
    G(logic_imm(X, Ands, ZR, 5, bm(0x8000000000000000ull, X)), "ands xzr, x5, #0x8000000000000000");
    G(logic_imm(X, Orr, SP, ZR, bm(0xFFFFFFFFFFFFFFF0ull, X)), "orr sp, xzr, #0xfffffffffffffff0");
    G(logic_imm(W, And, SP, 7, bm(0xFFFFFFFE, W)), "and wsp, w7, #0xfffffffe");
    G(move_wide(X, Movz, 0, 3, 0x1234), "movz x0, #0x1234, lsl #48");
    G(move_wide(W, Movn, 1, 0, 0), "movn w1, #0");
    G(move_wide(X, Movk, 2, 1, 0xBEEF), "movk x2, #0xbeef, lsl #16");
    G(move_wide(W, Movz, 3, 1, 0xFFFF), "movz w3, #0xffff, lsl #16");
    G(move_wide(X, Movn, 4, 2, 0x8000), "movn x4, #0x8000, lsl #32");
    G(move_wide(W, Movk, 30, 0, 1), "movk w30, #1");
    G(bitfield(X, Sbfm, 0, 1, 3, 7), "sbfm x0, x1, #3, #7");
    G(bitfield(W, Bfm, 2, 3, 4, 2), "bfm w2, w3, #4, #2");
    G(bitfield(X, Ubfm, 4, 5, 60, 59), "ubfm x4, x5, #60, #59");
    G(extr(X, 0, 1, 2, 13), "extr x0, x1, x2, #13");
    G(extr(W, 3, 4, 5, 31), "extr w3, w4, w5, #31");
    G(lsl_imm(X, 0, 1, 3), "lsl x0, x1, #3");
    G(lsl_imm(W, 2, 3, 31), "lsl w2, w3, #31");
    G(lsl_imm(X, 4, 5, 0), "lsl x4, x5, #0");
    G(lsl_imm(X, 4, 5, 63), "lsl x4, x5, #63");
    G(lsr_imm(X, 6, 7, 63), "lsr x6, x7, #63");
    G(lsr_imm(W, 8, 9, 1), "lsr w8, w9, #1");
    G(asr_imm(X, 10, 11, 32), "asr x10, x11, #32");
    G(asr_imm(W, 12, 13, 7), "asr w12, w13, #7");
    G(ror_imm(X, 6, 7, 17), "ror x6, x7, #17");
    G(ror_imm(W, 8, 9, 5), "ror w8, w9, #5");
    G(ubfx(X, 0, 1, 8, 16), "ubfx x0, x1, #8, #16");
    G(sbfx(W, 2, 3, 0, 8), "sxtb w2, w3");
    G(sbfx(X, 0, 1, 0, 32), "sxtw x0, w1");
    G(sbfx(X, 0, 1, 0, 16), "sxth x0, w1");
    G(ubfx(W, 0, 1, 0, 8), "uxtb w0, w1");
    G(ubfx(W, 0, 1, 0, 16), "uxth w0, w1");
    G(sbfx(X, 4, 5, 60, 4), "sbfx x4, x5, #60, #4");
    G(bfi(X, 0, 1, 40, 8), "bfi x0, x1, #40, #8");
    G(bfi(W, 2, 3, 0, 1), "bfxil w2, w3, #0, #1");
    G(bfi(W, 2, 3, 31, 1), "bfi w2, w3, #31, #1");
    G(adr(0, ad(8)), "adr x0, . + 8");
    G(adr(1, ad(-4)), "adr x1, . - 4");
    G(adr(2, ad(1048575)), "adr x2, . + 1048575");
    G(adr(3, ad(-1048576)), "adr x3, . - 1048576");
    // Data processing, register.
    G(logic_reg(X, And, false, 0, 1, 2, Lsl, 0), "and x0, x1, x2");
    G(logic_reg(W, And, true, 3, 4, 5, Lsl, 3), "bic w3, w4, w5, lsl #3");
    G(logic_reg(X, Orr, false, 6, 7, 8, Lsr, 10), "orr x6, x7, x8, lsr #10");
    G(logic_reg(W, Orr, true, 9, 10, 11, Asr, 31), "orn w9, w10, w11, asr #31");
    G(logic_reg(X, Eor, false, 12, 13, 14, Ror, 63), "eor x12, x13, x14, ror #63");
    G(logic_reg(X, Eor, true, 0, 1, 2, Lsl, 0), "eon x0, x1, x2");
    G(logic_reg(W, Ands, false, 3, 4, 5, Lsl, 0), "ands w3, w4, w5");
    G(logic_reg(X, Ands, true, 6, 7, 8, Lsl, 1), "bics x6, x7, x8, lsl #1");
    G(logic_reg(X, Orr, true, 9, ZR, 10, Lsl, 0), "mvn x9, x10");
    G(logic_reg(X, Ands, false, ZR, 1, 2, Lsl, 0), "tst x1, x2");
    G(mov_reg(X, 0, 1), "mov x0, x1");
    G(mov_reg(W, 2, 3), "mov w2, w3");
    G(arith_reg(X, Add, 0, 1, 2, Lsl, 0), "add x0, x1, x2");
    G(arith_reg(W, Sub, 3, 4, 5, Lsl, 31), "sub w3, w4, w5, lsl #31");
    G(arith_reg(X, Adds, 6, 7, 8, Lsr, 1), "adds x6, x7, x8, lsr #1");
    G(arith_reg(W, Subs, 9, 10, 11, Asr, 2), "subs w9, w10, w11, asr #2");
    G(arith_reg(X, Sub, 0, ZR, 1, Lsl, 0), "neg x0, x1");
    G(cmp_reg(X, 1, 2), "cmp x1, x2");
    G(cmp_reg(W, 3, 4), "cmp w3, w4");
    G(arith_ext(X, Add, 0, SP, 1, Uxtw, 0), "add x0, sp, w1, uxtw");
    G(arith_ext(X, Add, 2, 3, 4, Sxtw, 2), "add x2, x3, w4, sxtw #2");
    G(arith_ext(X, Sub, SP, SP, 5, Uxtx, 0), "sub sp, sp, x5, uxtx");
    G(arith_ext(X, Adds, 6, 7, 8, Uxtb, 1), "adds x6, x7, w8, uxtb #1");
    G(arith_ext(W, Subs, 9, 10, 11, Sxth, 4), "subs w9, w10, w11, sxth #4");
    G(arith_ext(X, Add, 0, 1, 2, Sxtx, 3), "add x0, x1, x2, sxtx #3");
    G(arith_ext(X, Subs, ZR, SP, 3, Uxtx, 0), "cmp sp, x3");
    G(carry(X, Add, 0, 1, 2), "adc x0, x1, x2");
    G(carry(W, Adds, 3, 4, 5), "adcs w3, w4, w5");
    G(carry(X, Sub, 6, 7, 8), "sbc x6, x7, x8");
    G(carry(W, Subs, 9, 10, 11), "sbcs w9, w10, w11");
    G(two_source(X, Udiv, 0, 1, 2), "udiv x0, x1, x2");
    G(two_source(W, Sdiv, 3, 4, 5), "sdiv w3, w4, w5");
    G(two_source(X, Lslv, 6, 7, 8), "lsl x6, x7, x8");
    G(two_source(W, Lsrv, 9, 10, 11), "lsr w9, w10, w11");
    G(two_source(X, Asrv, 12, 13, 14), "asr x12, x13, x14");
    G(two_source(W, Rorv, 15, 16, 17), "ror w15, w16, w17");
    G(one_source(X, Rbit, 0, 1), "rbit x0, x1");
    G(one_source(W, Rbit, 2, 3), "rbit w2, w3");
    G(one_source(X, Rev16, 4, 5), "rev16 x4, x5");
    G(one_source(W, Rev16, 4, 5), "rev16 w4, w5");
    G(one_source(X, Rev32, 6, 7), "rev32 x6, x7");
    G(one_source(X, Rev, 8, 9), "rev x8, x9");
    G(one_source(W, Rev, 10, 11), "rev w10, w11");
    G(one_source(X, Clz, 12, 13), "clz x12, x13");
    G(one_source(W, Clz, 14, 15), "clz w14, w15");
    G(one_source(X, Cls, 16, 17), "cls x16, x17");
    G(three_source(X, Madd, 0, 1, 2, 3), "madd x0, x1, x2, x3");
    G(three_source(W, Msub, 4, 5, 6, 7), "msub w4, w5, w6, w7");
    G(three_source(X, Smaddl, 8, 9, 10, 11), "smaddl x8, w9, w10, x11");
    G(three_source(X, Smsubl, 0, 1, 2, 3), "smsubl x0, w1, w2, x3");
    G(three_source(X, Smulh, 12, 13, 14, ZR), "smulh x12, x13, x14");
    G(three_source(X, Umaddl, 15, 16, 17, 19), "umaddl x15, w16, w17, x19");
    G(three_source(X, Umsubl, 0, 1, 2, 3), "umsubl x0, w1, w2, x3");
    G(three_source(X, Umulh, 20, 21, 22, ZR), "umulh x20, x21, x22");
    G(mul(X, 0, 1, 2), "mul x0, x1, x2");
    G(mul(W, 3, 4, 5), "mul w3, w4, w5");
    G(three_source(X, Msub, 6, 7, 8, 9), "msub x6, x7, x8, x9");
    G(select_(X, Csel, 0, 1, 2, Eq), "csel x0, x1, x2, eq");
    G(select_(W, Csinc, 3, 4, 5, Ne), "csinc w3, w4, w5, ne");
    G(select_(X, Csinv, 6, 7, 8, Hs), "csinv x6, x7, x8, hs");
    G(select_(W, Csneg, 9, 10, 11, Lt), "csneg w9, w10, w11, lt");
    G(select_(X, Csel, 12, 13, 14, Nv), "csel x12, x13, x14, nv");
    G(cset(X, 0, Eq), "cset x0, eq");
    G(cset(W, 1, Hi), "cset w1, hi");
    G(cset(X, 2, Vs), "cset x2, vs");
    G(cset(W, 3, Le), "cset w3, le");
    G(cset(X, 4, Lo), "cset x4, lo");
    G(csetm(X, 2, Lt), "csetm x2, lt");
    G(csetm(W, 5, Mi), "csetm w5, mi");
    G(cond_compare(X, false, 0, 1, false, 4, Ne), "ccmp x0, x1, #4, ne");
    G(cond_compare(W, true, 2, 3, false, 15, Eq), "ccmn w2, w3, #15, eq");
    G(cond_compare(X, false, 4, 31, true, 0, Ge), "ccmp x4, #31, #0, ge");
    G(cond_compare(W, true, 5, 1, true, 2, Lo), "ccmn w5, #1, #2, lo");
    // Branches and system instructions.
    G(branch(false, b26(0)), "b .");
    G(branch(true, b26(-4)), "bl . - 4");
    G(branch(false, b26(0x7FFFFFC)), "b . + 0x7fffffc");
    G(branch(false, b26(-0x8000000)), "b . - 0x8000000");
    G(branch(true, b26(1024)), "bl . + 1024");
    G(branch_cond(Eq, b19(8)), "b.eq . + 8");
    G(branch_cond(Ne, b19(-1048576)), "b.ne . - 1048576");
    G(branch_cond(Hi, b19(1048572)), "b.hi . + 1048572");
    G(branch_cond(Le, b19(4)), "b.le . + 4");
    G(branch_cond(Ge, b19(-4)), "b.ge . - 4");
    G(branch_cond(Vc, b19(64)), "b.vc . + 64");
    G(branch_cond(Al, b19(0)), "b.al .");
    G(compare_branch(X, false, 0, b19(16)), "cbz x0, . + 16");
    G(compare_branch(W, true, 1, b19(-8)), "cbnz w1, . - 8");
    G(compare_branch(X, true, 30, b19(1048572)), "cbnz x30, . + 1048572");
    G(test_branch(false, 0, 63, b14(32)), "tbz x0, #63, . + 32");
    G(test_branch(true, 1, 5, b14(-32768)), "tbnz w1, #5, . - 32768");
    G(test_branch(false, 2, 0, b14(32764)), "tbz w2, #0, . + 32764");
    G(test_branch(true, 3, 32, b14(0)), "tbnz x3, #32, .");
    G(test_branch(false, 4, 31, b14(4)), "tbz w4, #31, . + 4");
    G(branch_reg(Br, 16), "br x16");
    G(branch_reg(Blr, 8), "blr x8");
    G(ret(), "ret");
    G(branch_reg(Ret, 1), "ret x1");
    G(exception(Svc, 0x80), "svc #0x80");
    G(exception(Svc, 0), "svc #0");
    G(exception(Hvc, 1), "hvc #1");
    G(exception(Brk, 0), "brk #0");
    G(exception(Brk, 0xF000), "brk #0xf000");
    G(exception(Hlt, 0x3C), "hlt #0x3c");
    G(udf(0), "udf #0");
    G(udf(65535), "udf #65535");
    G(nop(), "nop");
    G(hint(1), "yield");
    G(hint(34), "hint #34");
    G(barrier(Dmb, ISH), "dmb ish");
    G(barrier(Dmb, ISHLD), "dmb ishld");
    G(barrier(Dmb, ISHST), "dmb ishst");
    G(barrier(Dsb, ISH), "dsb ish");
    G(barrier(Dsb, SY), "dsb sy");
    G(barrier(Isb, SY), "isb");
    G(system_read(0, NZCV), "mrs x0, nzcv");
    G(system_write(NZCV, 1), "msr nzcv, x1");
    G(system_read(2, TPIDR_EL0), "mrs x2, tpidr_el0");
    G(system_read(3, CNTVCT_EL0), "mrs x3, cntvct_el0");
    G(system_read(4, FPCR), "mrs x4, fpcr");
    G(system_write(FPSR, 5), "msr fpsr, x5");
    // Loads and stores.
    G(load_store_scaled(Load, Eight, 0, 1, 0), "ldr x0, [x1]");
    G(load_store_scaled(Load, Eight, 0, 1, 4095), "ldr x0, [x1, #32760]");
    G(load_store_scaled(Store, Four, 2, 3, 4095), "str w2, [x3, #16380]");
    G(load_store_scaled(Load, One, 4, 5, 4095), "ldrb w4, [x5, #4095]");
    G(load_store_scaled(Store, One, 6, SP, 0), "strb w6, [sp]");
    G(load_store_scaled(Load, Two, 7, 8, 4095), "ldrh w7, [x8, #8190]");
    G(load_store_scaled(Store, Two, 9, 10, 1), "strh w9, [x10, #2]");
    G(load_store_scaled(LoadSigned64, One, 11, 12, 1), "ldrsb x11, [x12, #1]");
    G(load_store_scaled(LoadSigned32, One, 13, 14, 0), "ldrsb w13, [x14]");
    G(load_store_scaled(LoadSigned64, Two, 15, 16, 1), "ldrsh x15, [x16, #2]");
    G(load_store_scaled(LoadSigned32, Two, 17, 19, 0), "ldrsh w17, [x19]");
    G(load_store_scaled(LoadSigned64, Four, 20, 21, 1), "ldrsw x20, [x21, #4]");
    G(load_store_scaled(LoadVector, Sixteen, 0, 1, 4095), "ldr q0, [x1, #65520]");
    G(load_store_scaled(StoreVector, Sixteen, 2, SP, 1), "str q2, [sp, #16]");
    G(load_store_scaled(LoadVector, Eight, 3, 4, 1), "ldr d3, [x4, #8]");
    G(load_store_scaled(StoreVector, Four, 5, 6, 1), "str s5, [x6, #4]");
    G(load_store_scaled(LoadVector, One, 7, 8, 1), "ldr b7, [x8, #1]");
    G(load_store_scaled(StoreVector, Two, 9, 10, 1), "str h9, [x10, #2]");
    G(load_store_scaled(Store, Eight, 30, 29, 3), "str x30, [x29, #24]");
    G(load_store_unscaled(Load, Eight, 0, 1, i9(-8)), "ldur x0, [x1, #-8]");
    G(load_store_unscaled(Store, Four, 2, 3, i9(255)), "stur w2, [x3, #255]");
    G(load_store_unscaled(Load, One, 4, 5, i9(-256)), "ldurb w4, [x5, #-256]");
    G(load_store_unscaled(LoadSigned64, Four, 6, 7, i9(-4)), "ldursw x6, [x7, #-4]");
    G(load_store_unscaled(LoadVector, Sixteen, 8, 9, i9(1)), "ldur q8, [x9, #1]");
    G(load_store_unscaled(StoreVector, Eight, 10, 11, i9(-1)), "stur d10, [x11, #-1]");
    G(load_store_unscaled(LoadSigned32, Two, 12, 13, i9(3)), "ldursh w12, [x13, #3]");
    G(load_store_post(Load, Eight, 0, 1, i9(8)), "ldr x0, [x1], #8");
    G(load_store_post(Store, Four, 2, 3, i9(-4)), "str w2, [x3], #-4");
    G(load_store_post(Load, One, 4, 5, i9(255)), "ldrb w4, [x5], #255");
    G(load_store_post(LoadVector, Sixteen, 6, 7, i9(-256)), "ldr q6, [x7], #-256");
    G(load_store_pre(Store, Eight, 0, SP, i9(-16)), "str x0, [sp, #-16]!");
    G(load_store_pre(Load, Four, 1, 2, i9(4)), "ldr w1, [x2, #4]!");
    G(load_store_pre(Store, Two, 3, 4, i9(-2)), "strh w3, [x4, #-2]!");
    G(load_store_pre(LoadVector, Eight, 5, 6, i9(8)), "ldr d5, [x6, #8]!");
    G(load_store_reg(Load, Eight, 0, 1, 2, IndexLsl, false), "ldr x0, [x1, x2]");
    G(load_store_reg(Load, Eight, 0, 1, 2, IndexLsl, true), "ldr x0, [x1, x2, lsl #3]");
    G(load_store_reg(Load, Four, 3, 4, 5, IndexUxtw, false), "ldr w3, [x4, w5, uxtw]");
    G(load_store_reg(Load, Four, 3, 4, 5, IndexUxtw, true), "ldr w3, [x4, w5, uxtw #2]");
    G(load_store_reg(Store, One, 6, 7, 8, IndexLsl, false), "strb w6, [x7, x8]");
    G(load_store_reg(LoadSigned64, One, 9, 10, 11, IndexSxtw, false), "ldrsb x9, [x10, w11, sxtw]");
    G(load_store_reg(Load, Two, 12, 13, 14, IndexSxtx, true), "ldrh w12, [x13, x14, sxtx #1]");
    G(load_store_reg(StoreVector, Sixteen, 0, 1, 2, IndexLsl, true), "str q0, [x1, x2, lsl #4]");
    G(load_store_reg(LoadVector, Eight, 1, 2, 3, IndexSxtw, true), "ldr d1, [x2, w3, sxtw #3]");
    G(load_store_reg(LoadSigned64, Four, 4, 5, 6, IndexLsl, true), "ldrsw x4, [x5, x6, lsl #2]");
    G(load_store_reg(Store, Eight, 7, SP, 8, IndexSxtx, false), "str x7, [sp, x8, sxtx]");
    G(load_literal(LitW, 0, b19(8)), "ldr w0, . + 8");
    G(load_literal(LitX, 1, b19(-4)), "ldr x1, . - 4");
    G(load_literal(LitSw, 2, b19(1048572)), "ldrsw x2, . + 1048572");
    G(load_literal(LitS, 3, b19(4)), "ldr s3, . + 4");
    G(load_literal(LitD, 4, b19(0)), "ldr d4, .");
    G(load_literal(LitQ, 5, b19(-1048576)), "ldr q5, . - 1048576");
    G(pair(Store, Eight, PairPre, 29, 30, SP, p7(-16, Eight)), "stp x29, x30, [sp, #-16]!");
    G(pair(Load, Eight, PairPost, 29, 30, SP, p7(16, Eight)), "ldp x29, x30, [sp], #16");
    G(pair(Store, Four, PairOffset, 0, 1, 2, p7(252, Four)), "stp w0, w1, [x2, #252]");
    G(pair(Load, Eight, PairOffset, 3, 4, 5, p7(-512, Eight)), "ldp x3, x4, [x5, #-512]");
    G(pair(LoadSigned64, Four, PairOffset, 6, 7, 8, p7(8, Four)), "ldpsw x6, x7, [x8, #8]");
    G(pair(StoreVector, Sixteen, PairPre, 0, 1, SP, p7(-1024, Sixteen)), "stp q0, q1, [sp, #-1024]!");
    G(pair(LoadVector, Eight, PairPost, 2, 3, 4, p7(504, Eight)), "ldp d2, d3, [x4], #504");
    G(pair(StoreVector, Four, PairOffset, 4, 5, 6, p7(-256, Four)), "stp s4, s5, [x6, #-256]");
    G(pair(LoadVector, Sixteen, PairOffset, 6, 7, 8, p7(1008, Sixteen)), "ldp q6, q7, [x8, #1008]");
    G(pair(Load, Four, PairPost, 0, 1, 2, p7(-4, Four)), "ldp w0, w1, [x2], #-4");
    G(pair(Store, Eight, PairOffset, 19, 20, SP, p7(16, Eight)), "stp x19, x20, [sp, #16]");
    G(load_acquire(Eight, 0, 1), "ldar x0, [x1]");
    G(load_acquire(Four, 2, 3), "ldar w2, [x3]");
    G(load_acquire(One, 4, 5), "ldarb w4, [x5]");
    G(load_acquire(Two, 6, SP), "ldarh w6, [sp]");
    G(store_release(Eight, 7, 8), "stlr x7, [x8]");
    G(store_release(One, 9, 10), "stlrb w9, [x10]");
    G(store_release(Four, 9, 10), "stlr w9, [x10]");
    G(load_exclusive(Eight, false, 11, 12), "ldxr x11, [x12]");
    G(load_exclusive(Four, true, 13, 14), "ldaxr w13, [x14]");
    G(store_exclusive(Eight, false, 15, 16, 17), "stxr w15, x16, [x17]");
    G(store_exclusive(Four, true, 0, 1, 2), "stlxr w0, w1, [x2]");
    G(load_exclusive(One, true, 3, 4), "ldaxrb w3, [x4]");
    G(store_exclusive(Two, true, 5, 6, 7), "stlxrh w5, w6, [x7]");
    G(compare_swap(Eight, false, false, 0, 1, 2), "cas x0, x1, [x2]");
    G(compare_swap(Four, true, false, 3, 4, 5), "casa w3, w4, [x5]");
    G(compare_swap(Eight, false, true, 6, 7, 8), "casl x6, x7, [x8]");
    G(compare_swap(Four, true, true, 9, 10, 11), "casal w9, w10, [x11]");
    G(compare_swap(One, true, true, 0, 1, 2), "casalb w0, w1, [x2]");
    G(compare_swap(Two, true, false, 3, 4, 5), "casah w3, w4, [x5]");
    G(atomic(AtomAdd, Eight, true, true, 0, 1, 2), "ldaddal x0, x1, [x2]");
    G(atomic(AtomAdd, Four, false, false, 3, 4, 5), "ldadd w3, w4, [x5]");
    G(atomic(AtomClr, Eight, true, true, 6, 7, 8), "ldclral x6, x7, [x8]");
    G(atomic(AtomEor, Four, true, false, 9, 10, 11), "ldeora w9, w10, [x11]");
    G(atomic(AtomSet, Eight, false, true, 12, 13, 14), "ldsetl x12, x13, [x14]");
    G(atomic(AtomSmax, Eight, false, false, 0, 1, 2), "ldsmax x0, x1, [x2]");
    G(atomic(AtomSmin, Four, false, false, 3, 4, 5), "ldsmin w3, w4, [x5]");
    G(atomic(AtomUmax, Eight, false, false, 6, 7, 8), "ldumax x6, x7, [x8]");
    G(atomic(AtomUmin, Four, true, true, 9, 10, 11), "lduminal w9, w10, [x11]");
    G(atomic(AtomSwp, Eight, true, true, 12, 13, 14), "swpal x12, x13, [x14]");
    G(atomic(AtomSwp, Four, false, false, 0, 1, 2), "swp w0, w1, [x2]");
    G(atomic(AtomAdd, One, true, true, 3, 4, 5), "ldaddalb w3, w4, [x5]");
    G(atomic(AtomSwp, Two, true, true, 6, 7, 8), "swpalh w6, w7, [x8]");
    G(atomic(AtomAdd, Eight, true, true, ZR, ZR, 2), "ldaddal xzr, xzr, [x2]");
    // Floats.
    G(float_two(FD, FMul, 0, 1, 2), "fmul d0, d1, d2");
    G(float_two(FS, FDiv, 3, 4, 5), "fdiv s3, s4, s5");
    G(float_two(FD, FAdd, 6, 7, 8), "fadd d6, d7, d8");
    G(float_two(FS, FSub, 9, 10, 11), "fsub s9, s10, s11");
    G(float_two(FD, FMax, 12, 13, 14), "fmax d12, d13, d14");
    G(float_two(FS, FMin, 15, 16, 17), "fmin s15, s16, s17");
    G(float_two(FD, FMaxNm, 18, 19, 20), "fmaxnm d18, d19, d20");
    G(float_two(FS, FMinNm, 21, 22, 23), "fminnm s21, s22, s23");
    G(float_two(FD, FNmul, 24, 25, 26), "fnmul d24, d25, d26");
    G(float_one(FD, FMov, 0, 1), "fmov d0, d1");
    G(float_one(FS, FAbs, 2, 3), "fabs s2, s3");
    G(float_one(FD, FNeg, 4, 5), "fneg d4, d5");
    G(float_one(FS, FSqrt, 6, 7), "fsqrt s6, s7");
    G(float_one(FD, FToS, 8, 9), "fcvt s8, d9");
    G(float_one(FS, FToD, 10, 11), "fcvt d10, s11");
    G(float_one(FD, FRoundN, 12, 13), "frintn d12, d13");
    G(float_one(FS, FRoundP, 14, 15), "frintp s14, s15");
    G(float_one(FD, FRoundM, 16, 17), "frintm d16, d17");
    G(float_one(FS, FRoundZ, 18, 19), "frintz s18, s19");
    G(float_one(FD, FRoundA, 20, 21), "frinta d20, d21");
    G(float_one(FS, FRoundX, 22, 23), "frintx s22, s23");
    G(float_one(FD, FRoundI, 24, 25), "frinti d24, d25");
    G(float_compare(FD, false, 0, 1, false), "fcmp d0, d1");
    G(float_compare(FS, true, 2, 3, false), "fcmpe s2, s3");
    G(float_compare(FD, false, 4, 0, true), "fcmp d4, #0.0");
    G(float_compare(FS, true, 5, 0, true), "fcmpe s5, #0.0");
    G(float_select(FD, 0, 1, 2, Eq), "fcsel d0, d1, d2, eq");
    G(float_select(FS, 3, 4, 5, Lt), "fcsel s3, s4, s5, lt");
    G(float_three(FD, FMadd, 0, 1, 2, 3), "fmadd d0, d1, d2, d3");
    G(float_three(FS, FMsub, 4, 5, 6, 7), "fmsub s4, s5, s6, s7");
    G(float_three(FD, FNmadd, 8, 9, 10, 11), "fnmadd d8, d9, d10, d11");
    G(float_three(FS, FNmsub, 12, 13, 14, 15), "fnmsub s12, s13, s14, s15");
    G(float_imm(FD, 0, f8(1.0)), "fmov d0, #1.0");
    G(float_imm(FS, 1, f8(-0.5)), "fmov s1, #-0.5");
    G(float_imm(FD, 2, f8(31.0)), "fmov d2, #31.0");
    G(float_imm(FD, 3, f8(0.125)), "fmov d3, #0.125");
    G(convert(X, FD, Scvtf, 0, 1), "scvtf d0, x1");
    G(convert(W, FS, Scvtf, 2, 3), "scvtf s2, w3");
    G(convert(W, FD, Ucvtf, 4, 5), "ucvtf d4, w5");
    G(convert(X, FS, Ucvtf, 6, 7), "ucvtf s6, x7");
    G(convert(X, FD, Fcvtzs, 8, 9), "fcvtzs x8, d9");
    G(convert(W, FS, Fcvtzs, 10, 11), "fcvtzs w10, s11");
    G(convert(X, FS, Fcvtzu, 12, 13), "fcvtzu x12, s13");
    G(convert(W, FD, Fcvtzu, 14, 15), "fcvtzu w14, d15");
    G(convert(X, FD, Fcvtns, 0, 1), "fcvtns x0, d1");
    G(convert(W, FS, Fcvtas, 2, 3), "fcvtas w2, s3");
    G(convert(X, FD, Fcvtms, 4, 5), "fcvtms x4, d5");
    G(convert(W, FS, Fcvtps, 6, 7), "fcvtps w6, s7");
    G(convert(X, FD, ToGeneral, 8, 9), "fmov x8, d9");
    G(convert(W, FS, ToGeneral, 10, 11), "fmov w10, s11");
    G(convert(X, FD, FromGeneral, 12, 13), "fmov d12, x13");
    G(convert(W, FS, FromGeneral, 14, 15), "fmov s14, w15");
    G(move_high(true, 0, 1), "fmov x0, v1.d[1]");
    G(move_high(false, 2, 3), "fmov v2.d[1], x3");
    G(count_bytes(0, 1), "cnt v0.8b, v1.8b");
    G(add_bytes(2, 3), "addv b2, v3.8b");
    G(vector_orr(4, 5, 6), "orr v4.16b, v5.16b, v6.16b");
    G(vector_orr(7, 8, 8), "mov v7.16b, v8.16b");
    G(vector_eor(9, 10, 11), "eor v9.16b, v10.16b, v11.16b");
    G(vector_zero(12), "movi v12.2d, #0");
    G(insert_d(13, 1, 14), "mov v13.d[1], x14");
    G(insert_d(15, 0, 16), "mov v15.d[0], x16");
    G(extract_d(17, 18, 1), "mov x17, v18.d[1]");
    G(extract_d(0, 1, 0), "mov x0, v1.d[0]");
    // Constants and offsets end to end.
    {
        u32 w[4];
        size_t n = imm_materialize(9, 0x123456789ABCDEF0ull, X, w, 0);
        assert(n == 4);
        G(w[0], "movz x9, #0xdef0");
        G(w[1], "movk x9, #0x9abc, lsl #16");
        G(w[2], "movk x9, #0x5678, lsl #32");
        G(w[3], "movk x9, #0x1234, lsl #48");
        n = imm_materialize(10, 0xFFFFFFFFFFFF1234ull, X, w, 0);
        assert(n == 1);
        G(w[0], "mov x10, #-60876");
        n = imm_materialize(11, 0x00FF00FF00FF00FFull, X, w, 0);
        assert(n == 1);
        G(w[0], "mov x11, #0x00ff00ff00ff00ff");
        n = imm_materialize(12, 0xFFFFFFFF, W, w, 0);
        assert(n == 1);
        G(w[0], "mov w12, #-1");
        n = imm_materialize(13, 0, X, w, 0);
        assert(n == 1);
        G(w[0], "mov x13, #0");
        n = imm_materialize(14, 0xFFFF0000FFFF1234ull, X, w, 0);
        assert(n == 2);
        G(w[0], "movn x14, #0xedcb");
        G(w[1], "movk x14, #0x0, lsl #32");
    }
#undef G
    close_golden(&g, "golden");
}

// ADRP run in the JIT: the page of targets up to ±4 GiB away.
__attribute__((no_sanitize("unsigned-integer-overflow"))) static void test_adrp_jit(void) {
    int runs = 0;
    for (int i = 0; i < 20000; i++) {
        u64 from = (u64)jit;
        i64 delta = (i64)(next_random() % (8ull << 30)) - (4ll << 30);
        u64 to = from + (u64)delta;
        OptU32 f = imm_adrp(from, to);
        if (!f.some) continue;
        u32 words[2] = {adrp(0, f.value), ret()};
        u64 got = jit_run(words, 2, 0, 0);
        CHECK(got == (to & ~0xFFFull), "adrp to %016llx gave %016llx", (unsigned long long)to, (unsigned long long)got);
        runs++;
    }
    printf("adrp JIT: %d runs to pages within ±4 GiB\n", runs);
}

int main(void) {
    jit_open();
    test_bitmask();
    test_moves();
    test_offsets();
    test_offset_jit();
    test_adrp_jit();
    test_golden();
    if (failures) {
        printf("FAILURES: %d\n", failures);
        return 1;
    }
    printf("all property and JIT tests passed\n");
    return 0;
}
