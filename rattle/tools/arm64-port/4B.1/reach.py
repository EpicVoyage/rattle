#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""4B.1: which runtime functions the macOS runtime reaches, from the planner's graph.

Forward closure over function-level `calls`, `calls-exact` and `refs` edges, from the macOS
runtime's entry `macos_arm64.rt::object`, staying inside compiler/backend/runtime. It prints every
reached function of the runtime crate that is outside src/macos_arm64*, and fails (exit 1) if one
of them lies in a Linux-only file. `--from FN` starts elsewhere (repeatable); `--forbid PATH` adds
a file to the Linux-only list (a negative control: forbid lib.rt, which the closure must reach).

    nice -n 10 python3 -I tools/arm64-port/4B.1/reach.py [graph.json]
"""

import json
import sys

LINUX_ONLY = [
    "compiler/backend/runtime/src/calls.rt",
    "compiler/backend/runtime/src/launch.rt",
    "compiler/backend/runtime/src/pages.rt",
    "compiler/backend/runtime/src/report.rt",
    "compiler/backend/runtime/src/slots.rt",
    "compiler/backend/runtime/src/vdso.rt",
    "compiler/backend/runtime/src/futex.rt",
    "compiler/backend/runtime/src/thread.rt",
    "compiler/backend/runtime/src/linux.rt",
]

FUNCTION_EDGES = {"calls", "calls-exact", "refs"}


def main(argv):
    graph_path = "tools/arm64-port/graph/graph.json"
    starts, forbid = [], list(LINUX_ONLY)
    args = iter(argv[1:])
    for arg in args:
        if arg == "--from":
            starts.append(next(args))
        elif arg == "--forbid":
            forbid.append(next(args))
        else:
            graph_path = arg
    if not starts:
        starts = ["fn:compiler/backend/runtime/src/macos_arm64.rt::object"]

    graph = json.load(open(graph_path))
    nodes = graph["nodes"]
    if isinstance(nodes, list):
        nodes = {n["id"]: n for n in nodes}
    out = {}
    for edge in graph["edges"]:
        if edge["kind"] in FUNCTION_EDGES:
            out.setdefault(edge["from"], []).append(edge)

    for start in starts:
        if start not in nodes:
            print(f"missing start node {start}")
            return 2

    prefix = "fn:compiler/backend/runtime/"
    seen, parent, todo = set(starts), {}, list(starts)
    while todo:
        here = todo.pop()
        for edge in out.get(here, []):
            there = edge["to"]
            if not there.startswith(prefix) or there in seen:
                continue
            seen.add(there)
            parent[there] = (here, edge["kind"], edge.get("how"), edge.get("line"))
            todo.append(there)

    def path_of(fn):
        return fn[3:].split("::", 1)[0]

    def chain(fn):
        steps = [fn]
        while steps[-1] in parent:
            steps.append(parent[steps[-1]][0])
        return " -> ".join(reversed(steps))

    bad = 0
    shared = sorted(f for f in seen if "/src/macos_arm64" not in f)
    print(f"reached {len(seen)} runtime functions from {', '.join(starts)}")
    print(f"outside src/macos_arm64*: {len(shared)}")
    for fn in shared:
        mark = "LINUX-ONLY" if path_of(fn) in forbid else "ok"
        if mark != "ok":
            bad += 1
        how = parent.get(fn)
        print(f"  {mark:10} {fn}   via {how[1]}/{how[2]} line {how[3]}" if how else f"  {mark} {fn}")
        if mark != "ok":
            print(f"             chain: {chain(fn)}")
    print(f"linux-only functions reached: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
