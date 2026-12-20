#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""summarize.py WORK [WORK2]: the std matrix of a matrix.sh run, per module: programs, PASS, FAIL (with the
failing ids and why), and the shim calls that the passing programs made (from each program's stderr, which
shim.log, from matrix.sh's second run with RATTLE_SHIM_LOG=2). With WORK2, both side by side (before, after)."""
import collections, glob, json, os, re, sys

REGRESSIONS = {
    "tests/buffer_lists:buffer_lists", "tests/buffer_lists/offsets:offsets", "tests/buffer_lists/messages:messages",
    "tests/programs/linux/unclaimed:unclaimed", "tests/programs/linux/signals:signals",
    "tests/programs/linux/options:options", "tests/library/pointers/heap:rebuild",
    "library/std/tests/system/signals:signals", "tests/library/process:variables",
}
LINE = re.compile(r"^rattle-shim: ([a-z0-9_]+)\(", re.M)


def load(work):
    modules = {}
    for line in open(os.path.join(work, "modules.tsv")):
        pid, module, rung = line.rstrip("\n").split("\t")
        modules[pid] = module
    rows = {}
    for line in open(os.path.join(work, "results.tsv")):
        f = line.rstrip("\n").split("\t")
        if f[0] == "order":
            continue
        rows[f[8]] = (f[2], f[9])
    calls = collections.defaultdict(collections.Counter)
    for pj in glob.glob(os.path.join(work, "shard*", "**", "program.json"), recursive=True):
        log = os.path.join(os.path.dirname(pj), "shim.log")
        if os.path.isfile(log):
            calls[json.load(open(pj))["id"]].update(LINE.findall(open(log, errors="replace").read()))
    return modules, rows, calls


def table(work):
    modules, rows, calls = load(work)
    per = collections.OrderedDict()
    for pid, module in modules.items():
        per.setdefault(module, []).append(pid)
    out = {}
    for module, pids in per.items():
        verdicts = collections.Counter(rows.get(p, ("NOT RUN", ""))[0] for p in pids)
        shim = collections.Counter()
        reached = 0
        for p in pids:
            if rows.get(p, ("",))[0] == "PASS":
                shim.update(calls[p])
                reached += bool(calls[p])
        bad = [(p, rows.get(p, ("NOT RUN", ""))) for p in pids if rows.get(p, ("",))[0] != "PASS"]
        out[module] = (len(pids), verdicts, shim, reached, bad)
    return out


def main():
    a = table(sys.argv[1])
    b = table(sys.argv[2]) if len(sys.argv) > 2 else None
    print("| module | programs | pass | fail | passing programs that reach the shim | shim calls (top) |" + (
        " after: pass | fail | reach the shim | shim calls (top) |" if b else ""))
    print("|---|---|---|---|---|---|" + ("---|---|---|---|" if b else ""))

    def cells(t, m):
        n, v, shim, reached, bad = t[m]
        top = ", ".join("%s %d" % kv for kv in shim.most_common(6)) or "none"
        return [str(v.get("PASS", 0)), str(n - v.get("PASS", 0)), "%d of %d" % (reached, v.get("PASS", 0)), top]

    for m in a:
        row = ["`%s`" % m, str(a[m][0])] + cells(a, m)
        if b and m in b:
            row += cells(b, m)
        print("| " + " | ".join(row) + " |")
    rows_a = load(sys.argv[1])[1]
    rows_b = load(sys.argv[2])[1] if b else {}
    print("\nregression tests (M1PLUS's shim programs, env::consts):")
    for pid in sorted(REGRESSIONS):
        print("- `%s`: before %s, after %s" % (pid, rows_a.get(pid, ("not run",))[0], rows_b.get(pid, ("not run",))[0] if b else "-"))
    for name, t in (("before", a), ("after", b)):
        if not t:
            continue
        print("\n%s, not passing:" % name)
        for m in t:
            for p, (verdict, detail) in t[m][4]:
                print("- %s `%s` (%s): %s %s" % (name, p, m, verdict, detail[:160]))


main()
