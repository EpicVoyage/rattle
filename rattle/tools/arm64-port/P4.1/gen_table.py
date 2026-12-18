#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""Ground truth for P4.1: where Apple's arm64 C convention puts each argument and result.

gen_table.py OUT_DIR [TABLE_JSON]

It writes OUT_DIR/probes.c, compiles it natively with `clang -target arm64-apple-macos13 -S -O1`, and reads
the assembly back with a small symbolic interpreter. For each signature there are two probes:

- callee: `void a_N(T0 p0, ..)` stores each parameter into its own global, so the asm shows where each byte
  of each parameter was read from (x/v register, stack offset, or through a pointer: by reference);
- caller: `void k_N(void) { f_N(G0, ..); }` loads each argument from a global and calls an extern f_N, so the
  asm shows where the caller put it, and how a small integer was extended.

A result has the same two: `T r_N(void) { return G; }` and `void q_N(void) { G = f_N(); }`. A variadic
signature has only the caller probe. A row's `agree` is whether both probes said the same. Nothing here is
assumed about the convention: every location in the table is read from clang's output.
"""

import json
import os
import re
import subprocess
import sys

# ---- Types: C spelling, size, align, and the leaves (offset, size, kind) the Rattle side classifies from.
# kind: 'f' float, 'i' signed integer, 'u' unsigned integer, 'b' bool, 'p' pointer.

SCALARS = {
    "char": ("char", 1, 1, "i"),  # signed on Apple arm64
    "schar": ("signed char", 1, 1, "i"),
    "uchar": ("unsigned char", 1, 1, "u"),
    "short": ("short", 2, 2, "i"),
    "ushort": ("unsigned short", 2, 2, "u"),
    "bool": ("_Bool", 1, 1, "b"),
    "int": ("int", 4, 4, "i"),
    "uint": ("unsigned", 4, 4, "u"),
    "long": ("long", 8, 8, "i"),
    "ulong": ("unsigned long", 8, 8, "u"),
    "i128": ("__int128", 16, 16, "i"),
    "float": ("float", 4, 4, "f"),
    "double": ("double", 8, 8, "f"),
    "ptr": ("void *", 8, 8, "p"),
    "cmpfn": ("cmpfn", 8, 8, "p"),  # typedef int (*cmpfn)(const void *, const void *)
}

# Structs: name -> list of (field C decl, type name or nested struct, count)
STRUCTS = {
    "DL": [("double", 1), ("long", 1)],
    "LD": [("long", 1), ("double", 1)],
    "F1": [("float", 1)],
    "F2": [("float", 2)],
    "F3": [("float", 3)],
    "F4": [("float", 4)],
    "D1": [("double", 1)],
    "D2": [("double", 2)],
    "D3": [("double", 3)],
    "D4": [("double", 4)],
    "FA2": [("float", "array2")],
    "NF3": [("F2", 1), ("float", 1)],
    "FD": [("float", 1), ("double", 1)],
    "F5": [("float", 5)],
    "D5": [("double", "array5")],
    "L3": [("long", 3)],
    "C3": [("char", 3)],
    "I2": [("int", 2)],
    "I3": [("int", 3)],
    "CD": [("char", 1), ("double", 1)],
    "S1": [("short", 1)],
    "TU": [("int", 1), ("union_fi", 1)],
    "A16": [("i128", 1)],
    "P2": [("ptr", 2)],
}


def layout(name):
    """(size, align, leaves) for a type name."""
    if name in SCALARS:
        _, size, align, kind = SCALARS[name]
        return size, align, [(0, size, kind)]
    if name == "union_fi":  # union { float f; int i; }
        return 4, 4, [(0, 4, "f"), (0, 4, "i")]
    offset, align, leaves = 0, 1, []
    for member, count in STRUCTS[name]:
        n = count if isinstance(count, int) else int(count[len("array"):])
        size, malign, mleaves = layout(member)
        for _ in range(n):
            offset = (offset + malign - 1) // malign * malign
            leaves += [(offset + o, s, k) for (o, s, k) in mleaves]
            offset += size
        align = max(align, malign)
    return (offset + align - 1) // align * align, align, leaves


def c_struct(name):
    fields, index = [], 0
    for member, count in STRUCTS[name]:
        spelled = "union { float f; int i; }" if member == "union_fi" else c_type(member)
        if isinstance(count, str):
            fields.append(f"{spelled} m{index}[{count[len('array'):]}];")
            index += 1
        else:
            for _ in range(count):
                fields.append(f"{spelled} m{index};")
                index += 1
    return f"typedef struct {{ {' '.join(fields)} }} {name};"


def c_type(name):
    return SCALARS[name][0] if name in SCALARS else name


# ---- Signatures: (id, result type or None, [argument types], variadic tail or None).
# For a variadic one, the list holds the named parameters and the tail the (promoted) variadic arguments.

L8, D8 = ["long"] * 8, ["double"] * 8
SIGNATURES = [
    ("char", None, ["char"], None),
    ("schar", None, ["schar"], None),
    ("uchar", None, ["uchar"], None),
    ("short", None, ["short"], None),
    ("ushort", None, ["ushort"], None),
    ("bool", None, ["bool"], None),
    ("ints", None, ["int", "uint", "long", "ulong", "ptr"], None),
    ("floats", None, ["float", "double"], None),
    ("long9", None, ["long"] * 9, None),
    ("double9", None, ["double"] * 9, None),
    ("float9", None, ["float"] * 9, None),
    ("mixed14", None, ["int", "double", "char", "float", "short", "long", "int", "double", "char", "uchar",
                       "short", "int", "long", "bool"], None),
    ("packed_ints", None, L8 + ["char", "short", "char", "int", "bool", "long"], None),
    ("packed_floats", None, D8 + ["float", "double", "float", "float"], None),
    ("DL", None, ["DL"], None),
    ("LD", None, ["LD"], None),
    ("F1", None, ["F1"], None),
    ("F2", None, ["F2"], None),
    ("F3", None, ["F3"], None),
    ("F4", None, ["F4"], None),
    ("D1", None, ["D1"], None),
    ("D2", None, ["D2"], None),
    ("D3", None, ["D3"], None),
    ("D4", None, ["D4"], None),
    ("FA2", None, ["FA2"], None),
    ("NF3", None, ["NF3"], None),
    ("FD", None, ["FD"], None),
    ("F5", None, ["F5"], None),
    ("D5", None, ["D5"], None),
    ("L3", None, ["L3"], None),
    ("C3", None, ["C3"], None),
    ("I2", None, ["I2"], None),
    ("I3", None, ["I3"], None),
    ("CD", None, ["CD"], None),
    ("S1", None, ["S1"], None),
    ("TU", None, ["TU"], None),
    ("A16", None, ["A16"], None),
    ("P2", None, ["P2"], None),
    ("int_i128", None, ["int", "i128"], None),
    ("long7_i128_long", None, ["long"] * 7 + ["i128", "long"], None),
    ("long7_DL_long", None, ["long"] * 7 + ["DL", "long"], None),
    ("long8_L3", None, L8 + ["L3"], None),
    ("double6_D3_double", None, ["double"] * 6 + ["D3", "double"], None),
    ("double8_F2", None, D8 + ["F2"], None),
    ("long8_C3_C3", None, L8 + ["C3", "C3"], None),
    ("long8_I2_char_I3", None, L8 + ["I2", "char", "I3"], None),
    ("long8_char_F2_short", None, L8 + ["char", "S1", "short"], None),
    ("D4_D4_double", None, ["D4", "D4", "double"], None),
    ("F2_long_D2_int_FD", None, ["F2", "long", "D2", "int", "FD"], None),
    ("L3_L3_long", None, ["L3", "L3", "long"], None),
    ("double8_D2_float", None, D8 + ["D2", "float"], None),
    ("long8_A16_char", None, L8 + ["char", "A16"], None),
    ("int_A16", None, ["int", "A16"], None),
    ("long8_char_i128", None, L8 + ["char", "i128"], None),
    ("double8_F3_float", None, D8 + ["F3", "float"], None),
    ("double8_float_F2", None, D8 + ["float", "F2"], None),
    ("double8_F1_float", None, D8 + ["F1", "float"], None),
    ("double8_float_D1", None, D8 + ["float", "D1"], None),
    ("long8_char_I2", None, L8 + ["char", "I2"], None),
    ("double7_F2_float", None, ["double"] * 7 + ["F2", "float"], None),
    ("long6_LD_C3_long", None, ["long"] * 6 + ["LD", "C3", "long"], None),
    ("cmp", "int", ["ptr", "ptr"], None),
    ("qsort", None, ["ptr", "ulong", "ulong", "cmpfn"], None),
    # Results.
    ("ret_char", "char", [], None),
    ("ret_uchar", "uchar", [], None),
    ("ret_short", "short", [], None),
    ("ret_ushort", "ushort", [], None),
    ("ret_bool", "bool", [], None),
    ("ret_int", "int", [], None),
    ("ret_long", "long", [], None),
    ("ret_float", "float", [], None),
    ("ret_double", "double", [], None),
    ("ret_ptr", "ptr", [], None),
    ("ret_i128", "i128", [], None),
    ("ret_DL", "DL", [], None),
    ("ret_LD", "LD", [], None),
    ("ret_F2", "F2", [], None),
    ("ret_F3", "F3", [], None),
    ("ret_D4", "D4", [], None),
    ("ret_FD", "FD", [], None),
    ("ret_C3", "C3", [], None),
    ("ret_I3", "I3", [], None),
    ("ret_A16", "A16", [], None),
    ("ret_L3", "L3", [], None),
    ("ret_D5", "D5", [], None),
    ("ret_F5", "F5", [], None),
    ("ret_L3_long", "L3", ["long"], None),
    ("ret_D4_D4", "D4", ["D4"], None),
    # Variadic: the named parameters, then the promoted variadic arguments.
    ("printf_int_double", "int", ["ptr"], ["int", "double"]),
    ("printf_mix", "int", ["ptr"], ["long", "int", "double", "ptr", "int"]),
    ("variadic_promoted", "int", ["int", "int"], ["int", "double", "int"]),
    ("variadic_DL", "int", ["ptr"], ["DL"]),
    ("variadic_int9", "int", ["ptr"], ["int"] * 9),
    ("variadic_L3", "int", ["ptr"], ["L3"]),
    ("variadic_double_named", "int", ["double"], ["double"]),
    ("variadic_F2", "int", ["ptr"], ["F2", "D2"]),
    ("variadic_D4", "int", ["ptr"], ["D4", "int"]),
    ("variadic_i128", "int", ["ptr"], ["int", "i128", "int", "A16"]),
    ("variadic_C3_S1", "int", ["ptr"], ["C3", "S1", "int"]),
]


def write_c(path):
    lines = ["typedef int (*cmpfn)(const void *, const void *);", ""]
    lines += [c_struct(name) for name in STRUCTS]
    lines.append("")
    for sig, result, args, tail in SIGNATURES:
        params = ", ".join(f"{c_type(t)} p{i}" for i, t in enumerate(args)) or "void"
        ret = c_type(result) if result else "void"
        # Callee probes (not for variadic ones).
        if tail is None:
            for i, t in enumerate(args):
                lines.append(f"{c_type(t)} G_{sig}_{i} = {{0}};")
            body = " ".join(f"G_{sig}_{i} = p{i};" for i in range(len(args)))
            if result:
                lines.append(f"{ret} GR_{sig} = {{0}};")
                body += f" return GR_{sig};"
            lines.append(f"{ret} a_{sig}({params}) {{ {body} }}")
        # Caller probes.
        actual = args + (tail or [])
        for i, t in enumerate(actual):
            lines.append(f"{c_type(t)} H_{sig}_{i} = {{0}};")
        proto = params + (", ..." if tail is not None else "")
        lines.append(f"extern {ret} f_{sig}({proto});")
        call = f"f_{sig}({', '.join(f'H_{sig}_{i}' for i in range(len(actual)))})"
        if result:
            lines.append(f"{ret} HR_{sig} = {{0}};")
            lines.append(f"void k_{sig}(void) {{ HR_{sig} = {call}; }}")
        else:
            lines.append(f"void k_{sig}(void) {{ {call}; }}")
        if result in ("char", "uchar", "short", "ushort", "bool"):
            lines.append(f"extern {ret} x_{sig}(void);")
            lines.append(f"long w_{sig}(void) {{ return x_{sig}(); }}")
        lines.append("")
    with open(path, "w") as out:
        out.write("\n".join(lines) + "\n")


# ---- The interpreter.

GPR = re.compile(r"^([xw])(\d+)$")
FPR = re.compile(r"^([qdshb])(\d+)$")
FWIDTH = {"q": 16, "d": 8, "s": 4, "h": 2, "b": 1}


def reg(name):
    """('x', n, width) or ('v', n, width) or ('sp',), or None."""
    name = name.strip().lower()
    if name in ("sp", "wsp"):
        return ("sp", 0, 8)
    if name in ("xzr", "wzr"):
        return ("zr", 0, 8 if name == "xzr" else 4)
    m = GPR.match(name)
    if m:
        return ("x", int(m.group(2)), 8 if m.group(1) == "x" else 4)
    m = FPR.match(name)
    if m:
        return ("v", int(m.group(2)), FWIDTH[m.group(1)])
    return None


def split_operands(text):
    parts, depth, cur = [], 0, ""
    for ch in text:
        if ch == "[":
            depth += 1
        if ch == "]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


def functions(asm):
    """name -> list of (op, operands)."""
    found, current = {}, None
    for raw in asm.splitlines():
        line = raw.split(";")[0].rstrip()
        if not line.strip():
            continue
        m = re.match(r"^(_[A-Za-z0-9_]+):", line)
        if m:
            current = m.group(1)
            found[current] = []
            continue
        if current is None or re.match(r"^\s*[.]", line) or re.match(r"^[A-Za-z0-9_]+:", line):
            continue
        m = re.match(r"^\s+([a-z][a-z0-9.]*)\s*(.*)$", line)
        if m:
            found[current].append((m.group(1), split_operands(m.group(2))))
    return found


class Machine:
    """Symbolic values: ('in', kind, n, byte) an incoming register's bytes; ('stk', off) incoming stack;
    ('mem', base, off) memory at a value; ('glob', g, off) a global's bytes; ('addr', g, off) its address;
    ('page', g); ('got', g); ('out', off) an address in the outgoing area (sp at the call); ('ret', kind, n, byte)
    a result register after a call; ('const', n)."""

    def __init__(self):
        self.r = {}
        for n in range(9):
            self.r[("x", n)] = ("in", "x", n, 0)
        for n in range(8):
            self.r[("v", n)] = ("in", "v", n, 0)
        self.ext = {}  # register -> how its last load extended it
        self.sp = 0  # sp relative to its value at entry
        self.stores = []  # (target value, width, source value, ext)
        self.calls = []  # (callee, registers, ext, sp)
        self.at_ret = None

    def get(self, name):
        r = reg(name)
        if r is None:
            return ("unknown", name)
        if r[0] == "sp":
            return ("sp", self.sp)
        if r[0] == "zr":
            return ("const", 0)
        return self.r.get((r[0], r[1]), ("unknown", name))

    def set(self, name, value, ext=None):
        r = reg(name)
        if r and r[0] in ("x", "v"):
            self.r[(r[0], r[1])] = value
            self.ext[(r[0], r[1])] = ext

    def address(self, operand):
        """The value an address operand names, and any writeback: '[x9, #8]', '[x9, _g@PAGEOFF]', '[sp]'."""
        m = re.match(r"^\[([^\],]+)(?:,\s*([^\]]+))?\](!?)$", operand.strip())
        if not m:
            return None, None
        base, disp, pre = self.get(m.group(1)), (m.group(2) or "").strip(), m.group(3) == "!"
        off = 0
        if disp.startswith("#"):
            off = int(disp[1:], 0)
        elif "@GOTPAGEOFF" in disp:
            return ("gotentry", base), None
        elif "@PAGEOFF" in disp:
            g = re.match(r"^(\w+)@PAGEOFF(?:\+(\d+))?$", disp)
            extra = int(g.group(2)) if g.group(2) else 0
            if base[0] == "page":
                return ("addr", base[1], extra), None
            return ("unknown", disp), None
        elif disp:
            return ("unknown", disp), None
        return self.offset(base, off), ((m.group(1), off) if pre else None)

    @staticmethod
    def offset(base, off):
        if base[0] == "sp":
            return ("sp", base[1] + off)
        if base[0] == "addr":
            return ("addr", base[1], base[2] + off)
        if base[0] == "unknown":
            return base
        if base[0] == "ptr":
            return ("ptr", base[1], base[2] + off)
        return ("ptr", base, off)

    @staticmethod
    def loaded(addr):
        """What a load from this address gives."""
        if addr[0] == "sp":
            return ("stk", addr[1])
        if addr[0] == "addr":
            return ("glob", addr[1], addr[2])
        if addr[0] == "ptr":
            return ("mem", addr[1], addr[2])
        return ("unknown", addr)

    def step(self, op, ops):
        base_op = op.split(".")[0]
        if op in ("ldr", "ldur", "ldrb", "ldrh", "ldrsb", "ldrsh", "ldrsw", "ldurb", "ldurh", "ldursb",
                  "ldursh", "ldursw"):
            addr, wb = self.address(ops[1])
            if addr and addr[0] == "gotentry":
                page = addr[1]
                self.set(ops[0], ("addr", page[1], 0) if page[0] == "got" else ("unknown", ops))
                return
            post = len(ops) > 2
            if post:  # [sp], #16
                addr, _ = self.address(ops[1])
            width = {"b": 1, "h": 2, "sw": 4}.get(re.sub(r"^ldu?r(s?)", "", op).lstrip("s") or "-", None)
            sign = "s" in op[3:] or op.startswith("ldurs")
            dest = reg(ops[0])
            w = width or dest[2]
            self.set(ops[0], self.loaded(addr), (("s" if sign else "z"), w, dest[2]))
            self.writeback(ops, wb, post)
        elif op in ("ldp", "ldpsw"):
            addr, wb = self.address(ops[2])
            post = len(ops) > 3
            w = reg(ops[0])[2]
            self.set(ops[0], self.loaded(addr), ("z", w, w))
            self.set(ops[1], self.loaded(self.offset(addr, w) if addr else addr), ("z", w, w))
            self.writeback(ops[1:], wb, post)
        elif op in ("str", "stur", "strb", "strh", "sturb", "sturh"):
            addr, wb = self.address(ops[1])
            post = len(ops) > 2
            src = reg(ops[0])
            w = {"b": 1, "h": 2}.get(op[-1], src[2]) if op not in ("str", "stur") else src[2]
            self.stores.append((addr, w, self.get(ops[0]), self.ext.get((src[0], src[1]))))
            self.writeback(ops, wb, post)
        elif op == "stp":
            addr, wb = self.address(ops[2])
            post = len(ops) > 3
            src = reg(ops[0])
            w = src[2]
            self.stores.append((addr, w, self.get(ops[0]), self.ext.get((src[0], src[1]))))
            src2 = reg(ops[1])
            self.stores.append((self.offset(addr, w), w, self.get(ops[1]), self.ext.get((src2[0], src2[1]))))
            self.writeback(ops[1:], wb, post)
        elif op == "adrp":
            m = re.match(r"^(\w+)@(GOT)?PAGE$", ops[1])
            if m:
                self.set(ops[0], ("got" if m.group(2) else "page", m.group(1)))
            else:
                self.set(ops[0], ("unknown", ops))
        elif op == "add":
            d, a = ops[0], self.get(ops[1])
            if "@PAGEOFF" in ops[2]:
                self.set(d, ("addr", a[1], 0) if a[0] == "page" else ("unknown", ops))
            elif ops[2].startswith("#"):
                n = int(ops[2][1:], 0)
                if reg(d)[0] == "sp":
                    self.sp += n
                else:
                    self.set(d, self.offset(a, n))
            else:
                self.set(d, ("unknown", ops))
        elif op == "sub" and ops[2].startswith("#"):
            n = int(ops[2][1:], 0)
            if reg(ops[0])[0] == "sp":
                self.sp -= n
            else:
                self.set(ops[0], self.offset(self.get(ops[1]), -n))
        elif op == "orr" and len(ops) == 4 and ops[3].startswith("lsl #"):
            shift = int(ops[3][5:], 0)
            a, b = self.get(ops[1]), self.get(ops[2])
            if shift % 8 == 0:
                pieces = list(a[1]) if a[0] == "combo" else [(0, a)]
                pieces += [(byte + shift // 8, v) for byte, v in (b[1] if b[0] == "combo" else [(0, b)])]
                self.set(ops[0], ("combo", tuple(pieces)))
            else:
                self.set(ops[0], ("unknown", ops))
        elif op in ("mov", "fmov", "orr") and len(ops) == 2 or (op == "mov" and len(ops) == 2):
            src = ops[1]
            if src.startswith("#"):
                self.set(ops[0], ("const", int(src[1:].split()[0], 0)))
            else:
                r = reg(src)
                ext = self.ext.get((r[0], r[1])) if r and r[0] in ("x", "v") else None
                self.set(ops[0], self.get(src), ext)
        elif op in ("lsr", "ubfx", "asr", "sbfx") and len(ops) >= 3 and ops[2].startswith("#"):
            shift = int(ops[2][1:], 0)
            v = self.get(ops[1])
            if shift % 8 == 0 and v[0] in ("in", "stk", "glob", "mem", "ret"):
                v = v[:-1] + (v[-1] + shift // 8,)
                self.set(ops[0], v, ("part", shift // 8))
            else:
                self.set(ops[0], ("unknown", ops))
        elif op in ("sxtb", "sxth", "sxtw", "uxtb", "uxth"):
            self.set(ops[0], self.get(ops[1]), (op[0], {"b": 1, "h": 2, "w": 4}[op[-1]], reg(ops[0])[2]))
        elif op in ("and",) and ops[2] in ("#0x1", "#1"):
            self.set(ops[0], self.get(ops[1]), ("z", 1, reg(ops[0])[2]))
        elif op in ("bl", "b") and ops and ops[0].startswith("_"):
            regs = {k: v for k, v in self.r.items()}
            exts = {k: v for k, v in self.ext.items()}
            self.calls.append((ops[0], regs, exts, self.sp))
            for n in range(18):
                self.r[("x", n)] = ("ret", "x", n, 0)
                self.ext[("x", n)] = None
            for n in range(8):
                self.r[("v", n)] = ("ret", "v", n, 0)
                self.ext[("v", n)] = None
            if op == "b":
                self.at_ret = (dict(self.r), dict(self.ext))
        elif op == "ret":
            self.at_ret = (dict(self.r), dict(self.ext))
        elif op in ("blr", "br"):
            self.calls.append(("indirect", dict(self.r), dict(self.ext), self.sp))
        else:
            # Anything else (fcvt, arithmetic) leaves its destination unknown.
            if ops and reg(ops[0]) and reg(ops[0])[0] in ("x", "v"):
                self.set(ops[0], ("unknown", op))

    def writeback(self, ops, wb, post):
        if wb and wb[0].strip().lower() == "sp":
            self.sp += wb[1]
        if post and reg(ops[1].strip("[]").split(",")[0]) and reg(ops[1].strip("[]").split(",")[0])[0] == "sp":
            self.sp += int(ops[-1].lstrip("#"), 0)


def run(body):
    m = Machine()
    for op, ops in body:
        m.step(op, ops)
    return m


def location(value, byte=0):
    """A source value as a location string: x3, v0, stack+8, or None."""
    kind = value[0]
    if kind == "in":
        return f"{value[1]}{value[2]}", value[3] + byte
    if kind == "stk":
        return f"stack+{value[1] + byte}", 0
    return None, None


def callee_parts(m, glob):
    """Where each stored byte range of a global came from: [(from, size, where, byte)], and by-reference."""
    parts, byref = [], None
    for addr, w, src, ext in m.stores:
        if not addr or addr[0] != "addr" or addr[1] != glob:
            continue
        if src[0] == "mem":  # read through a pointer: by reference
            where, _ = location(src[1])
            byref = where or byref
            continue
        where, byte = location(src)
        parts.append((addr[2], w, where, byte))
    return merge(parts), byref


def merge(parts):
    """Joins ranges that continue each other in the same place."""
    parts = sorted(parts)
    out = []
    for frm, size, where, byte in parts:
        if out:
            pf, ps, pw, pb = out[-1]
            if pw == where and pf + ps == frm and (where is None or pb + ps == byte or where.startswith("stack")):
                out[-1] = (pf, ps + size, pw, pb)
                continue
        out.append((frm, size, where, byte))
    return out


def stack_where(where, byte):
    if where and where.startswith("stack+"):
        return f"stack+{int(where[6:]) + byte}" if byte else where
    return where


def as_parts(parts):
    return [{"from": f, "size": s, "in": stack_where(w, 0), **({"byte": b} if b and not w.startswith("stack") else {})}
            for (f, s, w, b) in parts]


def pieces(value):
    """(byte in the register, value) for a register's value, which may combine several."""
    return list(value[1]) if value[0] == "combo" else [(0, value)]


ARG_REGS = [("x", n) for n in range(8)] + [("v", n) for n in range(8)]


def caller_view(m, sig, count, callee):
    """For each argument: a byte map {value byte: (where, byte)}, by reference or not, and how a register was
    extended. A byte on the stack wins over a register that still holds it as a temporary."""
    calls = [c for c in m.calls if c[0] == callee]
    if not calls:
        return None
    _, regs, exts, sp = calls[-1]
    views = []
    for i in range(count):
        g = f"_H_{sig}_{i}"
        size = None
        stack, inreg, byref, ext = {}, {}, None, None
        for addr, w, src, e in m.stores:
            if not (addr and addr[0] == "sp"):
                continue
            off = addr[1] - sp
            if src[0] == "sp":  # a pointer to a copy, stored as a stack argument
                if any(a2 and a2[0] == "sp" and a2[1] == src[1] and s2[0] == "glob" and s2[1] == g
                       for a2, _, s2, _ in m.stores):
                    byref = f"stack+{off}"
                continue
            for byte, v in pieces(src):
                if v[0] == "glob" and v[1] == g and off >= 0:
                    width = (e[1] if e and e[0] in ("s", "z") and not src[0] == "combo" else w)
                    for k in range(min(width, w - byte)):
                        stack[v[2] + k] = (f"stack", off + byte + k)
        for (kind, n) in ARG_REGS:
            v = regs.get((kind, n))
            if v is None:
                continue
            if v[0] == "sp" and kind == "x":
                if any(a and a[0] == "sp" and a[1] == v[1] and s[0] == "glob" and s[1] == g
                       for a, _, s, _ in m.stores):
                    byref = f"x{n}"
                continue
            e = exts.get((kind, n))
            for byte, p in pieces(v):
                if p[0] == "glob" and p[1] == g:
                    width = e[1] if e and e[0] in ("s", "z") and v[0] != "combo" else None
                    if width is None:
                        width = 1 if v[0] == "combo" else (8 if kind == "x" else 8)
                    for k in range(width):
                        if p[2] + k not in stack:
                            inreg.setdefault(p[2] + k, (f"{kind}{n}", byte + k))
                    if e and e[0] in ("s", "z") and e[1] < 4:
                        ext = f"{'sign' if e[0] == 's' else 'zero'}-extended {e[1] * 8} to {e[2] * 8} bits"
        views.append({"bytes": {**inreg, **stack}, "byref": byref, "ext": ext})
    return views


def callee_bytes(parts):
    out = {}
    for frm, size, where, byte in parts:
        for k in range(size):
            if where and where.startswith("stack+"):
                out[frm + k] = ("stack", int(where[6:]) + byte + k)
            else:
                out[frm + k] = (where, byte + k)
    return out


def bytes_agree(a, b, size):
    common = [k for k in range(size) if k in a and k in b]
    return bool(common) and all(a[k] == b[k] for k in common)


def result_view(m, glob):
    """At `ret`: which result registers hold which bytes of `glob`, or stores through x8."""
    regs, exts = m.at_ret
    out, ext = {}, None
    for (kind, n), v in regs.items():
        if not (kind == "v" and n < 4 or kind == "x" and n < 2):
            continue
        e = exts.get((kind, n))
        for byte, p in pieces(v):
            if p[0] == "glob" and p[1] == glob:
                width = e[1] if e and e[0] in ("s", "z") and v[0] != "combo" else 1
                for k in range(width):
                    out.setdefault(p[2] + k, (f"{kind}{n}", byte + k))
                if e and e[0] in ("s", "z") and e[1] < 4:
                    ext = f"{'sign' if e[0] == 's' else 'zero'}-extended {e[1] * 8} to {e[2] * 8} bits"
    indirect = any(a and a[0] == "ptr" and a[1] == ("in", "x", 8, 0) and s[0] == "glob" and s[1] == glob
                   for a, _, s, _ in m.stores)
    return out, indirect, ext


def caller_result(m, sig, callee):
    """After the call: which result registers the caller stored into HR, and whether x8 pointed at a place
    that the result was then read from (or at HR itself)."""
    calls = [c for c in m.calls if c[0] == callee]
    if not calls:
        return None
    _, regs, _, _ = calls[-1]
    x8 = regs.get(("x", 8))
    out = {}
    from_frame = False
    for addr, w, src, _ in m.stores:
        if addr and addr[0] == "addr" and addr[1] == f"_HR_{sig}":
            for byte, p in pieces(src):
                if p[0] == "ret":
                    for k in range(w):
                        out.setdefault(addr[2] + byte + k, (f"{p[1]}{p[2]}", p[3] + k))
                if p[0] == "stk":
                    from_frame = True
    indirect = x8 is not None and (x8 == ("addr", f"_HR_{sig}", 0) or (x8[0] == "sp" and from_frame))
    return out, indirect


def regs_of(byte_map):
    return sorted(set(w for (w, _) in byte_map.values()), key=_reg_order)


def describe(t):
    size, align, leaves = layout(t)
    return {"type": t, "c": c_type(t), "size": size, "align": align,
            "leaves": [[o, s, k] for (o, s, k) in leaves]}


def build(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    c_path, s_path = os.path.join(out_dir, "probes.c"), os.path.join(out_dir, "probes.s")
    write_c(c_path)
    cmd = ["clang", "-target", "arm64-apple-macos13", "-S", "-O1", "-fno-asynchronous-unwind-tables", "-Wall",
           "-Wno-unused-variable", c_path, "-o", s_path]
    subprocess.run(cmd, check=True)
    # Sizes and alignments as clang has them, to check the Python layout above.
    sizes_c = os.path.join(out_dir, "sizes.c")
    with open(sizes_c, "w") as out:
        out.write("#include <stdio.h>\n#include <stddef.h>\ntypedef int (*cmpfn)(const void *, const void *);\n" + "\n".join(c_struct(n) for n in STRUCTS) + "\n")
        out.write("int main(void) {\n")
        for n in list(SCALARS) + list(STRUCTS):
            out.write(f'  printf("%s %zu %zu\\n", "{n}", sizeof({c_type(n)}), _Alignof({c_type(n)}));\n')
        out.write("  return 0;\n}\n")
    exe = os.path.join(out_dir, "sizes")
    subprocess.run(["clang", "-O1", sizes_c, "-o", exe], check=True)
    for line in subprocess.run([exe], check=True, capture_output=True, text=True).stdout.splitlines():
        n, size, align = line.split()
        assert layout(n)[:2] == (int(size), int(align)), (n, layout(n)[:2], size, align)

    asm = open(s_path).read()
    fns = functions(asm)
    rows, problems = [], []
    for sig, result, args, tail in SIGNATURES:
        row = {"id": sig, "variadic_from": len(args) if tail is not None else None,
               "result": describe(result) if result else None,
               "arguments": [describe(t) for t in args + (tail or [])],
               "symbol": f"_f_{sig}"}
        actual = args + (tail or [])
        caller = run(fns[f"_k_{sig}"])
        cview = caller_view(caller, sig, len(actual), f"_f_{sig}")
        if tail is None:
            callee = run(fns[f"_a_{sig}"])
        for i, t in enumerate(actual):
            arg = row["arguments"][i]
            cv = cview[i]
            cbytes = cv["bytes"]
            arg["caller"] = {"in": sorted(set(_where(w, b) for (w, b) in cbytes.values()), key=_loc_order),
                             **({"by_reference": cv["byref"]} if cv["byref"] else {}),
                             **({"extension": cv["ext"]} if cv["ext"] else {})}
            if tail is None:
                parts, byref = callee_parts(callee, f"_G_{sig}_{i}")
                arg["parts"] = as_parts(parts)
                if byref:
                    arg["by_reference"] = byref
                if byref or cv["byref"]:
                    agree = byref == cv["byref"]
                else:
                    agree = bytes_agree(callee_bytes(parts), cbytes, arg["size"])
                arg["agree"] = agree
                if not agree:
                    problems.append(f"{sig} arg {i}: callee {arg['parts']} {byref} caller {arg['caller']}")
                if any(p["in"] is None for p in arg["parts"]) or (not arg["parts"] and not byref and arg["size"]):
                    problems.append(f"{sig} arg {i}: unread {arg['parts']}")
            else:
                arg["parts"] = _parts_of(cbytes)
                if cv["byref"]:
                    arg["by_reference"] = cv["byref"]
                    arg["parts"] = []
                if not arg["parts"] and not cv["byref"]:
                    problems.append(f"{sig} variadic arg {i}: unread")
        if result:
            r = row["result"]
            cres = caller_result(caller, sig, f"_f_{sig}")
            if tail is None:
                rbytes, indirect, ext = result_view(callee, f"_GR_{sig}")
                r["indirect_x8"] = indirect
                r["parts"] = [] if indirect else _parts_of(rbytes)
                r["in"] = [] if indirect else regs_of(rbytes)
                if ext:
                    r["callee_extension"] = ext
                ok = indirect == cres[1] and (indirect or bytes_agree(rbytes, cres[0], r["size"]))
                r["agree"] = ok
                if not ok:
                    problems.append(f"{sig} result: callee {rbytes} {indirect} caller {cres}")
            r["caller_in"] = [] if cres[1] else regs_of(cres[0])
            r["caller_indirect_x8"] = cres[1]
            if result in ("char", "uchar", "short", "ushort", "bool"):
                w = fns[f"_w_{sig}"]
                after = [f"{op} {', '.join(ops)}" for op, ops in w[w.index(next(x for x in w if x[0] == 'bl')) + 1:]
                         if op not in ("ldp", "ret")]
                r["caller_widening"] = after[0] if after else "none"
        rows.append(row)
    symbols = sorted(set(re.findall(r"^\s*\.globl\s+(\S+)", asm, re.M)))
    return rows, problems, symbols, cmd


def _reg_order(name):
    return (name[0], int(name[1:]))


def _where(w, b):
    return f"stack+{b}" if w == "stack" else w


def _loc_order(name):
    return (1, int(name[6:])) if name.startswith("stack+") else (0, name[0], int(name[1:]))


def _parts_of(byte_map):
    """Runs of value bytes that lie next to each other in one place: [{from, size, in}]."""
    out = []
    for k in sorted(byte_map):
        w, b = byte_map[k]
        if out:
            last = out[-1]
            lw, lb = last["_w"], last["_b"]
            if lw == w and last["from"] + last["size"] == k and lb + last["size"] == b:
                last["size"] += 1
                continue
        out.append({"from": k, "size": 1, "_w": w, "_b": b})
    return [{"from": p["from"], "size": p["size"], "in": _where(p["_w"], p["_b"]) if p["_w"] == "stack" else p["_w"],
             **({"byte": p["_b"]} if p["_b"] and p["_w"] != "stack" else {})} for p in out]


def _stack_agree(parts, c_parts):
    """Callee read a stack argument with a wider or narrower load than the caller's store."""
    callee = sorted(set(p["in"] for p in parts))
    caller = sorted(set(w for (_, w) in c_parts))
    return callee == caller


def main():
    out_dir = sys.argv[1]
    table = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                 "abi-table.json")
    rows, problems, symbols, cmd = build(out_dir)
    clang = subprocess.run(["clang", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    doc = {
        "about": "Apple arm64 C convention, read from clang -S -O1 output by gen_table.py (callee and caller "
                 "probes). 'in' names x/v registers or 'stack+N' (bytes from sp at the call). 'by_reference' "
                 "is where the pointer to the caller's copy goes. 'variadic_from' is the index of the first "
                 "variadic argument.",
        "clang": clang,
        "command": " ".join(cmd),
        "symbol_prefix": "_" if all(s.startswith("_") for s in symbols) else "?",
        "rows": rows,
        "problems": problems,
    }
    with open(table, "w") as out:
        json.dump(doc, out, indent=1)
        out.write("\n")
    print(f"{len(rows)} rows, {sum(len(r['arguments']) for r in rows)} arguments, {len(problems)} problems")
    for p in problems:
        print("PROBLEM", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
