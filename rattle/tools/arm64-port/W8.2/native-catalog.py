#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""native-catalog.py IN OUT: tools/arm64-ladder/catalog.json for a Rattle compiler, not stage0. Two of
the catalog's stage0 workarounds are undone; nothing else changes (orders, rungs, expectations):
- the programs that only stage0 can't build (stage0_cannot: runtime type tables, the nesting abort)
  are runnable again;
- no program is staged whose staged files are all below its root's folder: `stage` copied a root (a .rs one renamed to .rt with #![dialect(Rust)]) into
  a folder of its own, since stage0 reads every .rt file beside the root. The compiler reads the root
  in place, as Bazel gives it, and a .rs root is not the same as a .rt one with #![dialect(Rust)]
  (tests/dialect/skipped: a tool's attribute path `#![formatter::skip::macros(pair)]` parses only in
  a .rs file)."""
import json, os, sys
c = json.load(open(sys.argv[1]))
runnable = staged = 0
for p in c["programs"]:
    if p.get("stage0_cannot") and not p.get("runnable"):
        p["runnable"] = True
        p.pop("why_not_runnable", None)
        runnable += 1
    # Only when every staged file is the root's or below its folder: a stage that brings a file from
    # elsewhere (reference/tests/helpers/support.rt) is still needed.
    top = os.path.dirname(p["root"]) + "/"
    if p.get("stage") and all(s["from"].startswith(top) for s in p["stage"]):
        p["app"]["root"] = p["root"]
        p["stage"] = []
        staged += 1
json.dump(c, open(sys.argv[2], "w"), indent=1)
print("made %d stage0_cannot programs runnable; unstaged %d programs" % (runnable, staged))
