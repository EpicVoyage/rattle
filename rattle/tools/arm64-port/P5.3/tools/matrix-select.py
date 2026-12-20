#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""matrix-select.py CATALOG [regex|modules]: the ladder programs of P5.3's std matrix, and the std module each
one counts for.

The set: every runnable program of rungs m2.4 (args/env/stdin), m2.5 (files), m2.6 (threads), m2.8 (net,
signals); every test of library/std; and the tests/library folders on std's modules (formatting, paths,
collections, io, net, time, process, locks, sync, hashing, text). `regex` prints run.sh's -m regex,
`modules` a tab-separated id and module per program. A program counts for its first matching module, in the
order of MODULES below (so a net test that also spawns threads counts for net)."""
import json, re, sys

FOLDERS = ("formatting paths collections io net time process locks sync hashers readers listening queues "
           "trees text errors parsing threads promised deferred").split()
RUNGS = {"m2.4", "m2.5", "m2.6", "m2.8"}

# Regression tests, always in: M1PLUS's "shim" programs (its ladder/triage.tsv), which failed on the Mac before
# P5.3, and the program that prints env::consts (M4.3's finding).
REGRESSIONS = {
    "tests/buffer_lists:buffer_lists", "tests/buffer_lists/offsets:offsets", "tests/buffer_lists/messages:messages",
    "tests/programs/linux/unclaimed:unclaimed", "tests/programs/linux/signals:signals",
    "tests/programs/linux/options:options", "tests/library/pointers/heap:rebuild",
    "library/std/tests/system/signals:signals", "tests/library/process:variables",
}

SYNC_WORDS = ("mutex", "lock", "keyed", "barrier", "condvar", "channel", "once", "/queue", "/sync", "promised", "waiting")

# (module, test) in order: the first that holds names the program's module.
MODULES = [
    ("signal", lambda p, n, i: "signals" in n and ("signal" in i)),
    ("thread", lambda p, n, i: "/processors" in p),
    ("process", lambda p, n, i: "/process" in p or "exit_status" in p or ":exit" in i),
    ("net", lambda p, n, i: "net" in n or "/net" in p or "dns" in p or "sockets" in p or "/tcp" in p),
    ("env/args", lambda p, n, i: ("env" in n or "stdin" in n) and "fs" not in n and "threads" not in n),
    ("fs", lambda p, n, i: "fs" in n or "/files" in p or "/seeking" in p),
    ("sync", lambda p, n, i: any(w in p + i for w in SYNC_WORDS)),
    ("thread", lambda p, n, i: "threads" in n or "tls" in n or "/threads" in p),
    ("sync", lambda p, n, i: "atomics" in n),
    ("time", lambda p, n, i: "/time" in p),
    ("io", lambda p, n, i: "/io" in p or "/readers" in p or "/listening" in p),
    ("path", lambda p, n, i: "/paths" in p),
    ("collections", lambda p, n, i: any(w in p for w in ("/collections", "/queues", "/trees", "deque", "draining", "/knots"))),
    ("rand/hash", lambda p, n, i: "/hashers" in p),
    ("fmt", lambda p, n, i: any(w in p for w in ("/formatting", "/text", "/errors", "/parsing", "float_error"))),
]


def selected(c):
    for p in c["programs"]:
        if not p.get("runnable") or not p["rung"].startswith("m2"):
            continue
        pk = p["package"]
        if p["id"] in REGRESSIONS or p["rung"] in RUNGS or pk.startswith("library/std/") or any(pk.startswith("tests/library/" + f) for f in FOLDERS):
            yield p


def module(p):
    pk, needs, i = "/" + p["package"], set(p["needs"]), p["id"]
    for name, test in MODULES:
        if test(pk, needs, i):
            return name
    return "other std"


def main():
    c = json.load(open(sys.argv[1]))
    what = sys.argv[2] if len(sys.argv) > 2 else "modules"
    progs = list(selected(c))
    if what == "regex":
        print("^(?:" + "|".join(re.escape(p["id"]) for p in progs) + ")$")
    else:
        for p in progs:
            print("%s\t%s\t%s" % (p["id"], module(p), p["rung"]))


main()
