#!/usr/bin/env python3
# table.py CRATES_TSV LAST_A LAST_B TARGETS_FIX: the per-crate Markdown table of README.md, from
# graph-info.py's TSV, the two runs' last-build.json (HEAD, then with patch.diff) and the fixed crates.
import json, sys
tsv, a, b, fix = sys.argv[1:5]
va = {r["crate"]: r["verdict"] for r in json.load(open(a))["crates"]}
vb = {r["crate"]: r for r in json.load(open(b))["crates"]}
fixed = {l.split("\t")[1].strip() for l in open(fix) if l.strip()}
print("| crate | L | new | folder | .rt lines | .antt lines | HEAD | fix | with patch |")
print("|---|---|---|---|---|---|---|---|---|")
for line in open(tsv):
    name, level, new, folder, files, rt, antt, targets, special = line.rstrip("\n").split("\t")
    x = special if special != "-" else ""
    head = va[name]
    if head.startswith("FAIL"):
        head = "FAIL (targets)"
    print("| %s | %s | %s | `%s`%s | %s | %s | %s | %s | %s |" % (
        name, level[1:], "yes" if new == "yes" else "", folder, " (" + x + ")" if x else "", rt, antt, head,
        "`#![targets]`" if name in fixed else "", vb[name]["verdict"]))
