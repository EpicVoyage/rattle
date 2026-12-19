#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""check-listings.py LIB_RT [RESERVE]: checks what W8.5's A64 lowering of the table listings
(tables/src/line.rt) takes for granted, on the generated table_listings crate:

  1. listings 0-4 are the entrances (Compile.antt's `entrance`) and no other listing is one;
  2. no listing names rbp or r10, which A64 uses for x86's rsp and for the return address;
  3. every Refer is a Call of a procedure (index >= 5) or the address of BUILT_IN, so no listing
     calls an entrance and none jumps into another;
  4. flags: each JumpIf and Cmov follows a Cmp at once; each Div follows `mov rdx, 0` (A64's divide
     needs rdx to be the zero extension of rax, and the divisor is never 0: Meaning.antt asks 0 < b);
  5. the stack: rsp moves only by add/sub of a constant, `mov rsp, rdx` (unwind, then ret) and calls;
     it is back at its entry value at every ret; no access lies at or above the entry rsp; and the
     deepest access below an entrance's entry rsp, through the call graph, leaves room in RESERVE
     (stack_reserve, 4112) for the 24 bytes that A64 adds (frame record and the unused word).
Exit status 0 if all hold."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import listings

ENTRANCES = 5
fail = []

def check(ok, msg):
    if not ok:
        fail.append(msg)

def names(v, acc):
    if isinstance(v, str):
        acc.add(v)
    elif isinstance(v, (tuple, list)):
        for a in (v[1:] if isinstance(v, tuple) else v):
            names(a, acc)

def addresses(v, acc):
    if isinstance(v, tuple):
        if v[0] == "Address":
            acc.append((v[1], v[2]))
        else:
            for a in v[1:]:
                addresses(a, acc)

def main():
    ls = listings.load(sys.argv[1])
    reserve = int(sys.argv[2]) if len(sys.argv) > 2 else 4112
    count = len(ls)
    calls = {}
    own_low = {}
    call_points = {}
    for i, l in enumerate(ls):
        n = set()
        for line in l:
            names(line, n)
        check("Rbp" not in n and "R10" not in n, "listing %d names rbp or r10" % i)
        is_entrance = (l[0] == ("Emit", ("Alu", "Sub", "Rsp", l[0][1][3] if l[0][0] == "Emit" and l[0][1][0] == "Alu" else None))
                       and ("Emit", ("Mov", "R11", ("Reg", "Rsp"))) in l)
        check(is_entrance == (i < ENTRANCES), "listing %d: entrance %s" % (i, is_entrance))
        if i < ENTRANCES:
            check(l[-3][0] == "Refer" and l[-2][1][:3] == ("Alu", "Add", "Rsp") and l[-1] == ("Emit", "Ret"),
                  "entrance %d's end" % i)
        calls[i] = []
        off = 0          # rsp relative to the entry rsp (x86: the address of the return address)
        low = 0
        unwinding = False
        prev = None
        for j, line in enumerate(l):
            kind = line[0]
            if kind == "Refer":
                op, target = line[1], line[2]
                if op == "Call":
                    check(isinstance(target, int) and ENTRANCES <= target < count,
                          "listing %d line %d calls %r" % (i, j, target))
                    calls[i].append((target, off))
                else:
                    check(isinstance(op, tuple) and op[0] == "LoadAddress" and target == "BUILT_IN",
                          "listing %d line %d: Refer %r %r" % (i, j, op, target))
            if kind == "Goto" and isinstance(line[1], tuple):
                check(prev is not None and prev[0] == "Emit" and prev[1][0] == "Alu" and prev[1][1] == "Cmp",
                      "listing %d line %d: JumpIf after %r" % (i, j, prev))
            if kind == "Emit":
                ins = line[1]
                if isinstance(ins, tuple) and ins[0] == "Cmov":
                    check(prev[1][0] == "Alu" and prev[1][1] == "Cmp", "listing %d line %d: Cmov" % (i, j))
                if isinstance(ins, tuple) and ins[0] == "Div":
                    check(prev == ("Emit", ("Mov", "Rdx", ("Imm", 0))), "listing %d line %d: Div" % (i, j))
                if isinstance(ins, tuple) and ins[0] in ("Idiv", "Mul", "Cqo", "Shift", "Syscall", "Relative",
                                                         "CallIndirect", "JumpIndirect", "Locked") and ins[0] != "Locked":
                    fail.append("listing %d line %d: unexpected %s" % (i, j, ins[0]))
                if isinstance(ins, tuple) and ins[0] == "Locked":
                    check(ins[1] == "CompareSwap" and ins[2] == "Bits64", "listing %d line %d: %r" % (i, j, ins))
                acc = []
                addresses(ins, acc)
                for base, o in acc:
                    if base == "Rsp" and not unwinding:
                        low = min(low, off + o)
                        check(off + o < 0, "listing %d line %d: [rsp%+d] at or above the entry rsp" % (i, j, off + o))
                if isinstance(ins, tuple) and ins[0] == "Alu" and ins[2] == "Rsp":
                    check(ins[1] in ("Add", "Sub") and ins[3][0] == "Imm", "listing %d line %d: %r" % (i, j, ins))
                    off += ins[3][1] if ins[1] == "Add" else -ins[3][1]
                elif isinstance(ins, tuple) and ins[0] == "Mov" and ins[1] == "Rsp":
                    check(ins[2] == ("Reg", "Rdx"), "listing %d line %d: %r" % (i, j, ins))
                    unwinding = True
                elif isinstance(ins, tuple) and ins[0] in ("Lea", "Load", "ZeroExtend", "SignExtend", "MovAbs",
                                                           "Imul", "ShiftImm", "Cmov", "Mov", "Set") and ins[1] == "Rsp":
                    fail.append("listing %d line %d: writes rsp: %r" % (i, j, ins))
                if ins == "Ret":
                    check(unwinding or off == 0, "listing %d line %d: ret with rsp %+d" % (i, j, off))
                    unwinding = False
            if kind == "Bind":
                unwinding = False
            prev = line
        own_low[i] = low
    deepest = {}
    def depth(i, stack=()):
        if i in deepest:
            return deepest[i]
        check(i not in stack, "recursion through %d" % i)
        if i in stack:
            return 0
        d = own_low[i]
        for target, off in calls[i]:
            d = min(d, off - 8 + depth(target, stack + (i,)))
        deepest[i] = d
        return d
    print("listings: %d (%d entrances)" % (count, ENTRANCES))
    for e in range(ENTRANCES):
        d = depth(e)
        # A64: rbp at entry is the x86 entry rsp, 24 bytes below the caller's sp; sp goes to caller sp -
        # 16 - reserve. So the deepest byte, at entry rsp + d, must be at or above that.
        room = (16 + reserve) - (24 - d)
        print("entrance %d: deepest access at x86 entry rsp %d; A64 room below it before sp: %d bytes" % (e, d, room))
        check(room >= 0, "entrance %d goes below the A64 sp" % e)
    if fail:
        print("FAILED:")
        for f in fail[:50]:
            print("  " + f)
        sys.exit(1)
    print("all checks hold")

main()
