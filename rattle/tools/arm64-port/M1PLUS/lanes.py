#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""lanes.py CATALOG REPO OUTDIR LANES RUNGS: splits a ladder catalog for parallel run.sh lanes, and
writes the crate lists that warm one selfbuild store with every library crate the programs need.

- OUTDIR/lane-K.json (K = 1..LANES): CATALOG with only the programs of rungs RUNGS (comma-separated
  ids) that fall to lane K. Programs are dealt in catalog order, round robin, so every lane gets the
  same mix of rungs; rungs and crates are kept whole (ladder.pl reads only `programs` to select).
- The generated crates that the catalog leaves out (GENERATED below) are added where a crate needs
  them; their roots must exist (W8.4's generate.sh writes them).
- OUTDIR/warm-N.crates: every crate (but the programs' own root crate) that the chosen programs use,
  as `name root deps...`. A crate name means one crate within a file; names that two crates share
  (a test's `tables` and the compiler's) go to later files, with the crates they depend on.
  Built with selfbuild.py into one store, it holds all their outputs (keys are content hashes, so a
  lane's store cloned from it finds them)."""
import json, os, sys

catalog, repo, out, lanes, rungs = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5].split(",")
c = json.load(open(catalog))

# Crates that Bazel generates (bootstrap/steps.sh's generate_sources writes them under build/), which
# catalog.py does not list: 187 of m3.1's programs reach `tables`, which uses table_listings. Each is
# put into a program's crate list just before the first crate that names it.
GENERATED = {
    "table_listings": ("//compiler/backend/abi/tables/listings:table_listings",
                       "build/compiler/backend/abi/tables/listings/src/lib.rt", ["core", "assembler", "std"]),
}
added = 0
for name, (label, root, deps) in GENERATED.items():
    c["crates"].setdefault(label, {"name": name, "root": root, "deps": deps, "kind": "compiler", "proved": False})
    for p in c["programs"]:
        names = [c["crates"][l]["name"] for l in p["crates"]]
        if name in names:
            continue
        users = [i for i, l in enumerate(p["crates"]) if name in c["crates"][l]["deps"]]
        if users:
            p["crates"].insert(users[0], label)
            added += 1
print("added generated crates to %d programs" % added)

# catalog.py writes reference/tests' cases by hand, as reference/tests/run.sh builds them with stage0:
# the crate `declared` on std, and the case on os, std and declared. Bazel would give each crate core
# too (bazel/rules.bzl's uses_core, catalog.py:527), and the compiler needs it ("a dependency was
# built against a `core` that this crate isn't given"), so they get it here.
DECLARED = "//reference/tests/helpers:declared"
if DECLARED in c["crates"] and "core" not in c["crates"][DECLARED]["deps"]:
    c["crates"][DECLARED]["deps"] = ["core"] + c["crates"][DECLARED]["deps"]
fixed = 0
for p in c["programs"]:
    if p.get("kind") == "reference_case" and "core" not in p["app"]["deps"]:
        p["app"]["deps"] = ["core"] + p["app"]["deps"]
        fixed += 1
print("gave core to declared and to %d reference cases" % fixed)
chosen = [p for p in c["programs"] if p["rung"] in rungs]
os.makedirs(out, exist_ok=True)
for k in range(lanes):
    lane = dict(c, programs=[p for i, p in enumerate(chosen) if i % lanes == k])
    json.dump(lane, open(os.path.join(out, "lane-%d.json" % (k + 1)), "w"), indent=1)
    print("lane %d: %d programs" % (k + 1, len(lane["programs"])))

# Each program's library crates, as the ordered lines ladder.pl writes (deps are names).
crates = c["crates"]
files = []  # [ {name: line}, [names in order] ]
for p in chosen:
    if not p["runnable"]:
        continue
    lines = [(crates[l]["name"], "%s/%s" % (repo, crates[l]["root"]), crates[l]["deps"]) for l in p["crates"]]
    # the first file where every crate of this program either is absent or is the same crate
    for f in files:
        if all(f[0].get(n, (r, d)) == (r, d) for n, r, d in lines):
            break
    else:
        f = ({}, [])
        files.append(f)
    for n, r, d in lines:
        if n not in f[0]:
            f[0][n] = (r, d)
            f[1].append(n)
for i, (m, order) in enumerate(files):
    with open(os.path.join(out, "warm-%d.crates" % (i + 1)), "w") as fh:
        for n in order:
            r, d = m[n]
            fh.write(" ".join([n, r] + list(d)) + "\n")
    print("warm-%d.crates: %d crates" % (i + 1, len(order)))
