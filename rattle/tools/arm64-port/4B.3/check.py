#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""check.py DUMP [--expect-violations]: checks the A64 words of abi/ffi/hosted's runtime (app/main.rt's
dump) against what Apple's arm64 and the port's register map need. clang assembles the words and
objdump disassembles them.

  frame     a routine that calls (bl, blr) pushes x29 and x30 (`stp x29, x30, [sp, #-16]!`) first,
            and each `ret` after a call comes right after `ldp x29, x30, [sp], #16`
  align     every change of sp by an immediate (sub, add, stp/ldp with writeback) is a multiple of 16
  result    each `bl` to a C function (but `exit`) is followed by `mov x6, x0`
  nobrk     no `brk` (x86's `syscall`, Linux's mmap) in any routine
  enter     `_enter` keeps C's sp (x7) at [sp, #56] and returns with `ldr x7, [sp, #56]`, then
            `ldp x29, x30` and `mov sp, x7` before its `ret`; it keeps x0, x1 and d0-d3 around the
            free of a borrowed stack
  page      `_adopt_thread` adds 16384 (the record's page) twice
  exports   `rt_callback` is a single `b` to its entry adapter, and `_drop_locals` a `b` to the
            thread-end adapter

With --expect-violations (the negative control on the unchanged files) it exits 0 only if each of
frame, align, result, nobrk, enter and page finds a violation.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKS = ["frame", "align", "result", "nobrk", "enter", "page", "exports"]
NEGATIVE = ["frame", "align", "result", "nobrk", "enter", "page"]


def parse(path):
    items, section, current = [], None, None
    for line in Path(path).read_text().splitlines():
        parts = line.split(" ", 1)
        kind = parts[0]
        if kind == "section":
            section = parts[1]
        elif kind == "item":
            current = {"section": section, "name": parts[1], "words": [], "relocs": {}, "data": False}
            items.append(current)
        elif kind == "word":
            current["words"].append(int(parts[1]))
        elif kind == "reloc":
            offset, field, target = parts[1].split(" ", 2)
            current["relocs"][int(offset)] = (field, target)
        elif kind == "data":
            current["data"] = True
        elif kind == "ragged":
            raise SystemExit(f"{current['name']}: code of {parts[1]} bytes, not whole words")
    return items


def disassemble(items):
    """The instructions of each item, as (offset, mnemonic, operands)."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "words.s"
        lines = [".text"]
        for index, item in enumerate(items):
            lines.append(f"item_{index}:")
            lines += [f"  .inst 0x{w:08x}" for w in item["words"]]
            lines.append("  .inst 0x00000000")  # a marker between items
        source.write_text("\n".join(lines) + "\n")
        obj = Path(folder) / "words.o"
        subprocess.run(["clang", "-c", "-arch", "arm64", str(source), "-o", str(obj)], check=True)
        out = subprocess.run(["objdump", "-d", "--no-show-raw-insn", "--print-imm-hex", str(obj)],
                             check=True, capture_output=True, text=True).stdout
    code, current, start = {}, None, 0
    for line in out.splitlines():
        m = re.match(r"^[0-9a-f]+ <item_(\d+)>:", line)
        if m:
            current = int(m.group(1))
            code[current] = []
            start = None
            continue
        m = re.match(r"^\s*([0-9a-f]+):\s+(\S+)\s*(.*)$", line)
        if m and current is not None:
            address = int(m.group(1), 16)
            if start is None:
                start = address
            code[current].append((address - start, m.group(2), re.split(r"\s(?://|;)", m.group(3))[0].strip()))
    for index, item in enumerate(items):
        item["code"] = code.get(index, [])[: len(item["words"])]
    return items


def number(text):
    text = text.strip().lstrip("#")
    return int(text, 16) if text.lower().lstrip("-").startswith("0x") else int(text)


def sp_changes(op, args):
    """The immediates by which an instruction moves sp."""
    found = []
    m = re.match(r"^sp, sp, (#-?(?:0x)?[0-9a-f]+)(?:, lsl #(\d+))?$", args)
    if op in ("sub", "add") and m:
        found.append(number(m.group(1)) << int(m.group(2) or 0))
    m = re.search(r"\[sp, (#-?(?:0x)?[0-9a-f]+)\]!$", args)
    if op in ("stp", "ldp", "str", "ldr") and m:
        found.append(number(m.group(1)))
    m = re.search(r"\[sp\], (#-?(?:0x)?[0-9a-f]+)$", args)
    if op in ("stp", "ldp", "str", "ldr") and m:
        found.append(number(m.group(1)))
    return found


PUSH = ("stp", "x29, x30, [sp, #-0x10]!")
POP = ("ldp", "x29, x30, [sp], #0x10")


def check(items):
    problems = {name: [] for name in CHECKS}
    by_name = {}
    for item in items:
        if item["data"]:
            continue
        by_name[item["name"]] = item
        code, name = item["code"], item["name"]
        ops = [(op, args) for _, op, args in code]
        calls = [i for i, (op, _) in enumerate(ops) if op in ("bl", "blr")]

        # frame
        if calls:
            first_push = next((i for i, oa in enumerate(ops) if oa == PUSH), None)
            if first_push is None or first_push > calls[0]:
                problems["frame"].append(f"{name}: a call at {code[calls[0]][0]} before any push of x29, x30")
            for i, (op, _) in enumerate(ops):
                if op != "ret" or not any(c < i for c in calls):
                    continue
                j = i - 1
                while j >= 0 and ops[j][0] in ("mov", "movz", "orr") and ops[j] != POP:
                    j -= 1
                if j < 0 or ops[j] != POP:
                    problems["frame"].append(f"{name}: ret at {code[i][0]} without the pop of x29, x30")

        # align
        for offset, op, args in code:
            for change in sp_changes(op, args):
                if change % 16:
                    problems["align"].append(f"{name}: {op} {args} at {offset}")

        # result
        for i, (offset, op, args) in enumerate(code):
            if op != "bl":
                continue
            field, target = item["relocs"].get(offset, ("", ""))
            if target.startswith("libc:") and target != "libc:exit":
                following = ops[i + 1] if i + 1 < len(ops) else ("", "")
                if following != ("mov", "x6, x0"):
                    problems["result"].append(f"{name}: bl {target} at {offset} then {following}")

        # nobrk
        for offset, op, args in code:
            if op == "brk":
                problems["nobrk"].append(f"{name}: brk {args} at {offset}")

    enter = by_name.get("_enter")
    if enter is None:
        problems["enter"].append("no _enter")
    else:
        ops = [(op, args) for _, op, args in enter["code"]]
        if ("str", "x7, [sp, #0x38]") not in ops:
            problems["enter"].append("_enter doesn't keep x7 at [sp, #56]")
        rets = [i for i, (op, _) in enumerate(ops) if op == "ret"]
        if not rets or ops[rets[0] - 1] != ("mov", "sp, x7") or ops[rets[0] - 2] != POP:
            problems["enter"].append(f"_enter's first ret isn't after ldp x29, x30 and mov sp, x7: "
                                     f"{ops[max(0, rets[0] - 3):rets[0] + 1] if rets else 'no ret'}")
        elif ("ldr", "x7, [sp, #0x38]") not in ops[:rets[0]]:
            problems["enter"].append("_enter doesn't reload x7 from [sp, #56] before it returns")
        for needed in [("fmov", "x27, d3"), ("fmov", "d3, x27"), ("str", "x1, [sp, #0x8]"),
                       ("ldr", "x1, [sp, #0x8]")]:
            if needed not in ops:
                problems["enter"].append(f"_enter lacks {needed[0]} {needed[1]} (C's result kept)")

    adopt = by_name.get("_adopt_thread")
    if adopt is None:
        problems["page"].append("no _adopt_thread")
    else:
        pages = [args for _, op, args in adopt["code"]
                 if op in ("add", "adds") and re.search(r", #0x4, lsl #12$", args)]
        if len(pages) != 2:
            problems["page"].append(f"_adopt_thread adds 16384 {len(pages)} times, not 2: "
                                    f"{[a for _, o, a in adopt['code'] if o in ("add", "adds") and "lsl #12" in a]}")

    for name, adapter in [("rt_callback", "rattle:callback::adapter"),
                          ("_drop_locals", "rattle:destroy::adapter")]:
        item = next((it for it in items if it["name"] == name and it["section"] == "exports"), None)
        if item is None:
            problems["exports"].append(f"no {name} in the exports' object")
            continue
        ops = [op for _, op, _ in item["code"]]
        if ops != ["b"] or item["relocs"].get(0) != ("Branch26", adapter):
            problems["exports"].append(f"{name}: {item['code']} {item['relocs']}")
    return problems


def main():
    args = sys.argv[1:]
    expect = "--expect-violations" in args
    args = [a for a in args if a != "--expect-violations"]
    items = disassemble(parse(args[0]))
    code_items = [it for it in items if not it["data"]]
    print(f"{len(code_items)} routines, {sum(len(it['words']) for it in code_items)} words")
    problems = check(items)
    for name in CHECKS:
        found = problems[name]
        print(f"{name}: {'ok' if not found else f'{len(found)} violation(s)'}")
        for problem in found[:6]:
            print(f"  {problem}")
    if expect:
        missed = [name for name in NEGATIVE if not problems[name]]
        print("negative control:", "every check found a violation" if not missed else f"no violation in {missed}")
        return 0 if not missed else 1
    return 0 if not any(problems.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
