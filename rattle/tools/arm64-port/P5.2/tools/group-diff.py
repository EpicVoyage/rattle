#!/usr/bin/env python3
"""group-diff.py A B OUT: a unified diff (a/ b/ paths from the repository root) from tree A to tree B over
rattle/library and rattle/compiler/backend/runtime/darwin, skipping links (each link's target is diffed)."""
import os, subprocess, sys
a_root, b_root, out = sys.argv[1:4]
ROOTS = ["rattle/library", "rattle/compiler/backend/runtime/darwin"]
def files(base):
    found = set()
    for root in ROOTS:
        for d, dirs, fs in os.walk(os.path.join(base, root)):
            dirs[:] = [x for x in dirs if x not in ("build", "target", "__pycache__")]
            for f in fs:
                p = os.path.join(d, f)
                if not os.path.islink(p):
                    found.add(os.path.relpath(p, base))
    return found
a, b = files(a_root), files(b_root)
chunks = []
for rel in sorted(a | b):
    pa, pb = os.path.join(a_root, rel), os.path.join(b_root, rel)
    if rel in a and rel in b and open(pa, "rb").read() == open(pb, "rb").read():
        continue
    la, lb = ("a/" + rel if rel in a else "/dev/null"), ("b/" + rel if rel in b else "/dev/null")
    p = subprocess.run(["diff", "-u", "--label", la, "--label", lb, pa if rel in a else "/dev/null",
                        pb if rel in b else "/dev/null"], capture_output=True)
    text = p.stdout.decode()
    if rel not in a:
        text = "new file mode 100644\n" + text
    chunks.append("diff --git a/%s b/%s\n%s" % (rel, rel, text))
open(out, "w").write("".join(chunks))
print("%d files: %s" % (len(chunks), " ".join(c.split("\n", 1)[0].split(" b/", 1)[1] for c in chunks)))
