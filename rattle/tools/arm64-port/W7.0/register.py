#!/usr/bin/env python3
"""register.py TASK PATCH: derives the claims of an in-flight task's patch and records them with
claims.py claim --agent TASK --task TASK --force, one call per derived region (W7.0)."""
import json, subprocess, sys, tempfile, os
graph = "/Volumes/StorSSD/rattle/rattle/tools/arm64-port/graph"
task, patch = sys.argv[1], os.path.abspath(sys.argv[2])
out = tempfile.mktemp(suffix=".json")
subprocess.run([sys.executable, "claims.py", "derive", "--patch", patch, "--json", out], cwd=graph, check=True,
               stdout=subprocess.DEVNULL)
claims = json.load(open(out))
os.unlink(out)
ok = bad = fallback = 0
for c in claims:
    cmd = [sys.executable, "claims.py", "claim", "--agent", task, "--task", task, "--kind", c["kind"], "--force"]
    if c.get("items"):
        cmd += ["--items", ",".join(c["items"])]
    cmd.append(c["region"])
    r = subprocess.run(cmd, cwd=graph, capture_output=True, text=True)
    if r.returncode != 0 and c.get("path") and c["path"] != c["region"]:
        # A gap, or a function the working tree no longer has: claim its whole file instead (coarser).
        cmd[-1] = c["path"]
        r2 = subprocess.run(cmd, cwd=graph, capture_output=True, text=True)
        if r2.returncode == 0:
            fallback += 1
            print("as file", c["kind"], c["region"], "->", c["path"])
            continue
    if r.returncode == 0:
        ok += 1
    else:
        bad += 1
        print("FAILED", c["kind"], c["region"], r.stdout.strip()[-300:], r.stderr.strip()[-300:])
print("%s: %d derived, %d claimed, %d as their file, %d failed" % (task, len(claims), ok, fallback, bad))
