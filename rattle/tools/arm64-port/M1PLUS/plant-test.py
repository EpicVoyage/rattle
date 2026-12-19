#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""plant-test.py MACHO: negative controls for isa-check.py on a real binary. Copies MACHO to a temp
folder, overwrites one word in the middle of a code range (a real function's body) with a word that
M1 lacks, and checks that isa-check.py says VIOLATION; then the same with an undecodable word
(MISCLASSIFIED); then a planted word in a recipe (data), which must still pass. The binary is never
run, so its signature does not matter."""
import importlib.util, os, shutil, struct, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("ic", os.path.join(here, "isa-check.py"))
ic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ic)
src = sys.argv[1]
text, lo, names = ic.macho(src)
rs, _ = ic.ranges(text, lo, names)
rs = ic.split_tails(text, lo, rs)
data = open(src, "rb").read()
fo = data.index(text[:4096])  # the file offset of __text
code = [r for r in rs if r[3] == "code" and r[1] - r[0] >= 64 and "::" in r[2]]
recipe = [r for r in rs if r[3] == "recipe" and r[1] - r[0] >= 32]
target_code = code[len(code) // 2]
target_recipe = recipe[len(recipe) // 2] if recipe else None
cases = [("SVE ptrue in code", target_code, 0x2518E3E0, "VIOLATION"),
         ("I8MM smmla in code", target_code, 0x4E82A420, "VIOLATION"),
         ("BF16 bfdot in code", target_code, 0x6E42FC20, "VIOLATION"),
         ("SME smstart in code", target_code, 0xD503477F, "VIOLATION"),
         ("undecodable 0x3ffa0001 in code", target_code, 0x3FFA0001, "MISCLASSIFIED"),
         ("data-like 0x00290000 mid-function", target_code, 0x00290000, "MISCLASSIFIED"),
         ("SVE ptrue in a recipe", target_recipe, 0x2518E3E0, "OK")]
cases = [c for c in cases if c[1] is not None]
ok = True
with tempfile.TemporaryDirectory() as t:
    for what, (a, e, n, k), word, want in cases:
        at = a + ((e - a) // 2 & ~3)
        # not right after a terminator, where a data-like word would begin a tail (isa-check's split_tails)
        while k == "code" and ic.is_terminator(struct.unpack_from("<I", data, fo + at - 4 - lo)[0]):
            at += 4
        if k == "recipe":
            at = a + 8   # past the recipe's first word, which marks it as data
        b = bytearray(data)
        struct.pack_into("<I", b, fo + at - lo, word)
        p = os.path.join(t, "planted")
        open(p, "wb").write(b)
        out = subprocess.run([sys.executable, os.path.join(here, "isa-check.py"), p], capture_output=True, text=True).stdout
        got = out.split(": ", 1)[1].split(";", 1)[0] if ": " in out else "?"
        good = got == want
        ok &= good
        print("%-34s at %x in %s (%s): %s, want %s -> %s" % (what, at, n[:60], k, got, want, "ok" if good else "WRONG"))
        for line in out.splitlines()[1:3]:
            print("    " + line.strip())
print("plant-test:", "ok" if ok else "FAILED")
sys.exit(0 if ok else 1)
