#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""The "have we covered everything" check.

  coverage.py [--max-milestone M4] [--json coverage.json] [--all]

For every target-specific module and function it asks two things:
  - does a test exercise it: an `exercises` edge from a test node to the node itself (exact), to its
    module (module), or only to its crate (crate: weak, a crate test may not reach the function);
  - does a package own it: an `owns` edge from a PLAN.md package, or an owner inferred from its crate.
It prints the nodes that no test covers and no package owns, which nobody would port or check, and
writes the full table with --json. The test map itself is in graph.json (level "test"): ladder rungs
and feature groups from tools/arm64-ladder/catalog.json, x86-oracle families, a64-harness folders,
crate tests/ folders, tools/arm64-port/P* and runtime/darwin/tests. It is approximate (README.md).
"""

import argparse
import os
import sys

sys.dont_write_bytecode = True  # keep the folder clean
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graphlib import GRAPH, HERE, STATUS, Graph, load_json, save_json  # noqa: E402
from frontier import State  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--graph", default=GRAPH)
    ap.add_argument("--status", default=STATUS)
    ap.add_argument("--max-milestone", default="M4")
    ap.add_argument("--json", default=os.path.join(HERE, "coverage.json"))
    ap.add_argument("--all", action="store_true", help="also list nodes that are covered or deferred")
    args = ap.parse_args()
    g = Graph.load(args.graph)
    S = State(g, load_json(args.status, {"nodes": {}}), args.max_milestone, True)
    tested = {}
    for e in g.edges:
        if e["kind"] == "exercises":
            tested.setdefault(e["to"], []).append(e["from"])
    rows = []
    for nid, n in g.nodes.items():
        if n.get("level") not in ("module", "function") or n.get("class") != "target-specific":
            continue
        mod = n.get("module") if n["level"] == "function" else nid
        crate = g.nodes.get(mod, {}).get("crate") if mod else None
        how, tests = None, []
        if nid in tested:
            how, tests = "exact", tested[nid]
        elif mod in tested:
            how, tests = "module", tested[mod]
        elif crate in tested:
            how, tests = "crate", tested[crate]
        owners = S.owners.get(mod, [])
        inferred = S.inferred.get(mod, [])
        st = S.get(nid)
        rows.append({"node": nid, "level": n["level"], "status": st, "why": S.why.get(nid),
                     "milestone": n.get("milestone"), "severity": n.get("severity"), "strong": n.get("strong"),
                     "tested": how, "tests": sorted(set(tests))[:6], "owners": owners, "inferred_owner": inferred,
                     "evidence": n.get("evidence", [])[:2]})
    open_st = {"todo", "failed", "doing"}
    summary = {}
    for r in rows:
        k = (r["level"], r["status"], r["tested"] or "untested", "owned" if r["owners"] else
             ("inferred" if r["inferred_owner"] else "unowned"))
        summary["/".join(k)] = summary.get("/".join(k), 0) + 1
    gaps = [r for r in rows if r["status"] in open_st and r["tested"] in (None, "crate") and not r["owners"]]
    untested_owned = [r for r in rows if r["status"] in open_st and r["tested"] is None and r["owners"]]
    save_json(args.json, {"summary": summary, "uncovered_unowned": gaps, "untested_but_owned": untested_owned,
                          "rows": rows if args.all else [r for r in rows if r["status"] in open_st]})
    print("target-specific nodes: %d (modules %d, functions %d)" % (
        len(rows), sum(r["level"] == "module" for r in rows), sum(r["level"] == "function" for r in rows)))
    by = {}
    for r in rows:
        by.setdefault(r["status"], [0, 0])
        by[r["status"]][0] += 1
        by[r["status"]][1] += r["tested"] is not None
    print("by status (count, with some test):", {k: tuple(v) for k, v in sorted(by.items())})
    mods = [r for r in gaps if r["level"] == "module"]
    print("open target-specific modules with no test (or only a crate-level one) and no owning package: %d" % len(mods))
    for r in sorted(mods, key=lambda r: r["node"]):
        print("  %-70s %-6s %-8s tested=%-6s inferred=%s %s" % (r["node"][4:], r["milestone"], r["status"], r["tested"],
                                                              ",".join(x[4:] for x in r["inferred_owner"]) or "-",
                                                              ",".join(r["strong"] or [])))
    fm = [r for r in gaps if r["level"] == "function"]
    print("... and %d such functions; %d open owned nodes have no test at all" % (len(fm), len(untested_owned)))
    print("wrote", args.json)


if __name__ == "__main__":
    main()
