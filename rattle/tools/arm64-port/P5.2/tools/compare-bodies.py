#!/usr/bin/env python3
"""compare-bodies.py A B: like compare-stores.py, but each output's first line (the header "rattle HASH STEP",
which names the source hash of the compiler that wrote it) is left out. Counts the outputs whose rest is the
same, and checks that each first line differs only in the hash."""
import hashlib, json, os, sys
STEPS = ("interface", "codegen-interface", "object")
def outputs(store):
    d = json.load(open(os.path.join(store, "last-build.json")))
    return {(n, s): os.path.join(store, "crates", n, k, "%s.%s" % (n, s)) for n, k in d["keys"].items() for s in STEPS}
a, b = outputs(sys.argv[1]), outputs(sys.argv[2])
same = differ = 0; heads = set()
for key in sorted(set(a) | set(b)):
    x, y = open(a[key], "rb").read(), open(b[key], "rb").read()
    hx, _, bx = x.partition(b"\n"); hy, _, by = y.partition(b"\n")
    heads.add((hx.split(b" ")[1], hy.split(b" ")[1]))
    assert hx.split(b" ")[0] == hy.split(b" ")[0] == b"rattle" and hx.split(b" ")[2:] == hy.split(b" ")[2:], key
    if bx == by: same += 1
    else: differ += 1; print("DIFF", *key)
print("headers (A hash, B hash):", sorted((p.decode(), q.decode()) for p, q in heads))
print("outputs with the header left out: %d same, %d differ" % (same, differ))
sys.exit(1 if differ else 0)
