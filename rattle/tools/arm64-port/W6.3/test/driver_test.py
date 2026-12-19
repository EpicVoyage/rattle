#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""driver_test.py WORKDIR: selfbuild.py's scheduling, keys and checks on stage 1's real crate graph (76
crates), with fake-stage1.py in place of the compiler, so it takes seconds and needs no build slot.

  1. a full build: every crate ok; never more than --jobs compiler processes at once; no step starts
     before the interfaces of its dependencies exist
  2. a rerun with nothing changed runs nothing
  3. after touching one crate (global, by --override with a changed copy), exactly it and the crates
     above it rebuild
  4. negative control: a wrong key (--ignore-dep alloc:global) after another touch of global makes
     the built-against check reject alloc; without the wrong key the same touch passes
  5. verify passes on the store, and fails once a stored interface is changed behind its back
  6. a failing crate blocks the crates above it and no others
  7. a CI level job (--objects-only-for-targets --deps-cached-only) builds only its crate, from a
     store without objects, and fails if a dependency is missing
  8. the key covers a source file that is a symbolic link (hundreds are, into third_party/): changing
     the file it points to changes the folder's hash, and so does pointing it elsewhere
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "..", "selfbuild.py")
FAKE = os.path.join(HERE, "fake-stage1.py")
RATTLE = os.path.normpath(os.path.join(HERE, "../../../.."))
work = os.path.abspath(sys.argv[1])
shutil.rmtree(work, ignore_errors=True)
os.makedirs(work)
store = os.path.join(work, "store")
fake = os.path.join(work, "stage1")
with open(fake, "w") as f:
    f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, FAKE))
os.chmod(fake, 0o755)
fails = 0


def check(cond, what):
    global fails
    print(("PASS " if cond else "FAIL ") + what)
    fails += 0 if cond else 1


def build(*extra, log=None, expect=None):
    env = dict(os.environ, FAKE_LOG=log or os.path.join(work, "fake.log"), FAKE_SLEEP="0.02")
    p = subprocess.run([sys.executable, DRIVER, "build", "--rattle", RATTLE, "--stage1", fake, "--store", store,
                        "--jobs", "2"] + list(extra), env=env, capture_output=True, text=True)
    with open(os.path.join(store, "last-build.json")) as f:
        last = json.load(f)
    if expect is not None and p.returncode != expect:
        print(p.stdout[-3000:], p.stderr[-3000:])
    return p, last


def graph():
    out = subprocess.run([sys.executable, DRIVER, "graph", "--rattle", RATTLE], capture_output=True, text=True).stdout
    deps = {}
    for line in out.splitlines():
        name, rest = line.split()[0], line.split("<-")[1].split()
        deps[name] = rest
    return deps


deps = graph()
above = {}
for n in deps:
    above[n] = set()
changed = True
while changed:  # the transitive dependents
    changed = False
    for n, ds in deps.items():
        for d in ds:
            new = {n} | above[n]
            if not new <= above[d]:
                above[d] |= new
                changed = True


def touched_copy(name, text, tag):
    src = os.path.join(RATTLE, "library", name, "src")
    dst = os.path.join(work, "%s-%s" % (name, tag), "src")
    shutil.copytree(src, dst)
    with open(os.path.join(dst, "lib.rt"), "a") as f:
        f.write(text)
    return os.path.join(dst, "lib.rt")


# 1
flog = os.path.join(work, "fake1.log")
p, last = build(log=flog, expect=0)
check(p.returncode == 0 and all(r["verdict"] == "ok" for r in last["crates"]) and len(last["crates"]) == 76,
      "1. full build of %d crates: all ok" % len(last["crates"]))
events = []
for line in open(flog):
    kind, t, pid, name, step = line.split()
    events.append((float(t), kind, name, step))
events.sort()
live = peak = 0
done = set()
order_ok = True
for t, kind, name, step in events:
    if kind == "start":
        live += 1
        peak = max(peak, live)
        for d in deps[name]:
            if (d, "interface") not in done or (d, "codegen-interface") not in done:
                order_ok = False
                print("  %s.%s started before %s's interfaces" % (name, step, d))
    else:
        live -= 1
        done.add((name, step))
check(peak <= 2 and peak == 2, "1. at most 2 compiler processes at once (peak %d)" % peak)
check(order_ok, "1. no step started before its dependencies' interfaces existed")
check(len(events) == 2 * 76 * 3, "1. every crate's 3 steps ran once (%d runs)" % (len(events) // 2))

# 2
p, last = build(expect=0)
check(p.returncode == 0 and all(not r["ran"] for r in last["crates"]), "2. rerun with nothing changed: no step ran")

# 3
root = touched_copy("global", "\n// selfbuild touch 1\n", "t1")
p, last = build("--override", "global=" + root, expect=0)
rebuilt = {r["crate"] for r in last["crates"] if r["ran"]}
want = {"global"} | above["global"]
check(p.returncode == 0 and rebuilt == want,
      "3. touch global: rebuilt exactly global and its %d dependents (%d rebuilt, %d skipped)" % (
          len(want) - 1, len(rebuilt), 76 - len(rebuilt)))
p, last = build("--override", "global=" + root, expect=0)
check(all(not r["ran"] for r in last["crates"]), "3. and a second run with the same touch rebuilds nothing")
leaf = [n for n in deps if not above[n] and n != "bootstrap"] + ["file_header"]
print("  (the top crate is bootstrap; crates nothing depends on but it: %s)" % sorted(n for n in deps if above[n] == {"bootstrap"}))

# 4: the negative control. alloc's key leaves out global, so a touched global does not change it.
p, last = build("--target", "std", "--ignore-dep", "alloc:global", expect=0)  # keys without global, as built
root2 = touched_copy("global", "\n// selfbuild touch 2\n", "t2")
p, last = build("--target", "std", "--ignore-dep", "alloc:global", "--override", "global=" + root2, expect=1)
stale = [x for x in last["problems"] if x["crate"] == "alloc" and "STALE" in x["text"]]
check(p.returncode != 0 and stale, "4. negative control: wrong key (alloc ignores global) is caught: %s" % (
    stale[0]["text"][:110] if stale else "NOT CAUGHT"))
check({r["crate"]: r["verdict"] for r in last["crates"]}.get("std") == "blocked", "4. and std above it is blocked")
p, last = build("--target", "std", "--override", "global=" + root2, expect=0)
check(p.returncode == 0 and not last["problems"], "4. the same touch with the right keys passes")
p, last = build("--target", "std", "--ignore-dep", "alloc:global", "--override", "global=" + root2,
                "--rebuild-stale", expect=0)
check(p.returncode == 0 and "alloc" in {r["crate"] for r in last["crates"] if r["ran"]},
      "4. --rebuild-stale rebuilds the stale crate instead")

# 5
p, last = build(expect=0)
v = subprocess.run([sys.executable, DRIVER, "verify", "--rattle", RATTLE, "--store", store], capture_output=True, text=True)
check(v.returncode == 0, "5. verify on the store: " + v.stdout.strip().splitlines()[-1])
key = last["keys"]["os"]
iface = os.path.join(store, "crates", "os", key, "os.interface")
with open(iface, "a") as f:
    f.write("tampered\n")
v = subprocess.run([sys.executable, DRIVER, "verify", "--rattle", RATTLE, "--store", store], capture_output=True, text=True)
check(v.returncode != 0, "5. verify after changing os.interface in the store fails: " + v.stdout.strip().splitlines()[0])
p, last = build(expect=None)
check({r["crate"]: r["how"] for r in last["crates"]}["os"] == "built",
      "5. and build notices it (the output's hash no longer matches its record) and rebuilds os's interface")

# 6
root3 = touched_copy("heap", "\n// FAKE_FAIL\n", "fail")
p, last = build("--override", "heap=" + root3, expect=1)
v = {r["crate"]: r["verdict"] for r in last["crates"]}
blocked = {n for n, x in v.items() if x == "blocked"}
check(v["heap"].startswith("FAIL") and blocked == above["heap"] and all(
    v[n] == "ok" for n in deps if n != "heap" and n not in above["heap"]),
      "6. heap fails: its %d dependents are blocked, the other %d crates ok" % (len(blocked), 76 - 1 - len(blocked)))

# 7: a CI level job. A store with only interfaces (no objects) for the crates below base; base is built
# alone, its dependencies taken from the store; with one of them missing the job fails instead.
p, last = build("--target", "std_lemmas", expect=None)  # heap back to the tree's: the crates below base ok
ci = os.path.join(work, "ci-store")
shutil.rmtree(ci, ignore_errors=True)
shutil.copytree(store, ci)
for dirpath, _, files in os.walk(os.path.join(ci, "crates")):
    for name in files:
        if name.endswith(".object"):
            os.remove(os.path.join(dirpath, name))
shutil.rmtree(os.path.join(ci, "crates", "base"), ignore_errors=True)
saved, store = store, ci
os.environ["SELFBUILD_LOG"] = "logs/base.jsonl"  # as the workflow's level jobs log (a folder not yet there)
p, last = build("--target", "base", "--objects-only-for-targets", "--deps-cached-only", expect=0)
del os.environ["SELFBUILD_LOG"]
check(os.path.getsize(os.path.join(ci, "logs", "base.jsonl")) > 0, "7. SELFBUILD_LOG=logs/base.jsonl: the job's log is there")
ran = {r["crate"]: r["ran"] for r in last["crates"]}
check(p.returncode == 0 and ran["base"] == ["interface", "codegen-interface", "object"] and
      all(not v for n, v in ran.items() if n != "base"),
      "7. CI level job: base built alone, its %d dependencies from a store without objects" % (len(ran) - 1))
v = subprocess.run([sys.executable, DRIVER, "verify", "--rattle", RATTLE, "--store", ci], capture_output=True, text=True)
check(v.returncode == 0, "7. verify there: " + v.stdout.strip().splitlines()[-1])
shutil.rmtree(os.path.join(ci, "crates", "limits"))
shutil.rmtree(os.path.join(ci, "crates", "base"))
p, last = build("--target", "base", "--objects-only-for-targets", "--deps-cached-only", expect=1)
check(p.returncode != 0 and any(x["crate"] == "limits" and "deps-cached-only" in x["text"] for x in last["problems"]),
      "7. with limits missing from the store the job fails, and builds nothing")
store = saved

# 8: symbolic links are in the key (selfbuild.folder_hash)
sys.path.insert(0, os.path.dirname(DRIVER))
sys.dont_write_bytecode = True
import selfbuild  # noqa: E402
ln = os.path.join(work, "links")
os.makedirs(os.path.join(ln, "third_party"))
os.makedirs(os.path.join(ln, "crate", "src"))
for n in ("a.rt", "b.rt"):
    with open(os.path.join(ln, "third_party", n), "w") as f:
        f.write("pub fn %s() {}\n" % n[0])
os.symlink("../../third_party/a.rt", os.path.join(ln, "crate", "src", "linked.rt"))
src = os.path.join(ln, "crate", "src")
h0 = selfbuild.folder_hash(src)[0]
with open(os.path.join(ln, "third_party", "a.rt"), "a") as f:
    f.write("pub fn more() {}\n")
h1 = selfbuild.folder_hash(src)[0]
os.remove(os.path.join(src, "linked.rt"))
os.symlink("../../third_party/b.rt", os.path.join(src, "linked.rt"))
h2 = selfbuild.folder_hash(src)[0]
check(len({h0, h1, h2}) == 3, "8. a linked source's contents and its target are in the key")

print("%d failed" % fails)
sys.exit(1 if fails else 0)
