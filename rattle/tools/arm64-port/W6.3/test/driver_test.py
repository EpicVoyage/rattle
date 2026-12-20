#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""driver_test.py WORKDIR: selfbuild.py's scheduling, keys and checks on stage 1's real crate graph (76
crates), with fake-stage1.py in place of the compiler, so it takes seconds and needs no build slot.

  1. a full build: every crate ok; never more than --jobs compiler processes at once; no step starts
     before the interfaces of its dependencies exist; two processes per crate, one of them
     `interface --codegen-output`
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
  9. early cutoff (keys over the dependencies' interface outputs): a body-only edit of a leaf (global)
     rebuilds only it; one of heap rebuilds only heap, std stays cached (W6.3's 240 s); a change of
     global's codegen interface alone rebuilds what is above it
 10. with a compiler whose interfaces copy nothing of their dependencies (FAKE_CUTOFF=1): an interface
     change of global rebuilds global and its direct dependents only
 11. negative control of the cutoff: a key that leaves out global's codegen interface (--ignore-dep
     alloc:global:codegen-interface) is caught by the built-against check (STALE) and by verify
 12. a selfbuild-2 store is taken over: every entry adopted, no step runs; an entry whose recorded
     inputs are not today's is not, and that crate is built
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


def build(*extra, log=None, expect=None, env_extra=None):
    env = dict(os.environ, FAKE_LOG=log or os.path.join(work, "fake.log"), FAKE_SLEEP="0.02", **(env_extra or {}))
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


def ran_set(last):
    return {r["crate"] for r in last["crates"] if r["ran"]}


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
        done.update((name, s) for s in step.split("+"))
check(peak <= 2 and peak == 2, "1. at most 2 compiler processes at once (peak %d)" % peak)
check(order_ok, "1. no step started before its dependencies' interfaces existed")
runs = sorted(step for t, kind, name, step in events if kind == "start")
check(runs == ["interface+codegen-interface"] * 76 + ["object"] * 76,
      "1. every crate's 2 processes ran once, its interfaces from one (%d runs)" % len(runs))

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

# 9: early cutoff. The store holds the tree's build (5's rerun and 7's base: heap is back to the tree's).
p, last = build(expect=0)
check(p.returncode == 0, "9. the tree's build is in the store")
key_of = dict(last["keys"])
g0 = open(os.path.join(store, "crates", "global", key_of["global"], "global.interface")).read()
root = touched_copy("global", "\n// a body-only edit FAKE_BODY\n", "body")
p, last = build("--override", "global=" + root, expect=0)
g1 = open(os.path.join(store, "crates", "global", last["keys"]["global"], "global.interface")).read()
check(p.returncode == 0 and ran_set(last) == {"global"} and g0 == g1 and
      all(last["keys"][n] == key_of[n] for n in above["global"]),
      "9. body-only edit of global (a leaf): only global rebuilt (%s), its interface the same, the %d crates "
      "above it keep their keys" % (" ".join(sorted(ran_set(last))), len(above["global"])))
root = touched_copy("heap", "\n// a body-only edit FAKE_BODY\n", "body")
p, last = build("--override", "heap=" + root, expect=0)
check(p.returncode == 0 and ran_set(last) == {"heap"} and last["keys"]["std"] == key_of["std"],
      "9. body-only edit of heap: only heap rebuilt (%s); std cached under its old key" % " ".join(sorted(ran_set(last))))
root = touched_copy("global", "\n// in the codegen interface only FAKE_CODEGEN\n", "cg")
p, last = build("--override", "global=" + root, expect=0)
check(p.returncode == 0 and ran_set(last) == {"global"} | above["global"],
      "9. a change of global's codegen interface alone: global and the %d crates above rebuilt" % len(above["global"]))

# 10: a compiler whose interfaces copy nothing of their dependencies, in a store of its own
saved = store
store = os.path.join(work, "store-cutoff")
cut = {"FAKE_CUTOFF": "1"}
p, last = build(env_extra=cut, expect=0)
check(p.returncode == 0 and len(ran_set(last)) == 76, "10. FAKE_CUTOFF=1: full build in its own store")
direct = {n for n, ds in deps.items() if "global" in ds}
root = touched_copy("global", "\npub const PROBE: u32 = 1;\n", "pub")
p, last = build("--override", "global=" + root, env_extra=cut, expect=0)
check(p.returncode == 0 and ran_set(last) == {"global"} | direct,
      "10. an interface change of global: global and its direct dependents rebuilt (%s), not the %d above them" % (
          " ".join(sorted(ran_set(last) - {"global"})), len(above["global"] - direct)))
store = saved

# 11: a wrong cutoff. alloc's key leaves out global's codegen interface: built so, then global's codegen
# interface changes and alloc's key stays the same
p, last = build("--target", "std", "--ignore-dep", "alloc:global:codegen-interface", expect=0)
v = subprocess.run([sys.executable, DRIVER, "verify", "--rattle", RATTLE, "--store", store], capture_output=True, text=True)
check(v.returncode != 0 and "leaves out global.codegen-interface" in v.stdout,
      "11. verify sees that alloc's key leaves out what its steps read: " + v.stdout.strip().splitlines()[0][:110])
root = touched_copy("global", "\n// in the codegen interface only, again FAKE_CODEGEN\n", "cg2")
p, last = build("--target", "std", "--ignore-dep", "alloc:global:codegen-interface", "--override", "global=" + root, expect=1)
stale = [x for x in last["problems"] if x["crate"] == "alloc" and "STALE" in x["text"]]
check(p.returncode != 0 and stale and "global.codegen-interface" in stale[0]["text"],
      "11. negative control: the wrong cutoff is caught: %s" % (stale[0]["text"][:120] if stale else "NOT CAUGHT"))
p, last = build("--target", "std", "--override", "global=" + root, expect=0)
check(p.returncode == 0 and "alloc" in ran_set(last), "11. the same touch with the right keys rebuilds alloc")

# 12: a selfbuild-2 store. Made from a store of this version: each entry moved to the key selfbuild-2
# gives the same sources (selfbuild.legacy_keys), its meta as selfbuild-2 wrote it.
p, last = build(expect=0)
legacy_store = os.path.join(work, "store-v2")
shutil.rmtree(legacy_store, ignore_errors=True)
shutil.copytree(store, legacy_store)
args = selfbuild.argparse.Namespace(rattle=RATTLE, top="compiler/cli/bootstrap", crates=None, override=None, step_option=None)
crates = selfbuild.load_graph(args)
tool = selfbuild.sha256_file(fake)
_, srcs = selfbuild.own_keys(crates, set(crates), tool, args)
lk = selfbuild.legacy_keys(crates, set(crates), tool, args, srcs)
for n in crates:
    cdir = os.path.join(legacy_store, "crates", n)
    for k in os.listdir(cdir):
        if k != last["keys"][n]:
            shutil.rmtree(os.path.join(cdir, k))
    os.rename(os.path.join(cdir, last["keys"][n]), os.path.join(cdir, lk[n]))
    mp = os.path.join(cdir, lk[n], "meta.json")
    m = json.load(open(mp))
    m = {"crate": n, "key": lk[n], "steps": m["steps"]}
    json.dump(m, open(mp, "w"))
bad_input = os.path.join(legacy_store, "crates", "alloc", lk["alloc"], "meta.json")
m = json.load(open(bad_input))
m["steps"]["object"]["inputs"]["global"]["interface"] = "0" * 64  # built against something else
json.dump(m, open(bad_input, "w"))
store = legacy_store
p, last = build(expect=0)
adopted = {x["crate"] for x in last.get("adopted", [])}
alloc_adopted = [x["steps"] for x in last.get("adopted", []) if x["crate"] == "alloc"]
check(p.returncode == 0 and len(adopted) == 76 and ran_set(last) == {"alloc"} and
      {r["crate"]: r["ran"] for r in last["crates"]}["alloc"] == ["object"] and
      alloc_adopted == [["interface", "codegen-interface"]],
      "12. a selfbuild-2 store: %d crates adopted, ran only %s (whose recorded object input was not today's)" % (
          len(adopted), {r["crate"]: r["ran"] for r in last["crates"] if r["ran"]}))
p, last = build(expect=0)
check(p.returncode == 0 and ran_set(last) == set() and not last.get("adopted"),
      "12. and a rerun has nothing left to adopt or build")
v = subprocess.run([sys.executable, DRIVER, "verify", "--rattle", RATTLE, "--store", store], capture_output=True, text=True)
check(v.returncode == 0, "12. verify on the adopted store: " + v.stdout.strip().splitlines()[-1])
store = saved

print("%d failed" % fails)
sys.exit(1 if fails else 0)
