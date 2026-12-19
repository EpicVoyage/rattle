#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# table.py CRATES LAST_BUILD_JSON STORE CHANGED: the README's per-crate table (markdown): crate, level, folder,
# what the targets line is in the tree (M4.2 = added by this package, both (W8.5) = already lists aarch64-macos with W8.5's patch,
# default = names none), the wall seconds of the three steps (the last measured run of the crate's key in
# STORE/log.jsonl), and the verdict of LAST_BUILD_JSON.
import json, os, re, sys
crates, lb, store, changed = sys.argv[1:5]
lb = json.load(open(lb))
keys = lb["keys"]
wall = {}
for l in open(os.path.join(store, "log.jsonl")):
    e = json.loads(l)
    if e.get("event") == "end" and e.get("key") == keys.get(e.get("crate")) and e.get("status") == 0:
        wall[(e["crate"], e["step"])] = e["wall"]
mine = {l.split(":")[0] for l in open(changed) if l.strip()}
verdict = {r["crate"]: r["verdict"] for r in lb["crates"]}
print("| crate | L | folder | targets | interface s | codegen-interface s | object s | verdict |")
print("|---|---|---|---|---|---|---|---|")
for line in open(crates):
    p = line.split()
    rel = p[1].split("/tree/rattle/", 1)[1]
    t = "default"
    for l in open(p[1]):
        if re.match(r"#!\[targets\(", l):
            t = "M4.2" if rel in mine else ("both (W8.5)" if "aarch64-macos" in l else "x86 only")
            break
    folder = rel.rsplit("/src/", 1)[0]
    lvl = next(r["level"] for r in lb["crates"] if r["crate"] == p[0])
    w = ["%.1f" % wall[(p[0], s)] if (p[0], s) in wall else "-" for s in ("interface", "codegen-interface", "object")]
    print("| %s | %d | `%s` | %s | %s | %s | %s | %s |" % (p[0], lvl, folder, t, w[0], w[1], w[2], verdict.get(p[0], "?")))
