#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""The ready frontier of the arm64 port and the next wave plan, from graph.json and status.json.

  frontier.py plan [--n 8] [--wave wave4] [--max-milestone M4] [--out wave4.plan.json]
  frontier.py mark NODE... --status done|failed|doing|todo --evidence "what passed" [--test CMD]
  frontier.py seed            (writes status.json from what is known now; see README.md)
  frontier.py show NODE       (effective status, why, deps)

NODE is a graph id (pkg:P3.6, mod:compiler/..., fn:...), or a package id like P3.6.
Reads graph.json and status.json; writes only status.json and *.plan.json next to this file.
"""

import argparse
import os
import re
import subprocess
import sys
import time

sys.dont_write_bytecode = True  # keep the folder clean
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graphlib import DEPENDS, GRAPH, HERE, REPO, STATUS, TOP, Graph, git, load_json, save_json, sha, tarjan  # noqa: E402

MILESTONES = ["M0", "M1", "M2", "M3", "M4", "M5", "M6", "M7", "other"]
CODE_DEPS = {"uses", "calls", "calls-exact", "path-ref", "imports", "refs"}
TWIN_PACKAGES = {  # the twin crates the x86-shaped API and the x86 AnTT backend are covered by
    "x86-api": ["pkg:P3.4a", "pkg:P3.4b", "pkg:P3.4c"],
    "bootstrap/backend/": ["pkg:P1.2", "pkg:P1.3", "pkg:P1.4", "pkg:P1.5", "pkg:P1.6", "pkg:P1.7", "pkg:P1.8",
                           "pkg:P1.9", "pkg:P1.10"],
    "library-linux": ["pkg:P2.2"],  # std stays Linux-shaped over the shim (PLAN.md section 5)
}
LIBRARY_COVERED = {"linux_syscall", "proc", "target_name"}
RANK = {"doing": 0, "failed": 1, "todo": 2, "done": 3}


def norm(nid):
    if re.match(r"P\d\.\d+[a-c]?$", nid):
        return "pkg:" + nid
    return nid


def ms_index(ms):
    return MILESTONES.index(ms) if ms in MILESTONES else len(MILESTONES)


def dirty_files():
    out = git("status", "--short", "--untracked-files=all")
    files = []
    for line in out.split("\n"):
        if len(line) > 3:
            p = line[3:].split(" -> ")[-1]
            if p.startswith("rattle/"):
                files.append(p[len("rattle/"):])
    return files


class State:
    """Effective status of every node: explicit (status.json) or derived, with the reason."""

    def __init__(self, g, status, max_ms="M4", git_locks=True, assume_done=()):
        self.g = g
        self.assume_done = set(assume_done)
        self.st = status.get("nodes", {})
        self.max_ms = ms_index(max_ms)
        self.cache = {}
        self.why = {}
        self.owners = {}
        for e in g.edges:
            if e["kind"] == "owns":
                self.owners.setdefault(e["to"], []).append(e["from"])
        self.in_flight = set(status.get("in_flight", []))
        if git_locks:
            self.in_flight |= set(dirty_files())
        self.module_of_path = {n["path"]: nid for nid, n in g.nodes.items() if n.get("level") == "module" and n.get("path")}
        # an unowned target-specific module is inferred to belong to the packages that own others of its crate
        by_crate = {}
        for m, os_ in self.owners.items():
            c = g.nodes.get(m, {}).get("crate")
            if c and c.startswith("crate:") and not c.startswith("crate:antt:"):
                by_crate.setdefault(c, set()).update(os_)
        self.inferred = {}
        for nid, n in g.nodes.items():
            if n.get("level") == "module" and n.get("class") == "target-specific" and nid not in self.owners:
                c = n.get("crate")
                if c in by_crate:
                    self.inferred[nid] = sorted(by_crate[c])

    def responsible(self, nid):
        """The first owner, in plan order, that is not done: whose work the file is now."""
        def key(p):
            return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p)]
        for o in sorted(self.owners.get(nid) or self.inferred.get(nid, []), key=key):
            if self.get(o) != "done":
                return o
        return None

    def explicit(self, nid):
        s = self.st.get(nid)
        return s.get("status") if s else None

    def get(self, nid):
        if nid in self.cache:
            return self.cache[nid]
        self.cache[nid] = "todo"  # guard
        s, why = self._get(nid)
        self.cache[nid] = s
        self.why[nid] = why
        return s

    def _get(self, nid):
        n = self.g.nodes.get(nid, {})
        ex = self.explicit(nid)
        if ex == "doing" and nid in self.assume_done:
            return "done", "assumed done for look-ahead (still doing in status.json)"
        if ex:
            return ex, "status.json"
        lvl = n.get("level")
        if lvl == "package":
            return "todo", "no entry in status.json"
        if lvl == "test":
            return "neutral", "a test"
        if lvl == "function":
            m = n.get("module")
            ms = self.get(m) if m else "todo"
            if n.get("class") == "target-neutral":
                return "neutral", "function is target-neutral"
            if ms in ("done", "doing", "failed", "covered", "deferred"):
                return ms, "from its module %s" % m
            if n.get("class") == "ported":
                return "done", "ported by location"
            return ("todo" if n.get("class") == "target-specific" else "neutral"), "class %s" % n.get("class")
        if lvl == "crate":
            return ("neutral" if n.get("class") == "target-neutral" else "summary"), "crate status is its modules'"
        cls = n.get("class")
        path = n.get("path", "")
        owners = self.owners.get(nid, [])
        if owners:
            doing = [o for o in owners if self.get(o) == "doing"]
            resp = self.responsible(nid)
            if doing:
                return "doing", "owned by %s (doing)" % ", ".join(doing)
            if resp:
                return self.get(resp), "the next owner not done is %s (owners %s)" % (resp, ", ".join(sorted(owners)))
            if cls != "target-neutral":
                return "done", "every owner is done: %s" % ", ".join(sorted(owners))
        if path in self.in_flight and cls != "target-neutral":
            return "doing", "being edited now (git status)"
        if cls == "ported":
            return "done", "arm64 side, ported by location"
        if cls in ("target-neutral", None):
            return "neutral", "target-neutral"
        if cls == "unknown":
            return "neutral", "unknown (external or generated)"
        # target-specific
        if n.get("severity") == "x86-api":
            ok = [self.get(p) for p in TWIN_PACKAGES["x86-api"]]
            if all(s == "done" for s in ok):
                return "covered", "x86-shaped assembler API only; the A64 twin (P3.4a-c) lowers it"
        if path.startswith("library/") and set(n.get("strong", [])) <= LIBRARY_COVERED:
            if self.get("pkg:P2.2") == "done":
                return "covered", "std stays Linux-shaped over the shim (P2.2)"
        if path.startswith("bootstrap/backend/"):
            if all(self.get(p) == "done" for p in TWIN_PACKAGES["bootstrap/backend/"]):
                return "covered", "x86 AnTT backend; its twin bootstrap/backend-a64 reached M1"
        twin = n.get("twin")
        if twin:
            ts = self.get(twin) if twin in self.g.nodes else ("done" if twin.startswith("dir:") else "todo")
            if ts in ("done", "covered"):
                return "covered", "twin %s is done" % twin
            if ts == "doing":
                return "doing", "twin %s is being written" % twin
        if ms_index(n.get("milestone", "other")) > self.max_ms:
            return "deferred", "milestone %s is after the plan horizon" % n.get("milestone")
        return "todo", "target-specific, no owner done"


# ---------------------------------------------------------------------------------------------


def lines_of_plan(text):
    m = re.search(r"\d[\d,]*", text or "")
    return int(m.group(0).replace(",", "")) if m else 50


def weight(g, nid):
    n = g.nodes[nid]
    if n["level"] == "package":
        return max(1, lines_of_plan(n.get("plan_lines") or ""))
    fl = [g.nodes[f] for f in g.deps(nid, {"contains"}) if g.nodes.get(f, {}).get("level") == "function"
          and g.nodes[f].get("class") == "target-specific"]
    return max(1, sum(f.get("lines", 1) for f in fl) if fl else min(n.get("lines", 1), 400))


def build_units(g, S):
    """Remaining work: modules and packages whose effective status is todo, doing or failed."""
    units = {}
    for nid, n in g.nodes.items():
        if n.get("level") not in ("module", "package"):
            continue
        s = S.get(nid)
        if s in ("todo", "doing", "failed"):
            if n["level"] == "module" and ms_index(n.get("milestone", "other")) > S.max_ms and s == "todo":
                continue
            units[nid] = s
    return units


def effective_deps(g, S, units):
    """For each unit: the non-neutral nodes it depends on, looking through target-neutral modules."""
    mod_succ = {}
    for nid, n in g.nodes.items():
        if n.get("level") == "module":
            mod_succ[nid] = sorted(set(t for t in g.deps(nid, CODE_DEPS)
                                       if g.nodes.get(t, {}).get("level") == "module" and t != nid))
    neutral = {nid for nid in mod_succ if S.get(nid) in ("neutral", "done", "covered")}
    # reach[n] for a neutral n: non-neutral modules reached through neutral ones
    comps = tarjan(sorted(neutral), lambda n: [t for t in mod_succ.get(n, []) if t in neutral])
    reach = {}
    for comp in comps:
        acc = set()
        cset = set(comp)
        for n in comp:
            for t in mod_succ.get(n, []):
                if t in cset:
                    continue
                if t in neutral:
                    acc |= reach.get(t, set())
                else:
                    acc.add(t)
        for n in comp:
            reach[n] = acc
    deps = {}
    for u in units:
        n = g.nodes[u]
        d = set()
        through = set()
        if n["level"] == "module":
            for t in mod_succ.get(u, []):
                if t in neutral:
                    d.add(t)  # satisfied, but listed
                    through |= reach.get(t, set())
                else:
                    d.add(t)
            resp = S.responsible(u)
            if resp:
                d |= set(g.deps(resp, {"plan-dep"}))
                if u not in S.owners and S.get(resp) == "doing":
                    d.add(resp)  # inferred to a package in progress: wait for it, or ask its agent
        else:
            d |= set(g.deps(u, {"plan-dep"}))
            for f in g.deps(u, {"owns"}):
                if f in units and S.responsible(f) == u:
                    d.add(f)
        d.discard(u)
        through.discard(u)
        deps[u] = (d, through)
    return deps


def satisfied(S, nid):
    return S.get(nid) in ("done", "neutral", "covered")


def plan(args):
    g = Graph.load(args.graph)
    status = load_json(args.status, {"nodes": {}})
    assume = set()
    if args.after_doing:
        # a doing package is assumed to pass only if everything it depends on in the plan is done or assumed
        doing = {nid for nid, e in status.get("nodes", {}).items() if nid.startswith("pkg:") and e.get("status") == "doing"}
        explicit = status.get("nodes", {})
        changed = True
        while changed:
            changed = False
            for p in sorted(doing - assume):
                def ok(d, seen=set()):
                    st = explicit.get(d, {}).get("status")
                    return st == "done" or d in assume
                if all(ok(d) for d in g.deps(p, {"plan-dep"})):
                    assume.add(p)
                    changed = True
    S = State(g, status, args.max_milestone, not args.no_git_locks, assume)
    units = build_units(g, S)
    deps = effective_deps(g, S, units)
    # graph of remaining units; SCCs as one unit
    succ = {u: sorted(t for t in (deps[u][0] | deps[u][1]) if t in units) for u in units}
    comps = tarjan(sorted(units), lambda u: succ[u])
    comp_of = {}
    for i, c in enumerate(comps):
        for u in c:
            comp_of[u] = i
    cycles = [sorted(c) for c in comps if len(c) > 1]
    csucc = {i: set() for i in range(len(comps))}
    for u in units:
        for t in succ[u]:
            if comp_of[t] != comp_of[u]:
                csucc[comp_of[u]].add(comp_of[t])
    cw = {i: sum(weight(g, u) for u in c) for i, c in enumerate(comps)}
    # ready: todo components whose deps outside are all satisfied
    ready = []
    blocked = {}
    for i, c in enumerate(comps):
        st = {units[u] for u in c}
        if st != {"todo"} and not (st <= {"todo", "failed"}):
            continue
        bad = set()
        for u in c:
            d, through = deps[u]
            for t in d | through:
                if t in comp_of and comp_of[t] == i:
                    continue
                if not satisfied(S, t):
                    bad.add(t)
        if bad:
            blocked[i] = bad
        else:
            ready.append(i)
    # critical path: longest weighted chain of remaining target-specific work (tarjan gives sinks first)
    best = {}
    nxt = {}
    for i in range(len(comps)):
        tail = max(csucc[i], key=lambda j: best[j], default=None)
        best[i] = cw[i] + (best[tail] if tail is not None else 0)
        nxt[i] = tail
    # unblocks: number of remaining components that depend on i (transitively)
    rev = {i: set() for i in range(len(comps))}
    for i, s in csucc.items():
        for j in s:
            rev[j].add(i)
    down = {}
    for i in reversed(range(len(comps))):  # sources first is reverse of sinks-first
        pass
    order = list(range(len(comps)))
    order.reverse()  # sources before sinks
    memo = {}

    def dependents(i):
        if i in memo:
            return memo[i]
        seen, stack = set(), list(rev[i])
        while stack:
            j = stack.pop()
            if j in seen:
                continue
            seen.add(j)
            stack.extend(rev[j])
        memo[i] = seen
        return seen
    # the critical path starts at the component with the longest chain
    start = max(range(len(comps)), key=lambda i: best[i], default=None)
    cpath = []
    while start is not None:
        cpath.append(start)
        start = nxt[start]
    # the chain read in work order: deepest dependency first
    cpath_work = list(reversed(cpath))
    on_cp = set(cpath)
    # priority among ready components
    def prio(i):
        return (0 if i in on_cp else 1, -len(dependents(i)), -best[i], min(comps[i]))
    ready.sort(key=prio)
    # files of doing packages and in-flight edits are off limits
    doing_files = {}
    for nid, n in g.nodes.items():
        if n.get("level") == "package" and status.get("nodes", {}).get(nid, {}).get("status") == "doing":
            doing_files[nid[4:]] = sorted(set(n.get("files", [])) | set(n.get("wave_files", [])) |
                                          set(status.get("nodes", {}).get(nid, {}).get("files", [])))
    locked = set(S.in_flight)
    for fs in doing_files.values():
        locked |= set(fs)

    def files_of(u):
        n = g.nodes[u]
        if n["level"] == "module":
            return {n["path"]}
        fs = set(n.get("files", []))
        return {f for f in fs if f in S.module_of_path and S.get(S.module_of_path[f]) in ("todo", "failed")} or fs

    # group ready components into conflict-free packages: shared files merge; then by owner or crate
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def key_of(i):
        u = comps[i][0]
        n = g.nodes[u]
        if n["level"] == "package":
            return u
        own = S.responsible(u)
        if own:
            return own
        return n.get("crate") or u

    file_owner = {}
    usable = []
    skipped_locked = []
    for i in ready:
        fs = set()
        for u in comps[i]:
            fs |= files_of(u)
        if fs & locked:
            skipped_locked.append((i, sorted(fs & locked)))
            continue
        usable.append(i)
        find(i)
        for f in fs:
            if f in file_owner:
                parent[find(i)] = find(file_owner[f])
            else:
                file_owner[f] = i
        k = ("key", key_of(i))
        if k in file_owner:
            parent[find(i)] = find(file_owner[k])
        else:
            file_owner[k] = i
    groups = {}
    for i in usable:
        groups.setdefault(find(i), []).append(i)
    glist = sorted(groups.values(), key=lambda gs: min(prio(i) for i in gs))
    # split big groups so one agent can do one package (by weight)
    cap = args.max_lines
    packages = []
    for gs in glist:
        gs = sorted(gs, key=prio)
        cur, w = [], 0
        for i in gs:
            if cur and w + cw[i] > cap and g.nodes[comps[i][0]]["level"] != "package":
                packages.append(cur)
                cur, w = [], 0
            cur.append(i)
            w += cw[i]
        if cur:
            packages.append(cur)
    # chain absorption: a blocked component of the same crate or owner whose only open dependencies are
    # already in a package goes into it, after them (one agent does the chain in order)
    taken = set(i for gs in packages for i in gs)
    for gs in packages:
        if g.nodes[comps[gs[0]][0]]["level"] == "package":
            continue
        key = key_of(gs[0])
        members = set(u for i in gs for u in comps[i])
        w = sum(cw[i] for i in gs)
        grew = True
        while grew:
            grew = False
            for i, bad in sorted(blocked.items()):
                if i in taken or key_of(i) != key or w + cw[i] > cap:
                    continue
                if bad <= members:
                    fs = set(f for u in comps[i] for f in files_of(u))
                    if fs & locked:
                        continue
                    gs.append(i)
                    taken.add(i)
                    members |= set(comps[i])
                    w += cw[i]
                    grew = True
    absorbed = taken - set(usable)
    chosen = packages[:args.n]
    rest = packages[args.n:]
    wave_files = []
    out_pkgs = []
    tests_by_node = {}
    for e in g.edges:
        if e["kind"] == "exercises":
            tests_by_node.setdefault(e["to"], []).append(e["from"])
    for k, gs in enumerate(chosen, 1):
        members = [u for i in gs for u in comps[i]]
        files = sorted(set(f for u in members for f in files_of(u)))
        wave_files.append(files)
        nodes_out = []
        tests = {}
        to_write = []
        sat = set()
        for u in members:
            n = g.nodes[u]
            fns = []
            for f in g.deps(u, {"contains"}):
                fn = g.nodes.get(f, {})
                if fn.get("level") == "function" and fn.get("class") == "target-specific":
                    fns.append({"id": f, "line": fn.get("line"), "severity": fn.get("severity"),
                                "evidence": fn.get("evidence", [])[:2]})
                    tl = tests_by_node.get(f, [])
                    for t in tl:
                        tests[t] = tests.get(t, 0) + 1
                    if not tl:
                        to_write.append(f)
            if n["level"] == "module" and not fns and n.get("class") == "target-specific":
                to_write.append(u)  # no function nodes here (outside compiler/backend): one test per module
            nodes_out.append({"id": u, "level": n["level"], "status": S.get(u), "why": S.why.get(u),
                              "owners": S.owners.get(u), "inferred_owner": S.inferred.get(u),
                              "class": n.get("class"), "severity": n.get("severity"), "milestone": n.get("milestone"),
                              "strong": n.get("strong"), "evidence": n.get("evidence", [])[:4],
                              "target_specific_functions": fns[:40], "functions_more": max(0, len(fns) - 40)})
            for t in tests_by_node.get(u, []) + tests_by_node.get(n.get("crate") or "", []):
                tests[t] = tests.get(t, 0) + 1
            d, through = deps[u]
            sat |= {x for x in d | through if satisfied(S, x) and not g.nodes.get(x, {}).get("class") == "target-neutral"}
            if n["level"] == "package":
                sat |= set(g.deps(u, {"plan-dep"}))
        sugg = []
        for t, c in sorted(tests.items(), key=lambda x: -x[1])[:8]:
            tn = g.nodes[t]
            sugg.append({"test": t, "kind": tn.get("kind"), "command": tn.get("command"),
                         "programs": tn.get("smallest", [])[:5], "covers": c})
        pn = g.nodes[members[0]]
        out_pkgs.append({
            "id": "%s.%d" % (args.wave.upper().replace("WAVE", "W"), k),
            "title": (pn.get("name") if pn["level"] == "package" else
                      "port %s (%s)" % (pn.get("crate", "").replace("crate:", ""), ", ".join(
                          os.path.basename(g.nodes[u]["path"]) for u in members[:4]) + (" ..." if len(members) > 4 else ""))),
            "plan_package": members[0][4:] if pn["level"] == "package" else
            (S.responsible(members[0]) or "")[4:] or None,
            "milestone": min((g.nodes[u].get("milestone", "other") for u in members), key=ms_index),
            "on_critical_path": any(i in on_cp for i in gs),
            "unblocks": len(set().union(*(dependents(i) for i in gs))),
            "weight_lines": sum(cw[i] for i in gs),
            "cycle": any(len(comps[i]) > 1 for i in gs),
            "nodes": nodes_out,
            "may_edit": files,
            "deps_satisfied": sorted(sat)[:60],
            "suggested_tests": sugg,
            "tests_to_write": [{"node": f, "test": "a small oracle-style program for %s: call it on edge inputs and "
                                "compare with the x86 build (tools/x86-oracle style) or a clang/macOS reference; "
                                "add it to tools/arm64-port/<wave>/ and to the test map" % f.split("::", 1)[-1]}
                               for f in to_write[:20]],
            "tests_to_write_more": max(0, len(to_write) - 20),
        })
    for k, p in enumerate(out_pkgs):
        others = sorted(set(f for j, fs in enumerate(wave_files) if j != k for f in fs))
        crates_here = {g.nodes[S.module_of_path[f]].get("crate") for f in p["may_edit"] if f in S.module_of_path}
        near = sorted(d for d, fs in doing_files.items()
                      if any(g.nodes.get(S.module_of_path.get(f, ""), {}).get("crate") in crates_here for f in fs))
        if near:
            p["warning"] = "shares a crate with doing package(s) %s: coordinate, or wait for them" % ", ".join(near)
        p["must_not_edit"] = {
            "doing_packages": doing_files,
            "in_flight": sorted(S.in_flight),
            "other_wave_packages": others,
        }
    # shared blockers: remaining nodes that block several blocked components
    count = {}
    for i, bad in blocked.items():
        for t in bad:
            count[t] = count.get(t, 0) + 1
    shared = sorted(count.items(), key=lambda x: -x[1])[:25]
    # stale: done nodes whose hash changed since their green run
    stale = []
    for nid, s in status.get("nodes", {}).items():
        if s.get("status") == "done" and nid in g.nodes:
            h = s.get("own_hash")
            if h and g.nodes[nid].get("own_hash") != h:
                stale.append({"id": nid, "green": s.get("green_commit") or s.get("evidence", "")[:60],
                              "by": s.get("by")})
    # code dependencies that run against the plan order: a module of package A uses one of package B,
    # but B comes after A in the plan (B depends on A, transitively)
    def plan_closure(p):
        seen, stack = set(), [p]
        while stack:
            x = stack.pop()
            for t in g.deps(x, {"plan-dep"}):
                if t not in seen:
                    seen.add(t)
                    stack.append(t)
        return seen
    pc = {nid: plan_closure(nid) for nid, n in g.nodes.items() if n.get("level") == "package"}
    inversions = []
    for e in g.edges:
        if e["kind"] not in CODE_DEPS:
            continue
        a, b = S.owners.get(e["from"], []), S.owners.get(e["to"], [])
        for pa in a:
            for pb in b:
                if pa != pb and pa in pc.get(pb, set()) and not (S.get(pa) == "done" and S.get(pb) == "done"):
                    inversions.append({"from": e["from"], "to": e["to"], "kind": e["kind"], "line": e.get("line"),
                                       "package_from": pa, "package_to": pb,
                                       "note": "%s comes before %s in the plan, but its file uses one %s changes" % (pa, pb, pb)})
    seen_inv = set()
    inv = []
    for x in inversions:
        k = (x["from"], x["to"], x["package_from"], x["package_to"])
        if k not in seen_inv:
            seen_inv.add(k)
            inv.append(x)
    gaps = [{"node": nid, "status": S.get(nid), "inferred_owner": S.inferred.get(nid), "milestone": n.get("milestone"),
             "strong": n.get("strong"), "evidence": n.get("evidence", [])[:2]}
            for nid, n in g.nodes.items() if n.get("level") == "module" and n.get("class") == "target-specific"
            and nid not in S.owners and S.get(nid) in ("todo", "failed")]
    summary = {}
    for nid, n in g.nodes.items():
        if n.get("level") in ("module",) and n.get("class") == "target-specific":
            summary[S.get(nid)] = summary.get(S.get(nid), 0) + 1
    result = {
        "wave": args.wave,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "graph_head": g.data["meta"].get("git_head"),
        "max_milestone": args.max_milestone,
        "assumed_done": sorted(assume),
        "target_specific_modules_by_status": summary,
        "remaining_units": len(units),
        "ready_components": len(ready),
        "ready_locked_out": [{"nodes": comps[i], "locked_files": fs} for i, fs in skipped_locked][:40],
        "ready": [{"nodes": comps[i], "weight": cw[i], "on_critical_path": i in on_cp,
                   "unblocks": len(dependents(i))} for i in ready],
        "critical_path": [{"nodes": comps[i], "status": sorted({units[u] for u in comps[i]}), "weight": cw[i]}
                          for i in cpath_work],
        "critical_path_weight": best[cpath[0]] if cpath else 0,
        "cycles": cycles,
        "absorbed_after_ready": sorted(u for i in absorbed for u in comps[i]),
        "stage1_crates_deferred_by_path": sorted(nid for nid, n in g.nodes.items() if n.get("level") == "crate"
                                                 and n.get("in_stage1") and ms_index(n.get("milestone", "other")) > S.max_ms
                                                 and n.get("class") == "target-specific"),
        "packages": out_pkgs,
        "not_planned_ready_groups": [[u for i in gs for u in comps[i]] for gs in rest][:40],
        "shared_blockers": [{"node": t, "blocks": c, "status": S.get(t), "why": S.why.get(t)} for t, c in shared],
        "stale_since_green": stale,
        "plan_vs_code_inversions": inv[:100],
        "unowned_target_specific": gaps,
    }
    out = args.out or os.path.join(HERE, "%s.plan.json" % args.wave)
    save_json(out, result)
    # short text summary
    print("wave plan:", out)
    if assume:
        print("look-ahead: assumed to pass:", ", ".join(sorted(x[4:] for x in assume)))
    print("target-specific modules by status:", summary)
    print("remaining units: %d, ready components: %d (%d locked out by doing/in-flight files)" %
          (len(units), len(ready), len(skipped_locked)))
    print("critical path (%d components, weight %s):" % (len(cpath), result["critical_path_weight"]))
    for c in result["critical_path"][:30]:
        print("   ", ",".join(c["nodes"][:3]) + (" +%d" % (len(c["nodes"]) - 3) if len(c["nodes"]) > 3 else ""), c["status"])
    for p in out_pkgs:
        print("%s [%s%s] %s: %d files, unblocks %d, weight %d" % (p["id"], p["milestone"], " CP" if p["on_critical_path"] else "",
                                                                 p["title"][:70], len(p["may_edit"]), p["unblocks"], p["weight_lines"]))
    print("cycles among remaining units:", len(cycles))
    print("plan-vs-code inversions:", len(inv), "; unowned target-specific modules (todo):", len(gaps),
          "; stale since green:", len(stale))
    return result


def show(args):
    g = Graph.load(args.graph)
    status = load_json(args.status, {"nodes": {}})
    S = State(g, status, args.max_milestone, not args.no_git_locks)
    for nid in args.nodes:
        nid = norm(nid)
        n = g.nodes.get(nid)
        if not n:
            print(nid, "not in graph")
            continue
        s = S.get(nid)
        print(nid, "->", s, "(%s)" % S.why.get(nid))
        print("   class:", n.get("class"), n.get("severity"), n.get("strong"), "milestone:", n.get("milestone"))
        for e in n.get("evidence", [])[:6]:
            print("   evidence:", e["kind"], e["at"], e["text"][:80])
        ds = g.deps(nid, DEPENDS)
        print("   depends on %d:" % len(ds), ", ".join("%s=%s" % (d, S.get(d)) for d in ds[:12]))
        print("   owners:", S.owners.get(nid))


def mark(args):
    g = Graph.load(args.graph)
    status = load_json(args.status, {"nodes": {}})
    head = git("rev-parse", "--short", "HEAD").strip()
    for nid in args.nodes:
        nid = norm(nid)
        if nid not in g.nodes:
            print("warning: %s is not in graph.json" % nid, file=sys.stderr)
        e = status["nodes"].setdefault(nid, {})
        e["status"] = args.status_value
        e["evidence"] = args.evidence or e.get("evidence", "")
        if args.test:
            e.setdefault("tests", []).append({"command": args.test, "result": args.status_value,
                                             "when": time.strftime("%Y-%m-%d")})
        if nid in g.nodes:
            e["own_hash"] = g.nodes[nid].get("own_hash")
            e["hash"] = g.nodes[nid].get("hash")
            # a package's green run covers its files
            if nid.startswith("pkg:") and args.status_value == "done":
                for f in g.deps(nid, {"owns"}):
                    fe = status["nodes"].setdefault(f, {})
                    fe.update(by=nid, own_hash=g.nodes[f].get("own_hash"), hash=g.nodes[f].get("hash"),
                              green_commit=head, evidence="green with " + nid)
                    others = [o for o in g.users(f, {"owns"}) if o != nid
                              and status["nodes"].get(o, {}).get("status") != "done"]
                    if others:  # another package still has work in this file: keep only the green hash
                        fe.pop("status", None)
                        fe["open_owners"] = sorted(others)
                    else:
                        fe["status"] = "done"
        e["when"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        e["green_commit"] = head if args.status_value == "done" else e.get("green_commit")
    save_json(args.status, status)
    print("updated", args.status)


def file_hash_at(commit, path):
    p = subprocess.run(["git", "-C", TOP, "show", "%s:rattle/%s" % (commit, path)], capture_output=True)
    if p.returncode != 0:
        return None
    return sha(p.stdout.decode("utf-8", "surrogateescape"))


def seed(args):
    """status.json from what is known on 2026-12-19: M0/M1 and the wave-1/2 packages done (wave1.json,
    wave2.json, ARM64-MACOS.md), wave 3 in progress."""
    g = Graph.load(args.graph)
    old = load_json(args.status, {})
    done = ["P0.1", "P0.2", "P0.3", "P1.1", "P1.2", "P1.3", "P1.4", "P1.5", "P1.6", "P1.7", "P1.8", "P1.9", "P1.10",
            "P2.2", "P3.1", "P3.2", "P3.3", "P3.4a", "P3.4b", "P3.4c", "P3.5", "P3.7"]
    doing = {"P2.1": "wave 3", "P2.3": "wave 3", "P2.4": "wave 3", "P3.6": "wave 3",
             "P3.8": "wave 3 side", "P3.9": "wave 3 side", "P4.1": "wave 3 side", "P4.3": "wave 3 side"}
    wave_commit = {}
    for line in git("log", "--format=%h %s", "main..HEAD").split("\n"):
        m = re.match(r"(\w+) arm64-macos wave (\d)", line)
        if m:
            wave_commit["wave" + m.group(2)] = m.group(1)
    PLAN = "/Users/punnerud/Downloads/skjerm/experiments/rattle-arm64"
    evidence = {}
    for w in ("wave1", "wave2"):
        for entry in load_json(os.path.join(PLAN, w + ".json"), []):
            if not isinstance(entry, dict):
                continue
            ids = set(re.findall(r"P\d\.\d+[a-c]?", entry.get("package", "")))
            for a, b, c in re.findall(r"P(\d\.\d+)([a-c])\s*\+\s*P\d\.\d+([a-c])", entry.get("package", "")):
                ids |= {"P%s%s" % (a, b), "P%s%s" % (a, c)}
            tests = [{"name": t.get("name", "")[:100], "command": t.get("command", ""), "result": t.get("result", "")[:160]}
                     for t in entry.get("tests", []) if isinstance(t, dict)]
            for i in ids:
                evidence[i] = (w, entry.get("status"), tests[:6])
    nodes = {}
    for p in done:
        w, st, tests = evidence.get(p, (None, None, []))
        if p == "P1.3":
            w, st, tests = evidence.get("P1.2", (w, st, tests))
        nodes["pkg:" + p] = {"status": "done", "evidence": "%s: %s" % (w or "M0/M1 per ARM64-MACOS.md", st or "done"),
                             "tests": tests, "green_commit": wave_commit.get(w)}
    for p, why in doing.items():
        nodes["pkg:" + p] = {"status": "doing", "evidence": why + " (in progress on 2026-12-19)"}
    # files of done packages: their hash at the green commit, so a later change shows as stale
    order = [c for c in git("log", "--format=%h", "main..HEAD").split()]  # newest first
    def newest_first(p):
        c = nodes["pkg:" + p].get("green_commit")
        return order.index(c) if c in order else len(order)
    for p in sorted(done, key=newest_first):  # a file several waves changed is green as of the last one
        pn = g.nodes.get("pkg:" + p)
        if not pn:
            continue
        commit = nodes["pkg:" + p].get("green_commit")
        for f in g.deps("pkg:" + p, {"owns"}):
            fn = g.nodes.get(f, {})
            if fn.get("level") != "module" or f in nodes:
                continue
            h = file_hash_at(commit, fn["path"]) if commit else None
            nodes[f] = {"status": "done", "by": "pkg:" + p, "green_commit": commit,
                        "own_hash": h or fn.get("own_hash"),
                        "hash_basis": "file at the green commit" if h else "file as seeded (no green commit known)",
                        "evidence": "owned by %s, done" % p}
    data = {
        "about": "Status of the arm64 port's graph nodes: todo, doing, done or failed, with test evidence. "
                 "Package entries (pkg:P...) drive the files they own; frontier.py derives the rest (README.md).",
        "milestones": {"M0": "done", "M1": "done (2026-12-18)"},
        "seeded": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "in_flight": sorted(dirty_files()),
        "in_flight_note": "files that git status showed changed when seeded: other agents are editing them",
        "nodes": nodes,
    }
    if old.get("nodes") and not args.force:
        print("status.json exists; use --force to overwrite", file=sys.stderr)
        return
    save_json(args.status, data)
    print("seeded", args.status, len(nodes), "entries")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--graph", default=GRAPH)
    ap.add_argument("--status", default=STATUS)
    ap.add_argument("--max-milestone", default="M4")
    ap.add_argument("--no-git-locks", action="store_true", help="do not lock files that git status shows changed")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("plan")
    p.add_argument("--n", type=int, default=8)
    p.add_argument("--wave", default="wave4")
    p.add_argument("--out")
    p.add_argument("--max-lines", type=int, default=1500, help="weight cap of one package (target-specific lines)")
    p.add_argument("--after-doing", action="store_true",
                   help="look ahead: plan as if the doing packages pass (their files stay locked)")
    m = sub.add_parser("mark")
    m.add_argument("nodes", nargs="+")
    m.add_argument("--status", dest="status_value", required=True, choices=["todo", "doing", "done", "failed"])
    m.add_argument("--evidence")
    m.add_argument("--test")
    s = sub.add_parser("seed")
    s.add_argument("--force", action="store_true")
    sh = sub.add_parser("show")
    sh.add_argument("nodes", nargs="+")
    args = ap.parse_args()
    if args.cmd == "plan":
        plan(args)
    elif args.cmd == "mark":
        mark(args)
    elif args.cmd == "seed":
        seed(args)
    elif args.cmd == "show":
        show(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
