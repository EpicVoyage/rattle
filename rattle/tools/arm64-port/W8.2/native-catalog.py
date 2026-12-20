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
  a .rs file).
One expectation is Darwin's own (DARWIN_STATUS): a program that runs into a stack's guard, a PROT_NONE
mapping, dies of SIGBUS on macOS (EXC_BAD_ACCESS, KERN_PROTECTION_FAILURE; status 138), where Linux
gives SIGSEGV (139). tools/arm64-port/BUGS1/README.md has the evidence."""
import json, os, sys
c = json.load(open(sys.argv[1]))
# program id: (Linux's status, macOS's status)
DARWIN_STATUS = {"tests/ffi/overflow:overflow": (139, 138)}
runnable = staged = darwin = 0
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
    if p["id"] in DARWIN_STATUS and p["expect"]["status"] == DARWIN_STATUS[p["id"]][0]:
        p["expect"]["status"] = DARWIN_STATUS[p["id"]][1]
        darwin += 1
json.dump(c, open(sys.argv[2], "w"), indent=1)
print("made %d stage0_cannot programs runnable; unstaged %d programs; %d expectations made Darwin's"
      % (runnable, staged, darwin))
