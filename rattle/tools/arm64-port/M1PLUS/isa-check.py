#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""isa-check.py [--json OUT] [--inventory] [--selftest] MACHO...: checks that the code in an arm64
Mach-O executable (or object) written by Rattle uses only instructions that Apple M1 has.

Why not `otool -tV`: Rattle puts recipes and type descriptors (data) in __text, and a decoder that
knows every extension reads their words as SVE, SME and other noise. So this tool
  1. splits __text at its symbols and tells code from data. Every item has a local symbol with its
     own name (link/src/macho/symbols.rt), and a function's recipe has the function's name: a name
     at several addresses is a recipe at the lowest one and code at the others. A range whose first
     word has bits 31-25 clear (`udf` or the reserved block) is data too: recipes and descriptors
     begin with a small header word, and code never begins with an undefined word. A range is data
     only if its first word says so; a recipe by name whose first word is an instruction is checked
     as code, and counted. Everything else is code;
  2. decodes every distinct word of the code ranges with Xcode's llvm-objdump twice: as LLVM's
     `apple-m1` (the set allowed) and with every feature (its default). The chips that first decode a
     word (apple-m2, -m3, -m4) say which generation it needs;
  3. applies the rules that a decoder can't: MSR/MRS only to the registers in SYSREGS (SMSTART and
     SMSTOP are MSR SVCR*, WFET/WFIT are system instructions that the M1 model still decodes as MSR),
     and HINT only as NOP or YIELD (BTI and PAC hints are NOPs on M1, but are reported);
  4. checks the result: a code range must decode completely (but a trailing pad of `udf #0`), so a
     data range that was taken for code shows up as `undecodable in code`, not as a pass.

Verdicts per file: OK (no word outside M1's set in code), or VIOLATION with each offending word,
its address, its symbol, its disassembly and the first chip that has it. Exit status 0 only if every
file is OK and no range was misclassified. --inventory prints every mnemonic in the code with its
count. --selftest runs the negative controls (planted BF16, I8MM, SVE, SME, CSSC, LSE128-free words).
Needs only Python 3 and Xcode's command-line tools (clang, objdump)."""

import collections, json, os, re, struct, subprocess, sys, tempfile

CHIPS = ("apple-m1", "apple-m2", "apple-m3", "apple-m4")
# System registers that Rattle's code may read or write, as op0:op1:CRn:CRm:op2 in MRS/MSR's 15 bits
# (o0 is op0 - 2): NZCV, FPCR, FPSR, TPIDR_EL0, TPIDRRO_EL0, CNTVCT_EL0, CNTFRQ_EL0, DCZID_EL0.
SYSREGS = {0x5A10: "NZCV", 0x5A20: "FPCR", 0x5A21: "FPSR", 0x5E82: "TPIDR_EL0", 0x5E83: "TPIDRRO_EL0",
           0x5F02: "CNTVCT_EL0", 0x5F00: "CNTFRQ_EL0", 0x5807: "DCZID_EL0"}
HINTS_OK = {0: "nop", 1: "yield"}
LINE = re.compile(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s*(.*)$")


def macho(path):
    d = open(path, "rb").read()
    magic, cpu = struct.unpack_from("<Ii", d, 0)
    if magic != 0xFEEDFACF or cpu != 0x0100000C:
        raise SystemExit("%s: not a 64-bit arm64 Mach-O" % path)
    ncmds = struct.unpack_from("<I", d, 16)[0]
    off, sects, symtab = 32, [], None
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", d, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            nsect = struct.unpack_from("<I", d, off + 64)[0]
            for j in range(nsect):
                s = off + 72 + j * 80
                name, seg = d[s:s + 16].rstrip(b"\0"), d[s + 16:s + 32].rstrip(b"\0")
                addr, sz, fo = struct.unpack_from("<QQI", d, s + 32)
                sects.append((seg, name, addr, sz, fo))
        elif cmd == 0x2:  # LC_SYMTAB
            symtab = struct.unpack_from("<IIII", d, off + 8)
        off += size
    number = [i + 1 for i, s in enumerate(sects) if s[:2] == (b"__TEXT", b"__text")]
    if not number or not symtab:
        raise SystemExit("%s: no __text or no symbol table" % path)
    _, _, lo, size, fo = sects[number[0] - 1]
    symoff, nsyms, stroff, _ = symtab
    names = collections.defaultdict(set)
    for i in range(nsyms):
        sx, ty, sect, _desc, value = struct.unpack_from("<IBBHQ", d, symoff + 16 * i)
        if ty & 0xE == 0xE and sect == number[0] and lo <= value < lo + size:  # N_SECT in __text
            end = d.index(b"\0", stroff + sx)
            names[d[stroff + sx:end].decode("utf-8", "replace")].add(value)
    return d[fo:fo + size], lo, names


def ranges(text, lo, names):
    """[(start, end, name, kind)] over __text; kind is code or data (recipe, header)."""
    at = collections.defaultdict(list)
    for n, addrs in names.items():
        for a in addrs:
            at[a].append(n)
    starts = sorted(at)
    if not starts or starts[0] != lo:
        starts = [lo] + starts
    out, disagree = [], []
    for i, a in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else lo + len(text)
        if end <= a:
            continue
        here = at.get(a, ["(no symbol)"])
        first = struct.unpack_from("<I", text, a - lo)[0] if end - a >= 4 else 0
        recipe = a in at and all(len(names[n]) > 1 and min(names[n]) == a for n in here)
        header = first < 0x02000000   # bits 31-25 zero: udf or the reserved block, never an instruction
        # When the two rules disagree, the range is checked as code: a data range taken for code shows
        # up as MISCLASSIFIED, never as a pass.
        kind = "recipe" if recipe and header else "header" if header else "code"
        if recipe and not header:
            disagree.append(a)
        out.append((a, end, sorted(here)[0], kind))
    return out, disagree


def decode(words, chip):
    """{word: disassembly or None} for a set of words, as llvm-objdump reads them for `chip`
    (None: every feature)."""
    words = sorted(words)
    with tempfile.TemporaryDirectory() as t:
        s, o = os.path.join(t, "w.s"), os.path.join(t, "w.o")
        with open(s, "w") as f:
            f.write(".text\n")
            for w in words:
                f.write(".long 0x%08x\n" % w)
        subprocess.run(["clang", "-c", "-arch", "arm64", s, "-o", o], check=True)
        cmd = ["objdump", "-d", "--no-print-imm-hex"] + (["--mcpu=" + chip] if chip else []) + [o]
        text = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    got = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            w = int(m.group(2), 16)
            ins = m.group(3).strip()
            got[w] = None if ins.startswith("<unknown>") or not ins else ins
    return got


def system_rule(w):
    """A reason if the word is a system instruction outside the allowed set, else None. The system
    block is 1101 0101 00 L op0 op1 CRn CRm op2 Rt; llvm-objdump's M1 model reads any of it as some
    MSR, MRS or SYS, so the rules are here."""
    if w & 0xFFC00000 != 0xD5000000:
        return None
    l, op0, op1 = (w >> 21) & 1, (w >> 19) & 3, (w >> 16) & 7
    crn, crm, op2, rt = (w >> 12) & 15, (w >> 8) & 15, (w >> 5) & 7, w & 31
    if op0 == 0 and l == 0:
        if crn == 2 and op1 == 3 and rt == 31:   # HINT
            n = crm << 3 | op2
            return None if n in HINTS_OK else "hint #%d (a NOP on M1, but not one Rattle writes)" % n
        if crn == 3 and op1 == 3 and rt == 31:   # CLREX, DSB, DMB, ISB, SB
            return None if op2 in (2, 4, 5, 6, 7) else "barrier op2=%d" % op2
        if crn == 4 and rt == 31:   # MSR (immediate) to PSTATE, CFINV, XAFLAG, AXFLAG
            if op1 == 0 and crm == 0 and op2 in (0, 1, 2):
                return None   # CFINV (FlagM), XAFLAG and AXFLAG (FlagM2): M1 has both
            if op1 == 3 and op2 == 3:
                return "SMSTART/SMSTOP (MSR SVCR*, FEAT_SME)"
            return "MSR to PSTATE op1=%d op2=%d CRm=%d" % (op1, op2, crm)
        if crn == 1 and op1 == 3 and crm == 0 and op2 in (0, 1):
            return "WFET/WFIT (FEAT_WFxT)"
        return "system instruction op1=%d CRn=%d CRm=%d op2=%d" % (op1, crn, crm, op2)
    if op0 == 1:
        return "SYS/SYSL (cache, TLB or prediction op)"
    if op0 >= 2:   # MSR/MRS (register)
        reg = (w >> 5) & 0x7FFF
        return None if reg in SYSREGS else "MSR/MRS of system register 0x%04x" % reg
    return "system instruction (L=1, op0=0)"


def is_terminator(w):
    """ret, br, b, brk or udf #0: no instruction of the function follows it in order."""
    return (w & 0xFFFFFC1F in (0xD65F0000, 0xD61F0000) or w & 0xFC000000 == 0x14000000
            or w & 0xFFE0001F == 0xD4200000 or w == 0)


def split_tails(text, lo, rs):
    """A code range can end in data that has no symbol of its own: in the ladder's programs, the
    descriptors after an `extern-*` thunk (global::extern-reallocate and the like). Rattle's encoder
    writes no word with bits 31-25 clear but `udf #0` (Ud2, padding), so from the first such word that
    is not 0 and follows a terminator, the rest of the range is data ("tail"). Each tail is reported."""
    out = []
    for a, e, n, k in rs:
        if k != "code":
            out.append((a, e, n, k))
            continue
        cut, prev = None, None
        for off in range(a - lo, e - lo - 3, 4):
            w = struct.unpack_from("<I", text, off)[0]
            if prev is not None and 0 < w < 0x02000000 and is_terminator(prev):
                cut = lo + off
                break
            prev = w
        if cut is None or cut == a:
            out.append((a, e, n, k))
        else:
            out += [(a, cut, n, "code"), (cut, e, n, "tail")]
    return out


def check(path, args):
    text, lo, names = macho(path)
    rs, disagree = ranges(text, lo, names)
    rs = split_tails(text, lo, rs)
    code_words = collections.Counter()
    where = {}
    bytes_by = collections.Counter()
    for a, e, n, k in rs:
        bytes_by[k] += e - a
        if k != "code":
            continue
        for off in range(a - lo, e - lo - 3, 4):
            w = struct.unpack_from("<I", text, off)[0]
            code_words[w] += 1
            where.setdefault(w, (lo + off, n))
    m1 = decode(code_words, "apple-m1")
    full = decode(code_words, None)
    later = {c: decode([w for w in code_words if not m1.get(w)], c) for c in CHIPS[1:]}
    violations, undecodable, inventory = [], [], collections.Counter()
    for w, count in code_words.items():
        why = system_rule(w)
        if m1.get(w) and not why:
            inventory[m1[w].split()[0]] += count
            continue
        if why:
            violations.append((w, count, why))
        elif full.get(w):
            chip = next((c for c in CHIPS[1:] if later[c].get(w)), "none of M1-M4 (LLVM: any feature)")
            violations.append((w, count, "%s; first on %s" % (full[w], chip)))
        else:
            undecodable.append((w, count))
    # A trailing pad of `udf #0` is fine; other undecodable words mean a data range taken for code.
    misread = []
    bad = {w for w, _ in undecodable}
    if bad:
        for a, e, n, k in rs:
            if k != "code":
                continue
            ws = [struct.unpack_from("<I", text, o)[0] for o in range(a - lo, e - lo - 3, 4)]
            if any(w in bad for w in ws):
                misread.append((a, n, sum(w in bad for w in ws), len(ws)))
    verdict = "OK" if not violations and not misread else "VIOLATION" if violations else "MISCLASSIFIED"
    res = {"file": path, "verdict": verdict, "text_bytes": len(text), "ranges": collections.Counter(k for *_, k in rs),
           "bytes": dict(bytes_by), "code_words": sum(code_words.values()), "distinct_code_words": len(code_words),
           "violations": [{"word": "%08x" % w, "count": c, "why": why, "first_at": "%x" % where[w][0], "symbol": where[w][1]}
                          for w, c, why in sorted(violations, key=lambda v: -v[1])],
           "recipe_names_checked_as_code": len(disagree),
           "tails": [{"at": "%x" % a, "symbol": n, "bytes": e - a} for a, e, n, k in rs if k == "tail"],
           "misclassified": [{"at": "%x" % a, "symbol": n, "undecodable": u, "words": t} for a, n, u, t in misread[:50]],
           "inventory": dict(inventory.most_common())}
    print("%s: %s; __text %d bytes: code %d, recipes %d, headers %d, data tails %d in %d ranges; %d code words "
          "(%d distinct); %d mnemonics" % (
        path, verdict, len(text), bytes_by["code"], bytes_by["recipe"], bytes_by["header"], bytes_by["tail"],
        len(res["tails"]), res["code_words"], len(code_words), len(inventory)))
    for v in res["violations"][:40]:
        print("  VIOLATION %s x%d at %s (%s): %s" % (v["word"], v["count"], v["first_at"], v["symbol"], v["why"]))
    for m in res["misclassified"][:20]:
        print("  MISCLASSIFIED %s %s: %d of %d words undecodable" % (m["at"], m["symbol"], m["undecodable"], m["words"]))
    if args.get("inventory"):
        for k, c in inventory.most_common():
            print("  %-10s %d" % (k, c))
    return res


def selftest():
    """Negative controls: words that M1 lacks must be found, M1 words must pass, data must not count."""
    planted = {0x6E42FC20: "bfdot (BF16)", 0x4E82A420: "smmla (I8MM)", 0x2518E3E0: "ptrue (SVE)",
               0xD503477F: "smstart (SME)", 0xDAC01C20: "cnt (CSSC)", 0xD5031000: "wfet (WFxT)",
               0xD503245F: "bti c (hint)", 0xC0080000: "zero {za} (SME)"}
    fine = {0x8B020020: "add", 0xD500401F: "cfinv", 0xD500405F: "axflag", 0xC8E0FC41: "casal",
            0xF8BFC020: "ldapr (LRCPC)", 0x1E68C020: "frint32x (FRINTTS)", 0xD5033BBF: "dmb ish",
            0xD53B4200: "mrs nzcv", 0xD503201F: "nop", 0xD5033FDF: "isb", 0x0E205800: "cnt.8b"}
    m1, full = decode(list(planted) + list(fine), "apple-m1"), decode(list(planted) + list(fine), None)
    ok = True
    for w, what in planted.items():
        caught = system_rule(w) is not None or (not m1.get(w))
        print("  planted %08x %-22s caught=%s (M1 decoder: %s; all features: %s)" % (w, what, caught, m1.get(w), full.get(w)))
        ok &= caught
    for w, what in fine.items():
        passed = system_rule(w) is None and bool(m1.get(w))
        print("  allowed %08x %-22s passed=%s (%s)" % (w, what, passed, m1.get(w)))
        ok &= passed
    print("selftest:", "ok" if ok else "FAILED")
    return ok


def main():
    argv = sys.argv[1:]
    args = {"inventory": "--inventory" in argv}
    out = None
    if "--json" in argv:
        out = argv[argv.index("--json") + 1]
        argv.remove(out)
    files = [a for a in argv if not a.startswith("--")]
    good = True
    if "--selftest" in argv:
        good &= selftest()
    results = []
    for f in files:
        r = check(f, args)
        results.append(r)
        good &= r["verdict"] == "OK"
    if out:
        json.dump(results, open(out, "w"), indent=1, default=dict)
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
