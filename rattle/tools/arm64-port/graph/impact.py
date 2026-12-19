#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""What a change affects, and which tests to rerun for it.

  impact.py FILE...                 files relative to rattle/ (or to the git root, rattle/...)
  impact.py --git A..B              the files and lines git diff A..B changed
  impact.py --commit C              one commit (C^..C)
  impact.py --worktree              what is changed now against HEAD (git status)
  impact.py --report C1 C2 ...      a table: affected set against the whole graph, per commit
  options: --json OUT, --max-tests N, --cutoff (also the rebuild set with early cutoff, from regions.py)

The affected set is the changed nodes plus everything that depends on them (the reverse transitive
closure), at the finest level the graph has: functions in compiler/backend/**, modules elsewhere,
crates for build files. Where the graph is approximate it errs toward including more:
  - a change outside every function of a file counts as a change of the whole module, so every module
    that uses it, and every function of those, is affected;
  - a changed function also affects every function that calls a method or function of that name and
    that the call graph could not resolve (dyn, generics, function pointers);
  - a file that defines macro_rules! affects its whole crate;
  - a BUILD.bazel file affects its crate and every crate above it;
  - for an old commit, lines are mapped to functions only if the file is unchanged since; otherwise
    the whole file counts as changed.
The edges and nodes added that way are marked approximate in the JSON output.
Reads graph.json and git (read-only). Writes only the --json file, if asked.
"""

import argparse
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True  # keep the folder clean
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graphlib import GRAPH, REPO, TOP, Graph, git, read_text, save_json, sha  # noqa: E402
import regions  # noqa: E402

FN_EDGES = {"calls", "calls-exact", "refs"}
MOD_EDGES = {"uses", "calls", "calls-exact", "path-ref", "imports", "refs"}
CRATE_EDGES = {"depends"}


def strip(path):
    return path[len("rattle/"):] if path.startswith("rattle/") else path


def changed_lines(a, b, path):
    """Line ranges on the new side of `git diff -U0 a b -- rattle/path` (b None: the work tree)."""
    args = ["diff", "-U0", a] + ([b] if b else []) + ["--", "rattle/" + path]
    out = git(*args)
    ranges = []
    for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", out, re.M):
        start, count = int(m.group(1)), int(m.group(2) or "1")
        ranges.append((start, start + max(count, 1) - 1))
    return ranges


def same_as_now(commit, path):
    p = subprocess.run(["git", "-C", TOP, "show", "%s:rattle/%s" % (commit, path)], capture_output=True)
    if p.returncode != 0:
        return False
    full = os.path.join(REPO, path)
    if not os.path.exists(full):
        return False
    return sha(p.stdout.decode("utf-8", "surrogateescape")) == sha(read_text(full))


class Impact:
    def __init__(self, g):
        self.g = g
        self.by_path = {}
        self.fns_of = {}
        for nid, n in g.nodes.items():
            if n.get("level") == "module" and n.get("path"):
                self.by_path[n["path"]] = nid
            if n.get("level") == "function":
                self.fns_of.setdefault(n["module"], []).append(nid)
        self.unresolved_by_name = {}
        for nid, n in g.nodes.items():
            for u in n.get("unresolved_calls", []):
                self.unresolved_by_name.setdefault(u.lstrip("."), set()).add(nid)
        self.method_callers = {}
        for e in g.edges:
            if e["kind"] == "calls" and e.get("how") in ("method-name", "assoc-name"):
                self.method_callers.setdefault(g.nodes[e["to"]]["name"], set()).add(e["from"])
        # a caller can only reach a function of a crate it depends on (transitively)
        self.below = {}
        for nid, n in g.nodes.items():
            if n.get("level") == "crate":
                seen, stack = {nid}, [nid]
                while stack:
                    x = stack.pop()
                    for t in g.deps(x, {"depends"}):
                        if t not in seen:
                            seen.add(t)
                            stack.append(t)
                self.below[nid] = seen
        self.test_ids = [x for x in g.nodes if x.startswith("test:")]
        self.crate_dirs = sorted(((n["path"], nid) for nid, n in g.nodes.items()
                                  if n.get("level") == "crate" and n.get("path")), key=lambda x: -len(x[0]))

    def crate_of_path(self, path):
        for d, cid in self.crate_dirs:
            if path == d or path.startswith(d.rstrip("/") + "/"):
                return cid
        return None

    def reverse(self, seeds, kinds, level=None):
        seen = set(seeds)
        stack = list(seeds)
        while stack:
            x = stack.pop()
            for e in self.g.inc.get(x, []):
                if e["kind"] in kinds:
                    y = e["from"]
                    if y not in seen and (level is None or self.g.nodes.get(y, {}).get("level") == level):
                        seen.add(y)
                        stack.append(y)
        return seen

    def run(self, changes):
        """changes: {path: [line ranges] or None (whole file)}"""
        g = self.g
        fn_seeds, mod_seeds, crate_seeds = set(), set(), set()
        tests_changed = set()
        for path in changes:
            for tid in self.test_ids:
                tp = g.nodes[tid].get("path") or ""
                if tp and (path == tp or path.startswith(tp.rstrip("/") + "/")):
                    tests_changed.add(tid)
        approx = {}
        unknown = []
        for path, ranges in changes.items():
            if os.path.basename(path) == "BUILD.bazel":
                cid = self.crate_of_path(os.path.dirname(path) + "/x")
                if cid:
                    crate_seeds.add(cid)
                    approx[cid] = "build file changed"
                else:
                    unknown.append(path)
                continue
            mid = self.by_path.get(path)
            if mid is None:
                cid = self.crate_of_path(path)
                if cid and path.endswith(".rt") and "/src/" in path:
                    # a new or unparsed source file of a crate: its crate root changes with it
                    crate_seeds.add(cid)
                    approx[cid] = "file not in graph, inside the crate"
                else:
                    unknown.append(path)
                continue
            fns = self.fns_of.get(mid, [])
            src_text = None
            if ranges and fns:
                hit_any_outside = False
                for a, b in ranges:
                    inside = [f for f in fns if g.nodes[f]["line"] <= b and a <= g.nodes[f]["end_line"]]
                    fn_seeds.update(inside)
                    if not inside:
                        hit_any_outside = True
                if hit_any_outside:
                    mod_seeds.add(mid)
            else:
                mod_seeds.add(mid)
            try:
                src_text = read_text(os.path.join(REPO, path))
            except OSError:
                src_text = ""
            if "macro_rules!" in src_text:
                cid = g.nodes[mid].get("crate")
                if cid:
                    crate_seeds.add(cid)
                    approx[cid] = "defines macro_rules!"
        # crate seeds: their modules are module seeds; crates above them are rebuilt
        rebuild = self.reverse(crate_seeds | {g.nodes[m].get("crate") for m in mod_seeds | {g.nodes[f]["module"] for f in fn_seeds}
                                              if g.nodes[m].get("crate")}, CRATE_EDGES, "crate")
        for cid in crate_seeds:
            for m in self.modules_of_crate(cid):
                mod_seeds.add(m)
        # module closure
        mods = self.reverse(mod_seeds, MOD_EDGES, "module")
        fns = set()
        for m in mods:
            fns.update(self.fns_of.get(m, []))
        # function closure, with the name fallback
        fseeds = set(fn_seeds) | fns
        work = set(fseeds)
        frontier = list(fseeds)
        while frontier:
            new = set()
            for f in frontier:
                for e in g.inc.get(f, []):
                    if e["kind"] in FN_EDGES and e["from"] not in work:
                        new.add(e["from"])
                name = g.nodes[f].get("name")
                fc = g.nodes[f].get("crate")

                def reaches(c):
                    cc = g.nodes[c].get("crate")
                    return fc is None or cc is None or fc in self.below.get(cc, {cc})
                if name:
                    for c in self.unresolved_by_name.get(name, ()):  # calls the graph could not resolve
                        if c not in work and g.nodes[c].get("level") == "function" and reaches(c):
                            new.add(c)
                            approx.setdefault(c, "unresolved call of %s" % name)
                    if g.nodes[f].get("kind") == "method":
                        for c in self.method_callers.get(name, ()):
                            if c not in work and reaches(c):
                                new.add(c)
                                approx.setdefault(c, "calls a method named %s" % name)
            work |= new
            frontier = list(new)
        affected_fns = work
        affected_mods = mods | {g.nodes[f]["module"] for f in affected_fns}
        return {
            "seeds": {"functions": sorted(fn_seeds), "modules": sorted(mod_seeds), "crates": sorted(crate_seeds)},
            "functions": affected_fns, "modules": affected_mods, "crates": rebuild,
            "approximate": approx, "not_in_graph": unknown, "tests_changed": sorted(tests_changed),
        }

    def modules_of_crate(self, cid):
        out, stack = set(), [cid]
        while stack:
            x = stack.pop()
            for t in self.g.deps(x, {"contains"}):
                if self.g.nodes.get(t, {}).get("level") == "module" and t not in out:
                    out.add(t)
                    stack.append(t)
        return out

    def tests_for(self, res, limit=40):
        g = self.g
        targets = set(res["functions"]) | set(res["modules"]) | set(res["crates"])
        hits = {t: 1000 for t in res.get("tests_changed", [])}  # a changed test reruns itself
        for t in targets:
            for e in g.inc.get(t, []):
                if e["kind"] == "exercises":
                    hits[e["from"]] = hits.get(e["from"], 0) + 1
        # package tests of the packages that own an affected module
        for m in res["modules"]:
            for e in g.inc.get(m, []):
                if e["kind"] == "owns":
                    for e2 in g.inc.get(e["from"], []):
                        if e2["kind"] == "exercises":
                            hits[e2["from"]] = hits.get(e2["from"], 0) + 1
        out = []
        for t, c in sorted(hits.items(), key=lambda x: (-x[1], x[0]))[:limit]:
            n = g.nodes[t]
            out.append({"test": t, "kind": n.get("kind"), "hits": c, "command": n.get("command"),
                        "programs": n.get("smallest", [])[:5]})
        return out, len(hits)


def totals(g):
    t = {"function": 0, "module": 0, "crate": 0, "test": 0}
    for n in g.nodes.values():
        if n.get("level") in t:
            t[n["level"]] += 1
    return t


def changes_from_git(a, b, check_now):
    names = git("diff", "--name-only", a, *([b] if b else []))
    changes = {}
    for p in names.split():
        if not p.startswith("rattle/"):
            changes.setdefault("(outside rattle/) " + p, None)
            continue
        p = strip(p)
        if check_now and b and not same_as_now(b, p):
            changes[p] = None
        else:
            changes[p] = changed_lines(a, b, p)
    return changes


def summarize(name, g, imp, res, tests_n, files):
    t = totals(g)
    return {"change": name, "files": files,
            "functions": "%d / %d (%.1f%%)" % (len(res["functions"]), t["function"], 100.0 * len(res["functions"]) / max(1, t["function"])),
            "modules": "%d / %d (%.1f%%)" % (len(res["modules"]), t["module"], 100.0 * len(res["modules"]) / max(1, t["module"])),
            "crates_to_rebuild": "%d / %d (%.1f%%)" % (len(res["crates"]), t["crate"], 100.0 * len(res["crates"]) / max(1, t["crate"])),
            "tests": "%d / %d" % (tests_n, t["test"]),
            "approximate_additions": len(res["approximate"]), "not_in_graph": len(res["not_in_graph"])}


def cutoff_summary(g, task):
    """The rebuild set with early cutoff (regions.invalidated) for a task of regions.py."""
    idx = regions.load(g)
    inv = regions.invalidated(idx, task["claims"], task.get("texts"))
    kinds = {}
    for c in task["claims"]:
        kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
    cr = inv["crates"]
    return {"cutoff_regions": len(task["claims"]), "cutoff_kinds": " ".join("%s %d" % kv for kv in sorted(kinds.items())),
            "cutoff_rerun": len(cr), "cutoff_interface_changed": sum(v["interface_changed"] for v in cr.values()),
            "cutoff_object_may_change": sum(v["object_may_change"] for v in cr.values()),
            "cutoff_crates": {c: v for c, v in cr.items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--git")
    ap.add_argument("--commit")
    ap.add_argument("--worktree", action="store_true")
    ap.add_argument("--report", nargs="*")
    ap.add_argument("--graph", default=GRAPH)
    ap.add_argument("--json")
    ap.add_argument("--max-tests", type=int, default=40)
    ap.add_argument("--cutoff", action="store_true",
                    help="also the crates to rebuild with early cutoff at unchanged boundaries (regions.py)")
    args = ap.parse_args()
    g = Graph.load(args.graph)
    imp = Impact(g)
    if args.report is not None:
        rows = []
        commits = args.report or [c for c in git("log", "--format=%h", "main..HEAD").split()][:8]
        for c in commits:
            subj = git("log", "-1", "--format=%s", c).strip()
            ch = changes_from_git(c + "^", c, True)
            res = imp.run(ch)
            tests, tn = imp.tests_for(res, args.max_tests)
            rows.append(summarize("%s %s" % (c, subj[:60]), g, imp, res, tn, len(ch)))
            if args.cutoff:
                rows[-1].update(cutoff_summary(g, regions.task_from_commit(c)))
        ch = {strip(p): changed_lines("HEAD", None, strip(p)) if os.path.exists(os.path.join(TOP, p)) else None
              for p in [l[3:].split(" -> ")[-1] for l in git("status", "--short", "--untracked-files=all").split("\n")
                        if len(l) > 3 and l[3:].startswith("rattle/")]}
        res = imp.run(ch)
        tests, tn = imp.tests_for(res, args.max_tests)
        rows.append(summarize("work tree (uncommitted, wave 3 in progress)", g, imp, res, tn, len(ch)))
        if args.cutoff:
            rows[-1].update(cutoff_summary(g, regions.task_from_worktree()))
        for r in rows:
            print("%-72s files %3d | functions %-22s modules %-20s crates %-20s tests %s | approx +%d" % (
                r["change"][:72], r["files"], r["functions"], r["modules"], r["crates_to_rebuild"], r["tests"],
                r["approximate_additions"]))
            if args.cutoff:
                print("    cutoff: %d changed regions (%s); rebuild %d crates, %d with a changed interface, %d whose "
                      "object may change" % (r["cutoff_regions"], r["cutoff_kinds"], r["cutoff_rerun"],
                                             r["cutoff_interface_changed"], r["cutoff_object_may_change"]))
        if args.json:
            save_json(args.json, rows)
        return
    if args.git:
        a, b = args.git.split("..", 1)
        changes = changes_from_git(a, b or "HEAD", True)
    elif args.commit:
        changes = changes_from_git(args.commit + "^", args.commit, True)
    elif args.worktree:
        changes = {}
        for l in git("status", "--short", "--untracked-files=all").split("\n"):
            if len(l) > 3 and l[3:].startswith("rattle/"):
                p = strip(l[3:].split(" -> ")[-1])
                changes[p] = changed_lines("HEAD", None, p) if not l.startswith("??") else None
    else:
        changes = {strip(os.path.relpath(os.path.abspath(f), REPO) if os.path.exists(f) else f): None for f in args.files}
    res = imp.run(changes)
    tests, tn = imp.tests_for(res, args.max_tests)
    t = totals(g)
    if args.cutoff:
        if args.git:
            a, b = args.git.split("..", 1)
            b = b or "HEAD"
            task = regions.task_from_versions(args.git, {p: (regions.show(a, p), regions.show(b, p))
                                                         for p in regions.files_of_diff(a, b)})
        elif args.commit:
            task = regions.task_from_commit(args.commit)
        else:
            task = regions.task_from_worktree(paths=list(changes) if not args.worktree else None)
        cs = cutoff_summary(g, task)
        print("cutoff: %d changed regions (%s)" % (cs["cutoff_regions"], cs["cutoff_kinds"]))
        print("  rebuild %d of %d crates; interface changed in %d; object may change in %d" % (
            cs["cutoff_rerun"], t["crate"], cs["cutoff_interface_changed"], cs["cutoff_object_may_change"]))
        for c, v in cs["cutoff_crates"].items():
            print("  %-60s %s%s%s  %s" % (c.replace("crate:", ""), "I" if v["interface_changed"] else "-",
                                          "C" if v["codegen_interface_changed"] else "-", "O" if v["object_may_change"] else "-",
                                          "; ".join(v["why"][:2])[:120]))
    print("changed files: %d" % len(changes))
    print("seeds: %d functions, %d modules, %d crates" % tuple(len(res["seeds"][k]) for k in ("functions", "modules", "crates")))
    print("affected: %d of %d functions, %d of %d modules; rebuild %d of %d crates" % (
        len(res["functions"]), t["function"], len(res["modules"]), t["module"], len(res["crates"]), t["crate"]))
    print("approximate additions: %d; not in the graph: %s" % (len(res["approximate"]), res["not_in_graph"][:10]))
    print("tests to rerun (%d):" % tn)
    for x in tests[:args.max_tests]:
        print("  %-40s %-16s %s %s" % (x["test"], x["kind"], x["command"] or "", " ".join(x["programs"][:3])))
    if args.json:
        save_json(args.json, {"changes": {k: v for k, v in changes.items()}, "seeds": res["seeds"],
                              "functions": sorted(res["functions"]), "modules": sorted(res["modules"]),
                              "crates": sorted(res["crates"]), "approximate": res["approximate"],
                              "not_in_graph": res["not_in_graph"], "tests": tests})


if __name__ == "__main__":
    main()
