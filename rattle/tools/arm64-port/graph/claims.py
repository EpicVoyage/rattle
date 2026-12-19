#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""Claims for concurrent work: which edits can run in parallel, and what two agents must coordinate.

It is optimistic, like MVCC. A claim is a hint, at function level, not a lock on a crate. Rattle
type-checks everything, so a conflict that slips through is caught when the patches are merged and
built, and one side redoes its part. The aim is the least expected rework, not the least risk.

A claim is a region and a kind:
  region  fn:<path>::<Type>::<name>, <path>:<line> or <path>:<a>-<b>, a file path (mod:<path>), crate:<label>
  kind    body       only the inside of function bodies (and comments, private `use` lines)
          add        new functions or items, nothing existing changes. Public (the default) or --private:
                     no other claim depends on a new item, so neither conflicts, but an exported one
                     changes its crate's interface, so its dependents rebuild (regions.invalidated);
                     a private one (private, pub(crate), or an item of an inherent impl of a private
                     type) changes only its crate's object. derive marks each add with "public".
          contract   requires/ensures/decreases clauses, ghost lines, specs/*.antt
          signature  a function header (name, parameters, result, generics, attributes), a type,
                     a trait, a const or static, a `pub use`, a macro; also a removed function
          build      a BUILD.bazel file
          file       a whole file that is not Rattle source (scripts, C, AnTT backends, docs)

Two claims conflict for sure (hard, score 1) if:
  (a) they touch the same function, or the same stretch between two functions ("gap"), or one takes a
      whole file and the other a part of it, or their line ranges overlap;
  (b) one changes a boundary that the other's region depends on by an edge the graph is sure of: a
      caller by a MIR call (calls-exact) or a call resolved by scope or path, a function value, a type
      named in the other's text from a module that uses the type's module, a method of a changed type,
      an impl of a changed trait, two BUILD files of crates where one depends on the other.
They conflict perhaps (likely, a score below 1) for what the graph only guesses: a call matched by
method name, a call the resolver could not resolve but that has the same name, a name in the text
with no edge, a contract change under a caller's body edit, a macro in the same crate, an AnTT import.
Body-only claims on different functions never conflict, even in one file or crate.

Commands (every one reads graph.json and git read-only; only claim/release write claims.json):
  claims.py claim --agent A --task T --kind K REGION... [--items X,Y] [--with-callers] [--private] [--force]
  claims.py release --agent A [--task T]
  claims.py list
  claims.py callers REGION...                 what a signature change of these would have to edit
  claims.py check [TASKS.json] [--current]    conflicts of a set of tasks, and parallel lanes
  claims.py derive (--commit C | --git A..B | --worktree | --patch FILE) [--json OUT]
  claims.py verify --agent A [--worktree | --patch FILE] [PATH...]   did the edit stay in its claims
  claims.py merge PATCH... [--base REV] [--typecheck CMD]            apply in order, check, name the redo
  claims.py history [--json OUT]              the measurement on the past waves (README.md)
  claims.py selftest                          the negative controls
  claims.py frontier-gain [--max-milestone M] units ready under frontier.py's rule and under boundaries
"""

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # keep the folder clean
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from graphlib import GRAPH, REPO, git, load_json, read_text, save_json  # noqa: E402
import regions  # noqa: E402
from regions import (ALIAS, KINDS, RANK, WORD, Parsed, analyse, apply_in, boundary_breaks, call_arities,  # noqa: E402
                     clean_rt, conflicts, describe, extract, files_of_diff, key_path, lay_out, merge_tasks, now,
                     overlap, resolve_region, show, task_from_commit, task_from_patch, task_from_versions,
                     task_from_worktree)

_claims_file = [os.environ.get("CLAIMS_FILE") or os.path.join(HERE, "claims.json")]


def CLAIMS():
    """claims.json beside status.json, or --claims FILE / $CLAIMS_FILE (for tests)."""
    return _claims_file[0]

# ---------------------------------------------------------------------------------------------
# Live claims: claims.json


def load_claims():
    return load_json(CLAIMS(), {"about": "claims of agents working at once; see README.md (claims.py)", "claims": []})


class Lock:
    def __init__(self, path=None, stale=60):
        self.path, self.stale = path or CLAIMS() + ".lock", stale

    def __enter__(self):
        t0 = time.time()
        while True:
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > self.stale:
                        os.rmdir(self.path)
                        continue
                except OSError:
                    pass
                if time.time() - t0 > 30:
                    raise SystemExit("error: %s is held; remove it if no claims.py runs" % self.path)
                time.sleep(0.2)

    def __exit__(self, *a):
        try:
            os.rmdir(self.path)
        except OSError:
            pass


def cmd_claim(w, args):
    kind = ALIAS.get(args.kind, args.kind)
    if kind not in KINDS:
        raise SystemExit("error: kind is one of %s" % ", ".join(KINDS))
    new = []
    for region in args.regions:
        keys, items, path = resolve_region(w, region, kind, args.items.split(",") if args.items else None)
        macro = any("macro_rules!" in w.text_of(None, k) for k in keys if k.startswith("gap:"))
        new.append({"region": region, "kind": kind, "keys": keys, "items": items, "path": path, "macro": macro})
        if kind == "add" and args.private:
            new[-1]["public"] = False  # else unmarked: counts as exported
        if args.with_callers and kind == "signature":
            for k in keys:
                if k.startswith("fn:"):
                    for c, s, why in w.callers("fn:" + k[3:]):
                        if s >= 1:
                            ck = "fn:" + c[3:]
                            new.append({"region": c, "kind": "body", "keys": [ck], "items": [],
                                        "path": key_path(ck), "why": "caller of %s" % region})
    me = {"task": args.task or args.agent, "claims": new}
    with Lock():
        data = load_claims()
        others = {}
        for c in data["claims"]:
            if c["agent"] != args.agent:
                others.setdefault((c["agent"], c.get("task")), []).append(c)
        hard, likely = [], []
        for (agent, task), cs in others.items():
            s, rs = conflicts(w, me, {"task": "%s/%s" % (agent, task), "claims": cs})
            for r in rs:
                (hard if r["score"] >= 1 else likely).append(dict(r, with_agent=agent))
        for r in hard + likely:
            print("%s %-6.2f %s" % ("CONFLICT" if r["score"] >= 1 else "likely  ", r["score"], describe(r)))
        if hard and not args.force:
            print("not claimed: coordinate first (or --force to record it anyway)")
            sys.exit(3)
        head = git("rev-parse", "--short", "HEAD").strip()
        for c in new:
            c.update(agent=args.agent, task=args.task, since=now(), head=head,
                     id="%s:%d" % (args.agent, len(data["claims"]) + 1))
            data["claims"].append(c)
        save_json(CLAIMS(), data)
    print("claimed %d region(s) for %s%s" % (len(new), args.agent, "" if not likely else
                                             "; %d likely conflict(s), see above" % len(likely)))


def cmd_release(w, args):
    with Lock():
        data = load_claims()
        keep = [c for c in data["claims"] if not (c["agent"] == args.agent and (args.task is None or c.get("task") == args.task))]
        n = len(data["claims"]) - len(keep)
        data["claims"] = keep
        save_json(CLAIMS(), data)
    print("released %d claim(s) of %s" % (n, args.agent))


def cmd_list(w, args):
    for c in load_claims()["claims"]:
        print("%-12s %-10s %-9s %s %s" % (c["agent"], c.get("task") or "", c["kind"], c["region"],
                                          ("items " + ",".join(c.get("items", []))) if c.get("items") else ""))


def cmd_callers(w, args):
    for region in args.regions:
        keys, items, path = resolve_region(w, region, "signature")
        for k in keys:
            if k.startswith("fn:"):
                cs = w.callers("fn:" + k[3:])
                print("%s: %d caller(s), %d sure" % (k, len(cs), sum(1 for c in cs if c[1] >= 1)))
                for c, s, why in sorted(cs, key=lambda x: -x[1])[:args.max]:
                    print("  %.2f %s  (%s)" % (s, c, why))


def tasks_from_claims(data):
    by = {}
    for c in data["claims"]:
        by.setdefault((c["agent"], c.get("task")), []).append(c)
    return [{"task": "%s/%s" % (a, t), "claims": cs} for (a, t), cs in sorted(by.items(), key=lambda x: str(x[0]))]


def print_analysis(res, tasks):
    for name in ("optimistic (hard only)", "conservative (hard and likely)", "file level (shared file)",
                 "frontier.py (shared file or crate)"):
        r = res[name]
        print("%-36s lanes %2d  rounds %2d  longest lane %d" % (name, r["lanes"], r["rounds"], r["longest_lane"]))
    print("expected rework if the likely pairs run at once: %.1f lines" % res["expected_rework_lines_optimistic"])
    for p in res["pairs"]:
        print("%s %.2f  %s  <->  %s" % ("CONFLICT" if p["score"] >= 1 else "likely  ", p["score"], p["a"], p["b"]))
        for r in p["reasons"][:4]:
            print("      %.2f %s" % (r["score"], describe(r)))


def cmd_check(w, args):
    if args.tasks:
        spec = load_json(args.tasks)
        tasks = []
        for t in spec:
            cs = []
            for c in t["claims"]:
                kind = ALIAS.get(c["kind"], c["kind"])
                keys, items, path = resolve_region(w, c["region"], kind, c.get("items"))
                cs.append({"region": c["region"], "kind": kind, "keys": keys, "items": items, "path": path})
            tasks.append({"task": t["task"], "claims": cs})
    else:
        tasks = tasks_from_claims(load_claims())
    res = analyse(w, tasks)
    print_analysis(res, tasks)
    if args.json:
        save_json(args.json, res)


def cmd_derive(w, args):
    t = pick_change(args)
    for c in t["claims"]:
        print("%-9s %s %s" % (c["kind"], c["region"], ",".join(c.get("items", []))))
    print("%d claim(s), %d changed lines" % (len(t["claims"]), t["changed_lines"]))
    if args.json:
        save_json(args.json, [{k: v for k, v in c.items() if k not in ("old", "new")} for c in t["claims"]])


def pick_change(args):
    if getattr(args, "commit", None):
        return task_from_commit(args.commit)
    if getattr(args, "git", None):
        a, b = args.git.split("..", 1)
        b = b or "HEAD"
        return task_from_versions(args.git, {p: (show(a, p), show(b, p)) for p in files_of_diff(a, b)})
    if getattr(args, "patch", None):
        return task_from_patch(os.path.basename(args.patch), args.patch)
    return task_from_worktree(paths=getattr(args, "paths", None))


def cmd_verify(w, args):
    """Every key the change touched must be inside a claim of the agent of at least its kind."""
    t = pick_change(args)
    mine = [c for c in load_claims()["claims"] if c["agent"] == args.agent]
    bad = []
    for c in t["claims"]:
        for k in c["keys"]:
            cover = [m for m in mine if overlap([k], m["keys"])]
            if not cover:
                bad.append((k, c["kind"], "not claimed"))
            elif max(RANK[m["kind"]] for m in cover) < RANK[c["kind"]]:
                bad.append((k, c["kind"], "claimed only as %s" % "/".join(sorted({m["kind"] for m in cover}))))
            elif c["kind"] == "add" and all(m["kind"] == "add" and m.get("public") is False for m in cover):
                hit, why = regions.add_exposed(w, w.crate_of_path(c["path"]), c, t)
                if hit:
                    bad.append((k, "add", "claimed as a private add, but it adds an exported item (%s): its "
                                          "crate's interface changes" % why))
    for k, kind, why in bad:
        print("outside the claims: %s (%s): %s" % (k, kind, why))
    print("%d change(s), %d outside the claims of %s" % (sum(len(c["keys"]) for c in t["claims"]), len(bad), args.agent))
    sys.exit(1 if bad else 0)


def cmd_merge(w, args):
    tasks, patches = [], []
    for p in args.patches:
        t = task_from_patch(os.path.basename(os.path.dirname(os.path.abspath(p))) + "/" + os.path.basename(p), p, args.base)
        tasks.append(t)
        patches.append(t["patch"])
    failures, breaks, merged = merge_tasks(w, tasks, args.base, patches)
    for t, err in failures:
        print("REDO %s: its patch does not apply after the ones before it: %s" % (t, err))
    for t, k, why in breaks:
        print("REDO %s: %s %s" % (t, k, why))
    crates = sorted({w.crate_of_path(p) for p in merged if p.endswith(".rt") and w.crate_of_path(p)})
    print("textual: %d failed; boundary check: %d break(s); crates to type-check: %s" % (
        len(failures), len(breaks), " ".join(c.replace("crate:", "") for c in crates)))
    if args.typecheck:
        # the caller's command, once per crate, in the merged tree: {crate} {root} {dir}
        tmp = tempfile.mkdtemp(prefix="claims-check-")
        try:
            for p, src in merged.items():
                if src is not None:
                    d = os.path.join(tmp, "rattle", p)
                    os.makedirs(os.path.dirname(d), exist_ok=True)
                    with open(d, "w", encoding="utf-8", errors="surrogateescape") as f:
                        f.write(src)
            for c in crates:
                n = w.g.nodes[c]
                cmd = args.typecheck.format(crate=n.get("name"), root=n.get("root"), dir=tmp)
                r = subprocess.run(["nice", "-n", "10", "bash", "-c", cmd])
                print("%s: %s" % (c, "ok" if r.returncode == 0 else "FAILED (exit %d)" % r.returncode))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if failures or breaks else 0)


# ---------------------------------------------------------------------------------------------
# History: the past waves, as if their packages had run at once


WAVES = [
    ("wave 4 and 4b (W4.1-2, 4B.1-4, P3.6, P2.3, P2.4)",
     ["85c5d621a", "6527661a3", "386b5cd36", "0c089e0c3", "7e6a64406", "45fa2b266", "088cba710"]),
    ("the last 15 commits", None),
]


def diff_of(a, b, files=None):
    return git("diff", "--no-color", "--no-ext-diff", a, b, "--", *(["rattle/" + f for f in files] if files else ["rattle/"]))


def pair_redo(w, A, B):
    """Would A and B, written at once, need a redo? A is the earlier commit. B's patch is applied to its
    parent with A taken out; a failure there is a textual conflict. Then the cheap boundary check."""
    ca, cb = A["commit"], B["commit"]
    files = sorted(set(B["files"]))
    shared = sorted(set(A["files"]) & set(files))
    tmp = tempfile.mkdtemp(prefix="claims-pair-")
    try:
        lay_out(tmp, files, cb + "^")
        if shared:
            ok, err = apply_in(tmp, diff_of(ca + "^", ca, shared), reverse=True)
            if not ok:
                return "textual", "A's change was edited again before B (no clean revert)"
        ok, err = apply_in(tmp, diff_of(cb + "^", cb, files))
        if not ok:
            return "textual", err.strip().split("\n")[0][:160]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # semantic: B's changed code names what A changed. Had B been written at once, against A's parent,
    # it would have used the old signature (a redo), or lacked A's new item (an order the plan gives).
    merged = {p: B["texts"].get(p) for p in B["files"]}
    br = [x for x in boundary_breaks(w, [A, B], {p: s for p, s in merged.items() if s is not None}) if x[0] == B["task"]]
    if br:
        return "boundary", "%s %s" % (br[0][1], br[0][2])
    changed, added = {}, {}
    for c in A["claims"]:
        for it in c.get("items", []):
            if not it or len(it) < 3:
                continue
            if c["kind"] == "signature":
                changed[it] = c["region"]
            elif c["kind"] == "add":
                added[it] = c["region"]
    added = {it: r for it, r in added.items() if it not in changed and not existed_before(it, ca + "^")}
    for d in B["claims"]:
        for kb in d["keys"]:
            if not kb.startswith(("fn:", "gap:")) or not key_path(kb).endswith(".rt"):
                continue
            txt = w.text_of(B, kb)
            for it, region in sorted(changed.items()):
                if re.search(WORD.format(re.escape(it)), txt) and not overlap([region], [kb]):
                    return "uses-changed", "%s names %s, whose signature A changed" % (kb, it)
            for it, region in sorted(added.items()):
                if re.search(WORD.format(re.escape(it)), txt) and not overlap([region], [kb]):
                    return "needs-new", "%s names %s, which A added" % (kb, it)
    return None, ""


_existed = {}


def existed_before(name, rev):
    """Whether the word appears in the compiler or library sources at rev (git grep, read-only)."""
    k = (name, rev)
    if k not in _existed:
        p = subprocess.run(["git", "-C", os.path.dirname(REPO), "grep", "-q", "-w", "-F", name, rev, "--",
                            "rattle/compiler", "rattle/library", "rattle/third_party/compiler-builtins"], capture_output=True)
        _existed[k] = p.returncode == 0
    return _existed[k]


def cmd_history(w, args):
    log = git("log", "--format=%h", "-15").split()
    out = {"generated": now(), "waves": []}
    for title, commits in WAVES:
        commits = commits or [c for c in reversed(log)]
        commits = [c for c in commits if files_of_diff(c + "^", c)]
        tasks = [task_from_commit(c) for c in commits]
        order = {c: i for i, c in enumerate(reversed(git("log", "--format=%h", "-60").split()))}
        tasks.sort(key=lambda t: order.get(t["commit"][:9], 0))
        res = analyse(w, tasks)
        by_name = {t["task"]: t for t in tasks}
        truth = []
        for i in range(len(tasks)):
            for j in range(i + 1, len(tasks)):
                kind, why = pair_redo(w, tasks[i], tasks[j])
                pred = next((p["score"] for p in res["pairs"] if {p["a"], p["b"]} == {tasks[i]["task"], tasks[j]["task"]}), 0)
                if kind or pred:
                    truth.append({"a": tasks[i]["task"], "b": tasks[j]["task"], "redo": kind, "why": why, "predicted": pred})
        stats = {"tasks": len(tasks), "pairs": len(tasks) * (len(tasks) - 1) // 2,
                 "redo_textual": sum(1 for t in truth if t["redo"] == "textual"),
                 "redo_boundary": sum(1 for t in truth if t["redo"] == "boundary"),
                 "uses_a_changed_signature": sum(1 for t in truth if t["redo"] == "uses-changed"),
                 "needs_a_new_item": sum(1 for t in truth if t["redo"] == "needs-new"),
                 "predicted_hard": sum(1 for p in res["pairs"] if p["score"] >= 1),
                 "predicted_likely": sum(1 for p in res["pairs"] if p["score"] < 1)}
        # redos the optimistic plan would have met: pairs it lets run at once (not hard) that collide
        # (B naming a signature that A changed counts: written at once, B would have used the old one)
        # a redo: a textual conflict, a break, or B using a signature A changed. A new item that B needs
        # is an order (a plan dependency), which a planner gives before any claim is made
        redo = [t for t in truth if t["redo"] in ("textual", "boundary", "uses-changed")]
        stats["optimistic_redos"] = sum(1 for t in redo if t["predicted"] < 1)
        stats["conservative_redos"] = sum(1 for t in redo if t["predicted"] == 0)
        stats["file_level_redos"] = sum(1 for t in redo if not (set(by_name[t["a"]]["files"]) & set(by_name[t["b"]]["files"])))
        stats["frontier_level_redos"] = sum(1 for t in redo if not (
            set(by_name[t["a"]]["files"]) & set(by_name[t["b"]]["files"]) or
            {w.crate_of_path(f) for f in by_name[t["a"]]["files"]} - {None} & {w.crate_of_path(f) for f in by_name[t["b"]]["files"]}))
        stats["ordered_by_new_items"] = sum(1 for t in truth if t["redo"] == "needs-new")
        print("\n== %s" % title)
        print("%-46s %5s %6s %5s  %s" % ("task", "lines", "claims", "files", "kinds"))
        for t in tasks:
            kinds = {}
            for c in t["claims"]:
                kinds[c["kind"]] = kinds.get(c["kind"], 0) + 1
            print("%-46s %5d %6d %5d  %s" % (t["task"][:46], t["changed_lines"], len(t["claims"]), len(t["files"]),
                                             " ".join("%s %d" % kv for kv in sorted(kinds.items()))))
        print_analysis(res, tasks)
        print("measured on the real patches:", json.dumps(stats))
        for t in truth:
            if t["redo"]:
                print("  %-14s predicted %.2f  %s <-> %s: %s" % (t["redo"], t["predicted"], t["a"][:30], t["b"][:30], t["why"][:110]))
        out["waves"].append({"title": title, "tasks": [{k: v for k, v in t.items() if k in ("task", "changed_lines", "files")}
                                                      for t in tasks], "analysis": res, "measured": stats, "pairs": truth})
    w5 = w5_tasks(w)
    if w5:
        res = analyse(w, w5)
        print("\n== wave 5 in progress (W5.C and W5.D patches, the rest of the work tree)")
        for t in w5:
            print("%-46s %5d lines %4d claims %3d files" % (t["task"], t["changed_lines"], len(t["claims"]), len(t["files"])))
        print_analysis(res, w5)
        failures, breaks, merged = merge_tasks(w, [t for t in w5 if t.get("patch")], "HEAD", [t["patch"] for t in w5 if t.get("patch")])
        print("merging the W5 patches in order on HEAD: %d textual failure(s), %d boundary break(s)" % (len(failures), len(breaks)))
        for x in failures + breaks:
            print("  REDO", x)
        out["waves"].append({"title": "wave 5 in progress", "tasks": [{k: v for k, v in t.items() if k in ("task", "changed_lines", "files")} for t in w5],
                             "analysis": res, "merge": {"textual": failures, "breaks": breaks}})
    if args.json:
        save_json(args.json, out)


def w5_tasks(w):
    tasks = []
    patched = {}
    for name in ("W5.C", "W5.D"):
        p = os.path.join(REPO, "tools/arm64-port", name, "patch.diff")
        if os.path.exists(p):
            try:
                t = task_from_patch(name, p)
            except SystemExit as e:
                print("note: %s" % e)
                continue
            tasks.append(t)
            for path in t["files"]:
                patched[path] = name
    # the rest of the work tree: what is changed beyond the patches (applied on HEAD where they apply)
    pairs = {}
    for p in files_of_diff("HEAD"):
        if p.startswith("tools/arm64-port/graph/"):
            continue
        full = os.path.join(REPO, p)
        new = read_text(full) if os.path.exists(full) else None
        old = show("HEAD", p)
        if p in patched:
            t = next(x for x in tasks if x["task"] == patched[p])
            with_patch = t["texts"].get(p)
            if with_patch == new:
                continue
            if with_patch is not None and new is not None:
                old = with_patch
        pairs[p] = (old, new)
    if pairs:
        tasks.append(task_from_versions("W5 rest (work tree)", pairs))
    return tasks


# ---------------------------------------------------------------------------------------------
# Negative controls


def unified(path, old, new):
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                        "a/rattle/" + path, "b/rattle/" + path))


def with_extra_parameter(src, fn):
    """src with `extra: u8` added to the parameters of the parsed function fn."""
    start = src.index(fn["text"])
    po = src.index("(", start + fn["text"].index("fn "))
    pc = extract.balanced_rt(clean_rt(src)[1], po, "(", ")") - 1
    inner = src[po + 1:pc]
    add = "extra: u8" if not inner.strip() else (", extra: u8" if not inner.rstrip().endswith(",") else " extra: u8")
    return src[:pc] + add + src[pc:]


def with_body_line(src, fn):
    start = src.index(fn["text"])
    bo = src.index("{", start + fn["text"].index(")"))
    nl = src.index("\n", bo)
    return src[:nl + 1] + "        // edited by B\n" + src[nl + 1:]


def merge_control(w, f, c, name, other):
    """1 if the merge check fails its control, else 0."""
    failed = 0
    path_f = f[3:].split("::", 1)[0]
    # a caller that calls f by name, with the arguments in the text
    path_c = c[3:].split("::", 1)[0]
    if path_c == path_f or not call_arities(w.text_of(None, "fn:" + c[3:]), name):
        cands = [x for x, s, why in w.callers(f) if s >= 1 and x[3:].split("::", 1)[0] != path_f
                 and x in w.parsed_now(x[3:].split("::", 1)[0]).by_fid
                 and call_arities(w.text_of(None, "fn:" + x[3:]), name)]
        if not cands:
            print("skip the merge control: no caller in another file names %s with arguments" % name)
            return 0
        c = cands[0]
        path_c = c[3:].split("::", 1)[0]
    sf, sc = read_text(os.path.join(REPO, path_f)), read_text(os.path.join(REPO, path_c))
    fa = Parsed(path_f, sf).by_fid[f]
    pa = unified(path_f, sf, with_extra_parameter(sf, fa))
    pb = unified(path_c, sc, with_body_line(sc, Parsed(path_c, sc).by_fid[c]))
    A = task_from_versions("A", {path_f: (sf, with_extra_parameter(sf, fa))})
    B = task_from_versions("B", {path_c: (sc, with_body_line(sc, Parsed(path_c, sc).by_fid[c]))})
    s, rs = conflicts(w, A, B)
    failures, breaks, merged = merge_tasks(w, [A, B], None, [pa, pb])
    ok = s >= 1 and not failures and any(t == "B" and k == "fn:" + c[3:] for t, k, why in breaks)
    failed += not ok
    print("%-4s %-52s claims %.2f; merge: %s" % ("ok" if ok else "FAIL", "A adds a parameter, B edits a caller",
                                                s, breaks[0] if breaks else failures or "no break found"))
    # control: B edits an unrelated function in another file
    po = other[3:].split("::", 1)[0]
    so = read_text(os.path.join(REPO, po))
    fo = Parsed(po, so).by_fid.get(other)
    if fo and po != path_f:
        B2 = task_from_versions("B2", {po: (so, with_body_line(so, fo))})
        s2, _ = conflicts(w, A, B2)
        f2, b2, _ = merge_tasks(w, [A, B2], None, [pa, unified(po, so, with_body_line(so, fo))])
        ok = s2 < 1 and not f2 and not b2
        failed += not ok
        print("%-4s %-52s claims %.2f; merge: %d failure(s), %d break(s)" % (
            "ok" if ok else "FAIL", "A adds a parameter, B2 edits elsewhere (control)", s2, len(f2), len(b2)))
    return failed


def invalidated_control(w):
    """regions.invalidated on additions to the library crates, against what the native stage 1's
    interface bytes showed (W6.3's predict-test and probes): 1 per wrong verdict."""
    def run(path, edit):
        old = read_text(os.path.join(REPO, path))
        new = edit(old)
        claims = regions.derive_file(path, old, new)
        return claims, regions.invalidated(w, claims, {path: new})["crates"]

    def crate(inv, name):
        return next((e for c, e in inv.items() if c.rsplit(":", 1)[-1] == name), None)

    def insert_after(anchor, text):
        def f(src):
            assert src.count(anchor) == 1, anchor
            return src.replace(anchor, anchor + text)
        return f
    pub_const = lambda src: src + "\n/// Added by touch-test.sh, to change the interface.\npub const SELFBUILD_PROBE: u32 = 1;\n"
    cases = [
        # (title, file, edit, crate, interface changes?, crates that must rerun, a claim kind expected)
        ("a pub const added to global (W6.3's miss: alloc, std rebuilt)", "library/global/src/lib.rt", pub_const,
         "global", True, {"global", "alloc", "std"}, "add"),
        ("a private const added to global (control)", "library/global/src/lib.rt",
         lambda src: src + "\nconst SELFBUILD_PROBE: u32 = 1;\n", "global", False, {"global"}, "add"),
        ("a pub(crate) fn added to heap (control)", "library/heap/src/hints.rt",
         lambda src: src + "\npub(crate) fn selfbuild_probe() -> u32 {\n    1\n}\n", "heap", False, {"heap"}, "add"),
        ("a private method added to pub type Heap", "library/heap/src/alloc.rt",
         lambda src: src + "\nimpl Heap {\n    fn selfbuild_probe(&self) -> u32 {\n        1\n    }\n}\n",
         "heap", True, {"heap", "std"}, "add"),
        ("a private method added to private type Heaps (control)", "library/heap/src/alloc.rt",
         insert_after("impl Heaps {\n", "    fn selfbuild_probe(&self) -> u32 {\n        1\n    }\n\n"),
         "heap", False, {"heap"}, "add"),
        ("a field inserted into an existing struct is no add", "library/heap/src/alloc.rt",
         insert_after("struct Heaps {\n", "    selfbuild_probe: u32,\n"), "heap", True, {"heap", "std"}, "signature"),
    ]
    failed = 0
    for title, path, edit, name, want_iface, want_rerun, want_kind in cases:
        try:
            claims, inv = run(path, edit)
        except (OSError, AssertionError) as e:
            print("skip %s: %s" % (title, e))
            continue
        e = crate(inv, name) or {}
        iface = bool(e.get("interface_changed") or e.get("codegen_interface_changed"))
        rerun = {c.rsplit(":", 1)[-1] for c, x in inv.items() if x["rerun"]}
        kinds = {c["kind"] for c in claims}
        ok = iface == want_iface and want_rerun <= rerun and (want_iface or rerun == {name}) and want_kind in kinds
        failed += not ok
        print("%-4s %-60s interface changed=%s, rerun %d crates (%s), claims %s" % (
            "ok" if ok else "FAIL", title, iface, len(rerun), " ".join(sorted(rerun & (want_rerun | {name}))),
            ",".join(sorted(kinds))))
    return failed


def cmd_selftest(w, args):
    """Builds tasks from real graph nodes and checks the three rules, each with its negative control."""
    g = w.g
    # a function with a sure caller in another function, both in the work tree's text
    pick = None
    for e in g.edges:
        if e["kind"] == "calls-exact" or (e["kind"] == "calls" and e.get("how") == "path"):
            f, c = e["to"], e["from"]
            pf, pc = f[3:].split("::", 1)[0], c[3:].split("::", 1)[0]
            if pf != pc and f in w.parsed_now(pf).by_fid and c in w.parsed_now(pc).by_fid and \
                    call_arities(w.parsed_now(pc).by_fid[c]["text"], g.nodes[f]["name"]):
                pick = (f, c)
                break
    if not pick:
        raise SystemExit("error: no function with a sure caller in the graph")
    f, c = pick
    name = g.nodes[f]["name"]

    def task(name_, kind, fid, items=None):
        return {"task": name_, "claims": [{"region": fid, "kind": kind, "keys": ["fn:" + fid[3:]],
                                           "path": fid[3:].split("::", 1)[0], "items": items or [g.nodes[fid]["name"]]}]}
    # an unrelated function with no edge either way and another name
    other = None
    for nid, n in g.nodes.items():
        if n.get("level") == "function" and nid not in (f, c) and n["name"] != name and \
                not any(x[0] == nid for x in w.callers(f)) and nid in w.parsed_now(n["path"]).by_fid:
            other = nid
            break
    cases = [
        ("two agents change the same signature", task("A", "signature", f), task("B", "signature", f), True),
        ("a signature change and a caller's body edit", task("A", "signature", f), task("B", "body", c), True),
        ("a body edit and a caller's body edit (control)", task("A", "body", f), task("B", "body", c), False),
        ("a contract change and a caller's contract edit", task("A", "contract", f), task("B", "contract", c), True),
        ("a body edit and the same function's body edit", task("A", "body", f), task("B", "body", f), True),
        ("a signature change and an unrelated body (control)", task("A", "signature", f), task("B", "body", other), False),
    ]
    # two body edits of different functions in one file
    pfile = w.parsed_now(f[3:].split("::", 1)[0])
    sib = next((x["fid"] for x in pfile.fns if x["fid"] != f), None)
    if sib:
        cases.append(("two body edits in one file (control)", task("A", "body", f), task("B", "body", sib), False))
    failed = 0
    print("function %s, caller %s" % (f, c))
    for title, a, b, want in cases:
        s, rs = conflicts(w, a, b)
        got = s >= 1
        ok = got == want
        failed += not ok
        print("%-4s %-52s conflict=%s (score %.2f) %s" % ("ok" if ok else "FAIL", title, got, s,
                                                           describe(rs[0]) if rs else ""))
    # the merge check: A adds a parameter to f, B edits the caller's body; both patches apply, and the
    # check must name B to redo. Control: B's edit of an unrelated function must not be named.
    failed += merge_control(w, f, c, name, other)
    failed += invalidated_control(w)
    print("%d failed" % failed)
    sys.exit(1 if failed else 0)


def cmd_frontier_gain(w, args):
    """How many more units could start now if a code dependency on a module blocked only when that
    module's boundary changes, not when it has any work left (frontier.py's rule)."""
    import frontier
    from graphlib import STATUS, tarjan
    g = w.g
    status = load_json(STATUS, {"nodes": {}})
    S = frontier.State(g, status, args.max_milestone, True, set())
    units = frontier.build_units(g, S)
    deps = frontier.effective_deps(g, S, units)
    succ = {u: sorted(t for t in (deps[u][0] | deps[u][1]) if t in units) for u in units}
    comps = tarjan(sorted(units), lambda u: succ[u])
    comp_of = {u: i for i, c in enumerate(comps) for u in c}
    # boundaries changing now: modules with an in-flight signature change (the work tree's diff)
    wt = task_from_worktree()
    sig_paths = {c["path"] for c in wt["claims"] if c["kind"] in ("signature", "build")}
    in_flight = {c["path"] for c in wt["claims"]}
    in_flight_keys = [k for c in wt["claims"] for k in c["keys"]]
    rows = {"strict": [], "boundary": [], "blocked_by_plan": 0, "blocked_by_code_only": 0, "blocked_by_changing_boundary": 0}
    for i, c in enumerate(comps):
        st = {units[u] for u in c}
        if not st <= {"todo", "failed"}:
            continue
        plan_bad, code_bad, sig_bad = set(), set(), set()
        for u in c:
            d, through = deps[u]
            for t in d | through:
                if comp_of.get(t) == i or frontier.satisfied(S, t):
                    continue
                n = g.nodes.get(t, {})
                if n.get("level") == "package":
                    plan_bad.add(t)
                elif n.get("path") in sig_paths:
                    sig_bad.add(t)
                else:
                    code_bad.add(t)
        locked = any(g.nodes[u].get("path") in in_flight for u in c)
        if not (plan_bad or code_bad or sig_bad):
            rows["strict"].append(i)
        if plan_bad:
            rows["blocked_by_plan"] += 1
        elif sig_bad:
            rows["blocked_by_changing_boundary"] += 1
        elif code_bad:
            rows["blocked_by_code_only"] += 1
        if not plan_bad and not sig_bad:
            # in a file that is changing now: free only if its functions are not the ones being edited
            if locked:
                fs = [k for u in c for k in ("file:" + g.nodes[u].get("path", ""),)]
                if overlap(fs, in_flight_keys):
                    continue
            rows["boundary"].append(i)
    # lanes: frontier merges ready units that share a file, an owner or a crate; claims only on overlap
    def crate_key(i):
        u = comps[i][0]
        return S.responsible(u) or g.nodes[u].get("crate") or u
    strict_lanes = len({crate_key(i) for i in rows["strict"]})
    boundary_lanes = len(rows["boundary"])
    by_ms = {}
    for i in rows["boundary"]:
        ms = min((g.nodes[u].get("milestone", "other") for u in comps[i]), key=frontier.ms_index)
        by_ms[ms] = by_ms.get(ms, 0) + 1
    out = {"max_milestone": args.max_milestone, "remaining_units": len(units), "components": len(comps),
           "ready_strict": len(rows["strict"]), "lanes_strict": strict_lanes,
           "ready_boundary": len(rows["boundary"]), "lanes_boundary": boundary_lanes,
           "blocked_by_plan_dependency": rows["blocked_by_plan"],
           "blocked_by_a_changing_boundary": rows["blocked_by_changing_boundary"],
           "blocked_only_by_code_with_work_left": rows["blocked_by_code_only"],
           "ready_boundary_by_milestone": by_ms,
           "in_flight_signature_files": sorted(sig_paths)}
    print(json.dumps(out, indent=1))
    if args.json:
        save_json(args.json, out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--graph", default=GRAPH)
    ap.add_argument("--claims", help="the claims file (default claims.json here, or $CLAIMS_FILE)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("claim")
    p.add_argument("--agent", required=True)
    p.add_argument("--task")
    p.add_argument("--kind", required=True)
    p.add_argument("--items")
    p.add_argument("--with-callers", action="store_true", help="also claim the bodies of the sure callers")
    p.add_argument("--private", action="store_true", help="an add of private items only (its crate's interface stays)")
    p.add_argument("--force", action="store_true")
    p.add_argument("regions", nargs="+")
    p = sub.add_parser("release")
    p.add_argument("--agent", required=True)
    p.add_argument("--task")
    sub.add_parser("list")
    p = sub.add_parser("callers")
    p.add_argument("regions", nargs="+")
    p.add_argument("--max", type=int, default=40)
    p = sub.add_parser("check")
    p.add_argument("tasks", nargs="?")
    p.add_argument("--json")
    for name in ("derive", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--commit")
        p.add_argument("--git")
        p.add_argument("--worktree", action="store_true")
        p.add_argument("--patch")
        p.add_argument("--json")
        p.add_argument("paths", nargs="*")
        if name == "verify":
            p.add_argument("--agent", required=True)
    p = sub.add_parser("merge")
    p.add_argument("patches", nargs="+")
    p.add_argument("--base", default="HEAD")
    p.add_argument("--typecheck", help="a command per crate, with {crate} {root} {dir} (the merged tree)")
    p = sub.add_parser("history")
    p.add_argument("--json")
    sub.add_parser("selftest")
    p = sub.add_parser("frontier-gain")
    p.add_argument("--max-milestone", default="M4")
    p.add_argument("--json")
    args = ap.parse_args()
    if args.claims:
        _claims_file[0] = os.path.abspath(args.claims)
    w = regions.load(args.graph)
    {"claim": cmd_claim, "release": cmd_release, "list": cmd_list, "callers": cmd_callers, "check": cmd_check,
     "derive": cmd_derive, "verify": cmd_verify, "merge": cmd_merge, "history": cmd_history,
     "selftest": cmd_selftest, "frontier-gain": cmd_frontier_gain}[args.cmd](w, args)


if __name__ == "__main__":
    main()
