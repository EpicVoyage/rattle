// C reference of the arm64 object::Field kinds added in P3.5 (compiler/backend/object/src/relocation.rt
// and stubs.rt). Each function mirrors the Rattle code of the same name, with the same arithmetic
// (division and remainder by powers of two on u64), so that a bug in one shows in the other.
//
// It is a library: test.c includes it.

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define MAX_OFFSET ((uint64_t)INT32_MAX)

// relocation.rt constants
#define BRANCH_REACH (((uint64_t)1 << 27) - 4)
#define CONDITION_REACH (((uint64_t)1 << 20) - 4)
#define PAGE_REACH (((uint64_t)1 << 32) - 4096)

#define BRANCH_KEEP 0xFC000000u
#define CONDITION_KEEP 0xFF00001Fu
#define ADRP_KEEP 0x9F00001Fu
#define LOW12_KEEP 0xFFC003FFu
#define MOVE_KEEP 0xFFE0001Fu

// Tags are the encode/decode tags in relocation.rt.
enum Kind {
    Near = 0, FarLow = 1, FarHigh = 2, WordLow = 3, WordHigh = 4, Address = 5, NearOrStub = 6,
    AddressOrStub = 7,
    Branch26 = 8, Cond19 = 9, AdrpAdd = 10, AdrpLdr = 11, MovWide = 12, Abs64 = 13,
    Branch26OrStub = 14, Cond19OrStub = 15,
};

typedef struct {
    enum Kind kind;
    uint32_t arg; // the register of Address, or the gap of an ...OrStub
} Field;

static Field field(enum Kind kind, uint32_t arg) { Field f = {kind, arg}; return f; }

static uint32_t width(Field f) {
    switch (f.kind) {
    case Address: case AddressOrStub: return 7;
    case AdrpAdd: case AdrpLdr: case Abs64: return 8;
    case MovWide: return 16;
    default: return 4;
    }
}

static uint64_t reach(Field f) {
    switch (f.kind) {
    case Near: case Address: return MAX_OFFSET;
    case Branch26: return BRANCH_REACH;
    case Cond19: return CONDITION_REACH;
    case AdrpAdd: case AdrpLdr: case Branch26OrStub: case Cond19OrStub: return PAGE_REACH;
    default: return UINT64_MAX;
    }
}

static bool is_a64(Field f) { return f.kind >= Branch26; }
static bool is_x86(Field f) { return !is_a64(f) && f.kind != WordLow && f.kind != WordHigh; }
static bool is_near(Field f) {
    return f.kind == Near || f.kind == Address || f.kind == Branch26 || f.kind == Cond19;
}

static uint64_t pages(uint64_t place, uint64_t target) {
    return (target / 4096 - place / 4096) % ((uint64_t)1 << 21);
}

static uint32_t value(Field f, uint64_t place, uint64_t target) {
    uint64_t distance = target - place;
    uint64_t v;
    switch (f.kind) {
    case Near: case NearOrStub: v = distance - 4; break;
    case Address: case AddressOrStub: v = distance - 7; break;
    case FarLow: v = (distance - 4) % ((uint64_t)1 << 31); break;
    case FarHigh: v = (distance + 10) / ((uint64_t)1 << 31); break;
    case WordLow: v = distance; break;
    case WordHigh: v = (distance + 4) / ((uint64_t)1 << 32); break;
    case Branch26: case Branch26OrStub: v = distance / 4 % ((uint64_t)1 << 26); break;
    case Cond19: case Cond19OrStub: v = distance / 4 % ((uint64_t)1 << 19); break;
    case AdrpAdd: case AdrpLdr: v = pages(place, target); break;
    case MovWide: v = target % ((uint64_t)1 << 16); break;
    case Abs64: v = target; break;
    default: v = 0;
    }
    return (uint32_t)(v % ((uint64_t)1 << 32));
}

static uint32_t read(const uint8_t *bytes, size_t offset) {
    return (uint32_t)bytes[offset] | (uint32_t)bytes[offset + 1] << 8 |
           (uint32_t)bytes[offset + 2] << 16 | (uint32_t)bytes[offset + 3] << 24;
}

static void overwrite(uint8_t *bytes, size_t offset, uint32_t word) {
    for (int i = 0; i < 4; i++) bytes[offset + i] = (uint8_t)(word >> (8 * i));
}

static void patch(uint8_t *bytes, size_t offset, uint32_t keep, uint32_t bits) {
    uint32_t word = read(bytes, offset);
    overwrite(bytes, offset, (word & keep) | (bits & ~keep));
}

static uint32_t page_bits(uint32_t pages) {
    return pages % 4 * ((uint32_t)1 << 29) + pages / 4 % ((uint32_t)1 << 19) * 32;
}

static uint64_t close_or(uint64_t place, uint64_t target, uint64_t half, uint32_t gap) {
    uint64_t distance = target - place;
    if (distance + half < 2 * half) return distance;
    return gap;
}

static uint64_t access_size(uint32_t word) {
    uint32_t size = word / ((uint32_t)1 << 30);
    bool is_vector = word / ((uint32_t)1 << 26) % 2 == 1;
    bool is_wide = word / ((uint32_t)1 << 23) % 2 == 1;
    switch (size) {
    case 0: return is_vector && is_wide ? 16 : 1;
    case 1: return 2;
    case 2: return 4;
    default: return 8;
    }
}

// x86 is_close, for NearOrStub / AddressOrStub.
static bool is_close(uint64_t place, uint64_t w, uint64_t target) {
    uint64_t distance = target - place - w;
    return distance + (uint64_t)INT32_MAX < (uint64_t)UINT32_MAX;
}

// fill in relocation.rt. Only the arm64 kinds and the plain x86 ones are mirrored.
static void fill(uint8_t *bytes, Field f, size_t offset, uint64_t place, uint64_t target) {
    uint32_t v = value(f, place, target);
    switch (f.kind) {
    case Address: overwrite(bytes, offset + 3, v); break;
    case NearOrStub: overwrite(bytes, offset, is_close(place, 4, target) ? v : f.arg); break;
    case AddressOrStub:
        if (is_close(place, 7, target)) overwrite(bytes, offset + 3, v);
        else { overwrite(bytes, offset, 0xE9); overwrite(bytes, offset + 1, f.arg); }
        break;
    case Branch26: patch(bytes, offset, BRANCH_KEEP, v); break;
    case Cond19: patch(bytes, offset, CONDITION_KEEP, v * 32); break;
    case Branch26OrStub: {
        uint64_t distance = close_or(place, target, (uint64_t)1 << 27, f.arg);
        patch(bytes, offset, BRANCH_KEEP, (uint32_t)(distance / 4 % ((uint64_t)1 << 26)));
        break;
    }
    case Cond19OrStub: {
        uint64_t distance = close_or(place, target, (uint64_t)1 << 20, f.arg);
        patch(bytes, offset, CONDITION_KEEP, (uint32_t)(distance / 4 % ((uint64_t)1 << 19) * 32));
        break;
    }
    case AdrpAdd:
        patch(bytes, offset, ADRP_KEEP, page_bits(v));
        patch(bytes, offset + 4, LOW12_KEEP, (uint32_t)(target % 4096 * 1024));
        break;
    case AdrpLdr: {
        patch(bytes, offset, ADRP_KEEP, page_bits(v));
        uint64_t size = access_size(read(bytes, offset + 4));
        patch(bytes, offset + 4, LOW12_KEEP, (uint32_t)(target % 4096 / size * 1024));
        break;
    }
    case MovWide:
        patch(bytes, offset, MOVE_KEEP, (uint32_t)(target % ((uint64_t)1 << 16) * 32));
        patch(bytes, offset + 4, MOVE_KEEP, (uint32_t)(target / ((uint64_t)1 << 16) % ((uint64_t)1 << 16) * 32));
        patch(bytes, offset + 8, MOVE_KEEP, (uint32_t)(target / ((uint64_t)1 << 32) % ((uint64_t)1 << 16) * 32));
        patch(bytes, offset + 12, MOVE_KEEP, (uint32_t)(target / ((uint64_t)1 << 48) * 32));
        break;
    case Abs64:
        for (int i = 0; i < 8; i++) bytes[offset + i] = (uint8_t)(target >> (8 * i));
        break;
    default: overwrite(bytes, offset, v); break;
    }
}

// Relocation::apply
typedef struct {
    uint32_t offset;
    Field field;
    uint64_t target; // an address here, a Symbol in Rattle
} Relocation;

static void apply(const Relocation *r, uint8_t *bytes, uint64_t base, uint64_t target_address) {
    fill(bytes, r->field, r->offset, base + r->offset, target_address);
}

// ---- Encode / decode (relocation.rt `impl Encode for Field`): tag byte, then a u32 if it has one.
// Rattle's u32 encoding is its own; here it is 4 little-endian bytes, which is enough to check that
// the tag table round-trips and that each tag has the payload that decode expects.
static size_t encode_field(Field f, uint8_t *out) {
    out[0] = (uint8_t)f.kind;
    switch (f.kind) {
    case Address: out[1] = (uint8_t)f.arg; return 2;
    case NearOrStub: case AddressOrStub: case Branch26OrStub: case Cond19OrStub:
        overwrite(out, 1, f.arg); return 5;
    default: return 1;
    }
}

static bool decode_field(const uint8_t *in, Field *f, size_t *used) {
    uint8_t tag = in[0];
    if (tag > 15) return false;
    f->kind = (enum Kind)tag;
    f->arg = 0;
    *used = 1;
    switch (f->kind) {
    case Address: f->arg = in[1]; *used = 2; break;
    case NearOrStub: case AddressOrStub: case Branch26OrStub: case Cond19OrStub:
        f->arg = read(in, 1); *used = 5; break;
    default: break;
    }
    return true;
}

// ---- stubs.rt, arm64 part
#define LARGEST_STUB 32
static const uint32_t FAR_BRANCH[3] = {0x90000010, 0x91000210, 0xD61F0200};

static bool suit_a64_stubs(const Relocation *rs, size_t n, uint64_t size, uint64_t most) {
    bool x86 = false, a64 = false;
    for (size_t i = 0; i < n; i++) {
        Field f = rs[i].field;
        if (f.kind == Near || f.kind == Address) x86 = true;
        else if (f.kind == Branch26 || f.kind == Cond19) {
            if (most - rs[i].offset > reach(f)) return false;
            a64 = true;
        }
    }
    return !a64 || (!x86 && size % 4 == 0);
}

// suit_stubs (order and suits_stub) for arm64-only code: Address(rsp) is the only x86 refusal.
static bool suit_stubs(const Relocation *rs, size_t n, uint64_t size) {
    uint64_t from = 0;
    for (size_t i = 0; i < n; i++) {
        if (from > rs[i].offset) return false;
        if (rs[i].field.kind == Address && !(rs[i].field.arg < 16 && rs[i].field.arg != 4)) return false;
        from = rs[i].offset + width(rs[i].field);
    }
    return from <= size;
}

static bool has_near(const Relocation *rs, size_t n) {
    bool found = false;
    for (size_t i = 0; i < n; i++) found |= is_near(rs[i].field);
    return found;
}

static bool takes_stubs(size_t size, const Relocation *rs, size_t n) {
    unsigned __int128 most = (unsigned __int128)size + (unsigned __int128)LARGEST_STUB * n;
    return has_near(rs, n) && most <= MAX_OFFSET && suit_stubs(rs, n, size) &&
           suit_a64_stubs(rs, n, size, (uint64_t)most);
}

// extended() for arm64-only code. `bytes` must have room for size + 12 * n. Returns the new size;
// writes the relocations (to_stubs ++ in_stubs) to `out`, of which there are *nout.
static size_t extended(uint8_t *bytes, size_t size, const Relocation *rs, size_t n, Relocation *out,
                       size_t *nout) {
    Relocation in_stubs[256];
    size_t nin = 0;
    for (size_t i = 0; i < n; i++) {
        uint32_t start = (uint32_t)size;
        Relocation to = rs[i];
        if (rs[i].field.kind == Branch26) to.field = field(Branch26OrStub, start - rs[i].offset);
        if (rs[i].field.kind == Cond19) to.field = field(Cond19OrStub, start - rs[i].offset);
        out[i] = to;
        if (rs[i].field.kind == Branch26 || rs[i].field.kind == Cond19) {
            Relocation part = {start, field(AdrpAdd, 0), rs[i].target};
            in_stubs[nin++] = part;
            for (int k = 0; k < 3; k++) { overwrite(bytes, size, FAR_BRANCH[k]); size += 4; }
        }
    }
    for (size_t i = 0; i < nin; i++) out[n + i] = in_stubs[i];
    *nout = n + nin;
    return size;
}

// ---- reach.rt check_batch_within, for one Code's relocations
static bool fits_within(const Relocation *rs, size_t n, uint64_t size) {
    for (size_t i = 0; i < n; i++)
        if (reach(rs[i].field) < size) return false;
    return true;
}
