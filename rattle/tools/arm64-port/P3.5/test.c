// Tests ref.c: (1) against ld's words at fixed addresses, (2) against clang's assembler for numeric
// immediates, (3) unit checks of reach, close-or-stub decisions and the tag table, (4) stubs that run:
// code in a 256 MiB MAP_JIT region calls targets 200 MiB away through `adrp x16; add; br x16`.
#include "ref.c"

#include <libkern/OSCacheControl.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>

static int failures, checks;

#define CHECK(cond, ...)                                                                           \
    do {                                                                                           \
        checks++;                                                                                  \
        if (!(cond)) {                                                                             \
            failures++;                                                                            \
            if (failures < 30) { printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } \
        }                                                                                          \
    } while (0)

static enum Kind kind_of(const char *name) {
    static const char *names[] = {"Near", "FarLow", "FarHigh", "WordLow", "WordHigh", "Address",
        "NearOrStub", "AddressOrStub", "Branch26", "Cond19", "AdrpAdd", "AdrpLdr", "MovWide", "Abs64",
        "Branch26OrStub", "Cond19OrStub"};
    for (int i = 0; i < 16; i++)
        if (strcmp(names[i], name) == 0) return (enum Kind)i;
    fprintf(stderr, "unknown kind %s\n", name);
    exit(2);
}

static void vectors(const char *path) {
    FILE *f = fopen(path, "r");
    if (!f) { perror(path); exit(2); }
    char kind[32];
    unsigned long long place, target;
    int count, lines = 0, bad = 0;
    int per_kind[16] = {0};
    while (fscanf(f, "%31s %llx %llx %d", kind, &place, &target, &count) == 4) {
        uint32_t zero[4], want[4];
        for (int i = 0; i < count; i++) fscanf(f, "%x", &zero[i]);
        for (int i = 0; i < count; i++) fscanf(f, "%x", &want[i]);
        uint8_t bytes[16];
        for (int i = 0; i < count; i++) overwrite(bytes, 4 * i, zero[i]);
        Relocation r = {0, field(kind_of(kind), 0), target};
        CHECK(width(r.field) == 4u * count, "%s width %u for %d words", kind, width(r.field), count);
        apply(&r, bytes, place, target);
        int ok = 1;
        for (int i = 0; i < count; i++) ok &= read(bytes, 4 * i) == want[i];
        CHECK(ok, "%s place %#llx target %#llx: got %08x %08x want %08x %08x", kind, place, target,
              read(bytes, 0), count > 1 ? read(bytes, 4) : 0, want[0], count > 1 ? want[1] : 0);
        bad += !ok;
        per_kind[r.field.kind]++;
        lines++;
    }
    fclose(f);
    printf("%s: %d vectors, %d mismatches (", path, lines, bad);
    const char *names[] = {[Branch26] = "Branch26", [Cond19] = "Cond19", [AdrpAdd] = "AdrpAdd",
                           [AdrpLdr] = "AdrpLdr", [MovWide] = "MovWide", [Abs64] = "Abs64"};
    for (int k = Branch26; k <= Abs64; k++) printf("%s %d%s", names[k], per_kind[k], k < Abs64 ? ", " : ")\n");
}

static void units(void) {
    // Tag table: every kind round-trips, the gap or register survives, and 16+ are refused.
    for (int k = 0; k < 16; k++) {
        uint32_t arg = (k == Address) ? 12 : 0xDEADBEE0u;
        Field f = field((enum Kind)k, arg), g;
        uint8_t buf[8];
        size_t n = encode_field(f, buf), used;
        CHECK(decode_field(buf, &g, &used) && used == n && g.kind == f.kind, "tag %d round trip", k);
        bool has_arg = k == Address || k == NearOrStub || k == AddressOrStub || k == Branch26OrStub ||
                       k == Cond19OrStub;
        CHECK(!has_arg || g.arg == arg, "tag %d payload", k);
    }
    uint8_t sixteen[1] = {16};
    Field g;
    size_t used;
    CHECK(!decode_field(sixteen, &g, &used), "tag 16 refused");

    // Widths and reaches.
    CHECK(width(field(Branch26, 0)) == 4 && width(field(Cond19, 0)) == 4, "branch widths");
    CHECK(width(field(AdrpAdd, 0)) == 8 && width(field(AdrpLdr, 0)) == 8 && width(field(Abs64, 0)) == 8, "pair widths");
    CHECK(width(field(MovWide, 0)) == 16, "movwide width");
    CHECK(reach(field(Branch26, 0)) == 134217724 && reach(field(Cond19, 0)) == 1048572, "short reaches");
    CHECK(reach(field(AdrpAdd, 0)) == 4294963200ull && reach(field(Branch26OrStub, 0)) == 4294963200ull, "page reach");
    CHECK(reach(field(Near, 0)) == 2147483647 && reach(field(WordLow, 0)) == UINT64_MAX, "x86 reaches");
    CHECK(is_a64(field(Abs64, 0)) && !is_a64(field(WordLow, 0)) && !is_x86(field(WordHigh, 0)) &&
          is_x86(field(Near, 0)) && !is_x86(field(Cond19OrStub, 1)), "machines");

    // The reach is sound: in an image of reach() bytes, every 4-aligned place and target in it
    // gives a distance that the instruction holds. Check the extremes.
    uint64_t r26 = reach(field(Branch26, 0)), r19 = reach(field(Cond19, 0));
    CHECK((int64_t)(r26) <= (1 << 27) - 4 && -(int64_t)r26 >= -(1 << 27), "b reach within imm26");
    CHECK((int64_t)(r19) <= (1 << 20) - 4 && -(int64_t)r19 >= -(1 << 20), "b.cond reach within imm19");
    // adrp: the farthest pages in an image of PAGE_REACH bytes
    uint64_t pr = reach(field(AdrpAdd, 0));
    int64_t far_pages = (int64_t)((pr - 1) / 4096) - 0;
    CHECK(far_pages <= (1 << 20) - 1, "adrp reach within 2^20 pages: %lld", (long long)far_pages);

    // Close or stub, at the edges.
    struct { enum Kind k; int64_t d; bool close; } edges[] = {
        {Branch26OrStub, (1 << 27) - 4, true}, {Branch26OrStub, 1 << 27, false},
        {Branch26OrStub, -(1 << 27), true}, {Branch26OrStub, -(1 << 27) - 4, false},
        {Cond19OrStub, (1 << 20) - 4, true}, {Cond19OrStub, 1 << 20, false},
        {Cond19OrStub, -(1 << 20), true}, {Cond19OrStub, -(1 << 20) - 4, false},
    };
    for (size_t i = 0; i < sizeof edges / sizeof edges[0]; i++) {
        uint32_t gap = 0x40;
        uint8_t b[4];
        uint32_t base = edges[i].k == Branch26OrStub ? 0x94000000u : 0x54000001u; // bl / b.ne
        overwrite(b, 0, base);
        uint64_t place = 0x123450000ull;
        fill(b, field(edges[i].k, gap), 0, place, place + (uint64_t)edges[i].d);
        uint32_t w = read(b, 0);
        int64_t got = edges[i].k == Branch26OrStub ? ((int64_t)((int32_t)(w << 6) >> 6)) * 4
                                                  : ((int64_t)((int32_t)(w << 8) >> 13)) * 4;
        int64_t want = edges[i].close ? edges[i].d : gap;
        CHECK(got == want && (w & (edges[i].k == Branch26OrStub ? BRANCH_KEEP : CONDITION_KEEP)) == base,
              "or-stub kind %d d %lld: got %lld want %lld (%08x)", edges[i].k, (long long)edges[i].d,
              (long long)got, (long long)want, w);
    }

    // takes_stubs refusals.
    Relocation two[2] = {{0, field(Branch26, 0), 0}, {4, field(Near, 0), 0}};
    CHECK(!takes_stubs(8, two, 2), "x86 and arm64 near in one code: no stubs");
    Relocation one[1] = {{0, field(Branch26, 0), 0}};
    CHECK(!takes_stubs(6, one, 1), "size not a multiple of 4: no stubs");
    CHECK(takes_stubs(8, one, 1), "plain arm64 code takes stubs");
    Relocation c19[1] = {{0, field(Cond19, 0), 0}};
    CHECK(takes_stubs(1048572 - 32, c19, 1), "b.cond within reach of its stub");
    CHECK(!takes_stubs(1048576, c19, 1), "b.cond out of reach of its stub");
    Relocation adr[1] = {{0, field(AdrpAdd, 0), 0}};
    CHECK(!takes_stubs(8, adr, 1), "no near relocation: no stubs");

    // check_batch_within
    CHECK(fits_within(one, 1, 134217724) && !fits_within(one, 1, 134217728), "branch fits 128 MiB");
    Relocation st[1] = {{0, field(Branch26OrStub, 8), 0}};
    CHECK(fits_within(st, 1, 1ull << 31) && !fits_within(st, 1, 1ull << 32), "stubbed branch fits 4 GiB");
}

// ---- stubs that run
typedef uint64_t (*fn)(uint64_t);

#define MiB (1024ull * 1024)

static void emit(uint8_t *at, const uint32_t *words, size_t n) {
    for (size_t i = 0; i < n; i++) overwrite(at, 4 * i, words[i]);
}

// Builds `code` with its relocations at `base` in the JIT region, extended with stubs if it takes
// them, and applies every relocation as the linker would. Returns the code's new size.
static size_t place_code(uint8_t *region, uint64_t offset, const uint32_t *words, size_t n,
                         const Relocation *rs, size_t nr, bool stub, size_t *nrel_out) {
    uint8_t bytes[512];
    Relocation out[64];
    size_t size = 4 * n, nout = nr;
    emit(bytes, words, n);
    memcpy(out, rs, nr * sizeof *rs);
    if (stub) {
        CHECK(takes_stubs(size, rs, nr), "takes stubs");
        size = extended(bytes, size, rs, nr, out, &nout);
    }
    uint64_t base = (uint64_t)(region + offset);
    for (size_t i = 0; i < nout; i++) apply(&out[i], bytes, base, (uint64_t)region + out[i].target);
    memcpy(region + offset, bytes, size);
    *nrel_out = nout;
    return size;
}

static void run_stubs(void) {
    size_t len = 256 * MiB;
    uint8_t *region = mmap(NULL, len, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON | MAP_JIT, -1, 0);
    if (region == MAP_FAILED) { perror("mmap MAP_JIT"); failures++; return; }
    pthread_jit_write_protect_np(0);

    // Targets (offsets in the region; the relocation targets below are offsets too).
    const uint64_t FAR42 = 200 * MiB, FAR77 = 200 * MiB + 64, MID55 = 64 * MiB, NEAR66 = 512 * 1024;
    const uint64_t BACK88 = 1 * MiB + 4096; // behind the code below, which sits at 130 MiB
    uint32_t ret42[] = {0xD2800540, 0xD65F03C0}; // mov x0, #42; ret
    uint32_t ret77[] = {0xD28009A0, 0xD65F03C0}; // mov x0, #77
    uint32_t ret55[] = {0xD28006E0, 0xD65F03C0}; // mov x0, #55
    uint32_t ret66[] = {0xD2800840, 0xD65F03C0}; // mov x0, #66
    uint32_t ret88[] = {0xD2800B00, 0xD65F03C0}; // mov x0, #88
    emit(region + FAR42, ret42, 2);
    emit(region + FAR77, ret77, 2);
    emit(region + MID55, ret55, 2);
    emit(region + NEAR66, ret66, 2);
    emit(region + BACK88, ret88, 2);

    // A: stp x29, x30, [sp, #-16]!; bl T; ldp x29, x30, [sp], #16; ret
    uint32_t call[] = {0xA9BF7BFD, 0x94000000, 0xA8C17BFD, 0xD65F03C0};
    // B: cmp x0, #5; b.eq T; mov x0, #1; ret
    uint32_t cond[] = {0xF100141F, 0x54000000, 0xD2800020, 0xD65F03C0};

    struct { const char *what; uint64_t at; uint32_t *w; enum Kind k; uint64_t target; uint64_t arg; uint64_t want; bool far; } cases[] = {
        {"bl 200 MiB away through a stub", 0, call, Branch26, FAR42, 0, 42, true},
        {"b.eq 200 MiB away through a stub", 4096, cond, Cond19, FAR77, 5, 77, true},
        {"b.eq not taken", 4096, cond, Cond19, FAR77, 6, 1, true},
        {"bl 64 MiB away, direct though stubbed", 8192, call, Branch26, MID55, 0, 55, false},
        {"b.eq 508 KiB away, direct though stubbed", 12288, cond, Cond19, NEAR66, 5, 66, false},
        {"bl 129 MiB back through a stub", 130 * MiB, call, Branch26, BACK88, 0, 88, true},
        {"b.eq 129 MiB back through a stub", 130 * MiB + 4096, cond, Cond19, BACK88, 5, 88, true},
    };
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        Relocation r = {4, field(cases[i].k, 0), cases[i].target};
        size_t nrel;
        size_t size = place_code(region, cases[i].at, cases[i].w, 4, &r, 1, true, &nrel);
        CHECK(size == 16 + 12 && nrel == 2, "%s: one 12-byte stub", cases[i].what);
        // Did the branch go to the stub (far) or to the target (near)?
        uint32_t w = read(region + cases[i].at, 4);
        int64_t d = cases[i].k == Branch26 ? ((int64_t)((int32_t)(w << 6) >> 6)) * 4 : ((int64_t)((int32_t)(w << 8) >> 13)) * 4;
        int64_t to_stub = 16 - 4;
        int64_t to_target = (int64_t)cases[i].target - (int64_t)(cases[i].at + 4);
        CHECK(d == (cases[i].far ? to_stub : to_target), "%s: branch distance %lld", cases[i].what, (long long)d);
        sys_icache_invalidate(region + cases[i].at, size);
    }
    sys_icache_invalidate(region, len);
    pthread_jit_write_protect_np(1);
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        fn f = (fn)(void *)(region + cases[i].at);
        uint64_t got = f(cases[i].arg);
        CHECK(got == cases[i].want, "%s: returned %llu, want %llu", cases[i].what,
              (unsigned long long)got, (unsigned long long)cases[i].want);
        printf("  ran: %-44s -> %llu\n", cases[i].what, (unsigned long long)got);
    }
    munmap(region, len);
}

int main(int argc, char **argv) {
    for (int i = 1; i < argc; i++) vectors(argv[i]);
    units();
    run_stubs();
    printf("%d checks, %d failures\n", checks, failures);
    return failures != 0;
}
