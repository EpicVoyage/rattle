# Turns test.c's golden table (the G(...) lines) and clang's words (out/golden.got) into Rattle checks.
import re, struct, sys
src = open(sys.argv[1]).read()
got = open(sys.argv[2]).read().split()
body = src[src.index('static void test_golden'):src.index('// Constants and offsets end to end.')]
lines = re.findall(r'^\s*G\((.*), "([^"]*)"\);$', body, re.M)
enum = {}
def add(prefix, names, strip=''):
    for n in names: enum[n] = f'{prefix}::{n[len(strip):] if strip and n.startswith(strip) else n}'
add('Size', ['W', 'X'])
add('Arith', ['Add', 'Adds', 'Sub', 'Subs'])
add('Logic', ['And', 'Orr', 'Eor', 'Ands'])
add('Wide', ['Movn', 'Movz', 'Movk'])
add('Bitfield', ['Sbfm', 'Bfm', 'Ubfm'])
add('TwoSource', ['Udiv', 'Sdiv', 'Lslv', 'Lsrv', 'Asrv', 'Rorv'])
add('OneSource', ['Rbit', 'Rev16', 'Rev32', 'Rev', 'Clz', 'Cls'])
add('ThreeSource', ['Madd', 'Msub', 'Smaddl', 'Smsubl', 'Smulh', 'Umaddl', 'Umsubl', 'Umulh'])
add('Select', ['Csel', 'Csinc', 'Csinv', 'Csneg'])
add('Cond', 'Eq Ne Hs Lo Mi Pl Vs Vc Hi Ls Ge Lt Gt Le Al Nv'.split())
add('Shift', ['Lsl', 'Lsr', 'Asr', 'Ror'])
add('Extend', 'Uxtb Uxth Uxtw Uxtx Sxtb Sxth Sxtw Sxtx'.split())
add('Jump', ['Br', 'Blr', 'Ret'])
add('Trap', ['Svc', 'Hvc', 'Brk', 'Hlt'])
add('Barrier', ['Dsb', 'Dmb', 'Isb'])
add('Access', 'Store Load LoadSigned64 LoadSigned32 StoreVector LoadVector'.split())
add('Bytes', 'One Two Four Eight Sixteen'.split())
add('Index', 'IndexUxtw IndexLsl IndexSxtw IndexSxtx'.split(), 'Index')
add('PairIndex', 'PairOffset PairPre PairPost'.split(), 'Pair')
add('Literal', 'LitW LitX LitSw LitS LitD LitQ'.split(), 'Lit')
add('Atomic', 'AtomAdd AtomClr AtomEor AtomSet AtomSmax AtomSmin AtomUmax AtomUmin AtomSwp'.split(), 'Atom')
add('FloatTwo', 'FMul FDiv FAdd FSub FMax FMin FMaxNm FMinNm FNmul'.split(), 'F')
add('FloatOne', 'FMov FAbs FNeg FSqrt FToS FToD FRoundN FRoundP FRoundM FRoundZ FRoundA FRoundX FRoundI'.split(), 'F')
add('FloatThree', 'FMadd FMsub FNmadd FNmsub'.split(), 'F')
add('Convert', 'Scvtf Ucvtf Fcvtzs Fcvtzu Fcvtns Fcvtas Fcvtms Fcvtps ToGeneral FromGeneral'.split())
enum['FS'] = 'Float::S'; enum['FD'] = 'Float::D'
for c in 'ISHLD ISHST ISH SY NZCV FPCR FPSR TPIDR_EL0 CNTVCT_EL0'.split(): enum[c] = 'branch::' + c
fns = {}
for m, names in {
    'data': 'arith_imm logic_imm move_wide bitfield extr lsl_imm lsr_imm asr_imm ror_imm ubfx sbfx bfi adr adrp logic_reg arith_reg arith_ext carry two_source one_source three_source mul select_ cset csetm cond_compare mov_reg mov_sp cmp_reg',
    'branch': 'branch branch_cond compare_branch test_branch branch_reg ret exception udf hint nop barrier system_read system_write',
    'memory': 'load_store_scaled load_store_unscaled load_store_post load_store_pre load_store_reg load_literal pair load_acquire store_release load_exclusive store_exclusive compare_swap atomic',
    'float': 'float_two float_one float_compare float_select float_three float_imm convert move_high count_bytes add_bytes vector_orr vector_eor vector_zero insert_d extract_d',
}.items():
    for n in names.split(): fns[n] = f'{m}::{n.rstrip("_")}'
def conv(expr):
    expr = re.sub(r'f8\(([-0-9.]+)\)', lambda m: 'f8(0x%016X)' % struct.unpack('<Q', struct.pack('<d', float(m.group(1))))[0], expr)
    def tok(m):
        w = m.group(0)
        after = expr[m.end():m.end() + 1]
        if after == '(' and w in fns: return fns[w]
        if after != '(' and w in enum: return enum[w]
        return w
    out = re.sub(r'\b[A-Za-z_][A-Za-z_0-9]*\b', tok, expr)
    out = re.sub(r'0x([0-9A-Fa-f]+)ull', r'0x\1', out)
    return out
assert len(lines) <= len(got), (len(lines), len(got))
checks = []
for i, (expr, text) in enumerate(lines):
    checks.append(f'    // {text}\n    check(&mut bad, {conv(expr)}, 0x{got[i].upper()});')
print(f'''// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! The encoder's golden words, as clang assembled them, and its properties: all 5,334 bitmask patterns,
//! 100,000 constants through `imm::materialize` (run on a model of MOVZ, MOVN, MOVK and ORR), and the
//! offset forms over ±2^31. It needs only core, so it can be built by stage0. It exits with 42 when all
//! hold, and otherwise with the number of the first group that failed.
//!
//! Generated from the C reference's table by scratch gen_app.py; the words are clang's.

use arm64_encode::branch::{{Barrier, Jump, Trap}};
use arm64_encode::data::{{Arith, Bitfield, Logic, OneSource, Select, ThreeSource, TwoSource, Wide}};
use arm64_encode::float::{{Convert, FloatOne, FloatThree, FloatTwo}};
use arm64_encode::imm::Offset;
use arm64_encode::memory::{{Access, Atomic, Bytes, Index, Literal, PairIndex}};
use arm64_encode::{{Cond, Extend, Float, SP, Shift, Size, ZR, branch, data, float, imm, memory}};

fn check(bad: &mut u32, got: u32, want: u32) {{
    if got != want {{
        *bad += 1;
    }}
}}

fn some(field: Option<u32>) -> u32 {{
    match field {{
        Some(it) => it,
        None => 0xFFFF_FFFF,
    }}
}}

fn ar(value: u64) -> u32 {{
    some(imm::arith(value))
}}

fn bm(value: u64, s: Size) -> u32 {{
    some(imm::bitmask(value, s))
}}

fn b26(offset: i64) -> u32 {{
    some(imm::branch26(offset))
}}

fn b19(offset: i64) -> u32 {{
    some(imm::branch19(offset))
}}

fn b14(offset: i64) -> u32 {{
    some(imm::branch14(offset))
}}

fn ad(offset: i64) -> u32 {{
    some(imm::adr(offset))
}}

fn i9(offset: i64) -> u32 {{
    imm::signed_field(offset, 9)
}}

fn p7(offset: i64, b: Bytes) -> u32 {{
    some(imm::pair(offset, b))
}}

fn f8(bits: u64) -> u32 {{
    some(imm::float8(bits))
}}

''')
# Short functions: stage0's lowering grows with the square of a function's length.
groups = [checks[i:i + 30] for i in range(0, len(checks), 30)]
for n, group in enumerate(groups):
    print(f'fn golden_{n}() -> u32 {{\n    let mut bad = 0;\n' + '\n'.join(group) + '\n    bad\n}\n')
print(f'/// How many of the {len(lines)} words differ from clang\'s.')
print('fn golden() -> u32 {\n    ' + ' + '.join(f'golden_{n}()' for n in range(len(groups))) + '\n}\n')
print(open(sys.argv[3]).read())
