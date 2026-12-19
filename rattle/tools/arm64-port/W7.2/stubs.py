#!/usr/bin/env python3
"""stubs.py WORK: for each stub in WORK/stubs (function_item (callee ID ...)), finds `of_code ID` in
WORK/src/Mir*.antt and prints its signature and the float operations in its body that backend-a64's
Floats.antt lacked before W7.2: float rem, mul_add, copy_sign, to_whole ties_away, and casts of 128-bit
integers."""
import glob, os, re, sys
work = sys.argv[1]
ids = re.findall(r"callee (\d+)", open(os.path.join(work, "stubs")).read())
bodies = {}
for path in glob.glob(os.path.join(work, "src", "Mir*.antt")):
    text = open(path).read()
    for m in re.finditer(r"of_code (\d+) record", text):
        if m.group(1) in ids:
            nxt = text.find("of_code ", m.end())
            bodies[m.group(1)] = (os.path.basename(path), text[m.start(): nxt if nxt > 0 else len(text)])
F = r"\(M\.(?:float|maybe_nan) binary(?:32|64)\)"
W = r"\(M\.int M\.[iu]128\)"
C = r"M\.(?:cast|truncating_cast|saturating_cast|rounding_cast M\.\w+) "
pats = {
    "float rem": r"M\.binary \(M\.rem M\.\w+\) " + F,
    "mul_add": r"M\.mul_add M\.\w+ " + F,
    "copy_sign": r"M\.binary M\.copy_sign " + F,
    "ties_away": r"M\.to_whole M\.\w+ M\.ties_away|ties_away",
    "128-bit int to float": C + W + " " + F,
    "float to 128-bit int": C + F + " " + W,
}
for i in ids:
    if i not in bodies:
        print(f"{i}: no of_code found"); continue
    f, b = bodies[i]
    sig = re.search(r"parameters = (.*?); result = (.*?);", b)
    found = [k for k, p in pats.items() if re.search(p, b)]
    print(f"{i} ({f}): ({sig.group(1) if sig else '?'}) -> {sig.group(2) if sig else '?'}; has: {', '.join(found) or 'none of the four'}")
