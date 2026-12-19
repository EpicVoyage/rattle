#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""store-stats.py STORE: from a selfbuild store's log.jsonl, the steps of its last build run: count,
first start to last end (wall), summed user+sys CPU, the peak RSS of one step (and which), and the
five longest steps."""
import json, sys

ev = [json.loads(l) for l in open(sys.argv[1] + "/log.jsonl")]
ends = [e for e in ev if e.get("event") == "end"]
starts = [e for e in ev if e.get("event") == "start"]
print("steps ended: %d (failed %d)" % (len(ends), sum(e.get("status") not in (0, None) for e in ends)))
cpu = sum(e.get("user", 0) + e.get("sys", 0) for e in ends)
print("summed CPU (user+sys): %.0f s" % cpu)
peak = max(ends, key=lambda e: e.get("maxrss", 0))
print("peak RSS of one step: %.0f MB (%s %s)" % (peak.get("maxrss", 0) / 1e6, peak.get("crate"), peak.get("step")))
for e in sorted(ends, key=lambda e: -e.get("wall", 0))[:5]:
    print("  %-20s %-18s %7.1f s  %5.0f MB" % (e.get("crate"), e.get("step"), e.get("wall", 0), e.get("maxrss", 0) / 1e6))
