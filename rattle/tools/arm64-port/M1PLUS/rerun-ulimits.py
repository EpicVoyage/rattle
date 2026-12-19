#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""rerun-ulimits.py TRIAGE.tsv REPO OUT: the programs that macOS's shell refused to start (`ulimit`
beyond what macOS allows, status 125) run again under the nearest limits that macOS does allow, to see
whether the program itself works. Nothing is rebuilt: each program's folder is cloned to OUT, its
program.json gets the adapted limits, and ladder.pl's own `run` compares status and stdout.

macOS's limits (macOS 26, arm64): RLIMIT_STACK's hard limit is 65520 KiB (`ulimit -Hs`), so
`-s unlimited` and any larger `-s` become `-s hard`; RLIMIT_AS (`-v`) cannot be set at all
(setrlimit gives EINVAL). A program with `-v` is not run again: its test is about running out of address
space (heap:refused and the like), and without the limit it could take the machine's memory. This is a look at the program, not a pass of the test:
a test that is about what happens at that limit can't mean the same here."""
import json, os, re, shutil, subprocess, sys

tri, repo, out = sys.argv[1], sys.argv[2], sys.argv[3]
ladder = os.path.join(repo, "tools/arm64-ladder/ladder.pl")
hard = subprocess.run(["/bin/sh", "-c", "ulimit -Hs"], capture_output=True, text=True).stdout.strip()
os.makedirs(out, exist_ok=True)
with open(tri) as f:
    head = f.readline().rstrip("\n").split("\t")
    rows = [dict(zip(head, l.rstrip("\n").split("\t"))) for l in f]
print("stack hard limit: %s KiB" % hard)
for r in rows:
    if "ulimit" not in r["cause"]:
        continue
    if "-v" in r.get("evidence", "") and re.search(r"ulimit [^;]*-v", r.get("evidence", "")):
        print("%s\tnot rerun: it needs RLIMIT_AS (-v), which macOS can't set" % r["id"])
        continue
    src = r["folder"]
    dst = os.path.join(out, os.path.basename(src))
    shutil.rmtree(dst, ignore_errors=True)
    subprocess.run(["cp", "-c", "-R", src, dst], check=True)
    pj = os.path.join(dst, "program.json")
    p = json.load(open(pj))
    old = p["expect"].get("ulimits") or []
    new = []
    for u in old:
        m = re.match(r"-s (\S+)$", u)
        if m:
            v = m.group(1)
            if v == "unlimited" or (hard != "unlimited" and int(v) > int(hard)):
                u = "-s hard"
            new.append(u)
        elif u.startswith("-v"):
            continue
        else:
            new.append(u)
    p["expect"]["ulimits"] = new
    json.dump(p, open(pj, "w"), indent=1)
    res = subprocess.run(["perl", ladder, "run", dst, os.path.join(dst, "program"), "60", repo],
                         capture_output=True, text=True).stdout.strip().split("\t")
    print("%s\t%s -> %s\t%s" % (r["id"], ",".join(old), ",".join(new) or "(none)", "\t".join(res)))
