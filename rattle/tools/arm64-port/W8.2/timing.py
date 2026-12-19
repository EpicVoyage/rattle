#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""timing.py WORK: per program of a run.sh work folder built with native-a64.sh, the hook's phases
(selfbuild's steps, the compiler's link, the Mac link) and each crate step's wall time from
selfbuild.err, then the sums. Shows which steps ran (not cached) and the slowest ones."""
import glob, os, re, sys
work = sys.argv[1]
rows, steps = [], []
for d in sorted(glob.glob(os.path.join(work, "[0-9]*-*"))):
    log = os.path.join(d, "build.log")
    if not os.path.exists(log):
        continue
    text = open(log).read()
    ph = dict(re.findall(r"native-a64: phase (steps|link|mac-link) ([0-9.]+) s", text))
    ran = re.findall(r"end   (\S+)\s+(\S+)\s+exit (\d+) wall ([0-9.]+) s", text)
    for crate, step, code, wall in ran:
        steps.append((float(wall), os.path.basename(d), crate, step, code))
    rows.append((os.path.basename(d), float(ph.get("steps", 0)), float(ph.get("link", 0)), float(ph.get("mac-link", 0)),
                 len(ran)))
print("program\tsteps_s\tlink_s\tmac_link_s\tsteps_run")
for r in rows:
    print("%s\t%.1f\t%.1f\t%.1f\t%d" % r)
print("sum: %d programs, steps %.0f s, link %.1f s, mac-link %.1f s; %d crate steps ran" % (
    len(rows), sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows), len(steps)))
print("slowest crate steps:")
for s in sorted(steps, reverse=True)[:12]:
    print("  %7.1f s  %s %s %s (exit %s)" % s)
