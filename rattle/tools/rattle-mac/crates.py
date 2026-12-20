#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""crates.py: the crates file of tools/rattle-mac/build.sh, and the Bazel labels of the ladder hook.

    crates.py plan CRATES LIBRARY OUTDIR     -> OUTDIR/rattle.crates, OUTDIR/plan.json; prints the program
    crates.py bazel REPO PACKAGE_DIR LABEL... -> rust:/c: lines for a package's rust_deps/cc_deps labels
    crates.py bazel-crates REPO LABEL...     -> the same for the cc_deps/rust_deps of these Rattle crates' rules
    crates.py keys LAST_BUILD STORE NAME STEP -> the store path of a crate's step output
    crates.py unar ARCHIVE OUTDIR            -> the members of an ar archive, one file each

A crates file has one crate per line, `NAME ROOT [DEPENDENCY...]` (stage0's and selfbuild's form), plus:

    NAME rust:PATH.rs [edition=YEAR] [DEPENDENCY...]                  a Rust crate, built by rustc
    NAME rust:PATH/Cargo.toml [features=A,B] [no-default-features]     a Cargo package, cargo --offline
    NAME c:PATH.c [PATH.c...] [cflag=FLAG...]                          C files, clang -arch arm64

`#` starts a comment. Relative paths are relative to the crates file, and `~/` is the home folder. The library crates (core, os,
access, global, alloc, heap, std) need no line: one that a crate names is added from LIBRARY, with what
it needs. A Rattle crate may name Rust or C crates among its dependencies; they go to the link, not to
the Rattle steps. The last Rattle crate is the program.
"""
import ast
import json
import os
import sys

LIBRARY = [  # name, root below LIBRARY, dependencies (catalog.json's crates table)
    ("core", "core/src/lib.rt", []),
    ("os", "os/src/lib.rt", ["core"]),
    ("access", "access/src/lib.rt", ["core", "os"]),
    ("global", "global/src/lib.rt", ["core"]),
    ("alloc", "alloc/src/lib.rt", ["core", "global"]),
    ("heap", "heap/src/lib.rt", ["core", "access", "os"]),
    ("std", "std/src/lib.rt", ["core", "access", "alloc", "global", "heap", "os"]),
]
LIBRARY_NAMES = [n for n, _, _ in LIBRARY]


def fail(msg):
    sys.stderr.write("error: crates: %s\n" % msg)
    sys.exit(1)


def parse(path):
    base = os.path.dirname(os.path.abspath(path))
    rows = []
    for number, line in enumerate(open(path), 1):
        line = line.split("#", 1)[0].split()
        if not line:
            continue
        if len(line) < 2:
            fail("%s:%d: a line is NAME ROOT [DEPENDENCY...]" % (path, number))
        name, root, rest = line[0], line[1], line[2:]
        where = "%s:%d" % (path, number)
        if not name.replace("_", "a").isalnum() or name[0].isdigit():
            fail("%s: `%s` is not a crate name" % (where, name))
        if any(r["name"] == name for r in rows):
            fail("%s: `%s` is given twice" % (where, name))
        row = {"name": name, "where": where}
        if root.startswith("rust:"):
            target = os.path.normpath(os.path.join(base, os.path.expanduser(root[5:])))
            row["kind"] = "cargo" if os.path.basename(target) == "Cargo.toml" else "rust"
            row["path"] = target
            row["edition"] = "2024"
            row["features"] = []
            row["default_features"] = True
            row["deps"] = []
            for word in rest:
                if word.startswith("edition="):
                    row["edition"] = word[8:]
                elif word.startswith("features="):
                    row["features"] = [f for f in word[9:].split(",") if f]
                elif word == "no-default-features":
                    row["default_features"] = False
                else:
                    row["deps"].append(word)
            if row["kind"] == "rust" and not target.endswith(".rs"):
                fail("%s: rust:%s is neither a .rs file nor a Cargo.toml" % (where, root[5:]))
        elif root.startswith("c:"):
            row["kind"] = "c"
            row["files"] = [os.path.normpath(os.path.join(base, os.path.expanduser(root[2:])))]
            row["cflags"] = []
            for word in rest:
                if word.startswith("cflag="):
                    row["cflags"].append(word[6:])
                else:
                    row["files"].append(os.path.normpath(os.path.join(base, os.path.expanduser(word))))
        else:
            row["kind"] = "rattle"
            row["root"] = os.path.normpath(os.path.join(base, os.path.expanduser(root)))
            row["deps"] = rest
        for key in ("path", "root"):
            if key in row and not os.path.isfile(row[key]):
                fail("%s: no file %s" % (where, row[key]))
        for f in row.get("files", []):
            if not os.path.isfile(f):
                fail("%s: no file %s" % (where, f))
        rows.append(row)
    return rows


def plan(crates, library, outdir):
    rows = parse(crates)
    by_name = {r["name"]: r for r in rows}
    foreign = {r["name"] for r in rows if r["kind"] != "rattle"}
    # The library crates that are named but not given, with what they need.
    wanted = set()

    def want(n):
        if n in wanted or n in by_name:
            return
        wanted.add(n)
        for _, _, deps in [x for x in LIBRARY if x[0] == n]:
            for d in deps:
                want(d)

    for r in rows:
        for d in r.get("deps", []):
            if d in LIBRARY_NAMES:
                want(d)
            elif d not in by_name:
                fail("%s: `%s` names `%s`, which no line gives" % (r["where"], r["name"], d))
    rattle = []
    for n, root, deps in LIBRARY:
        if n in wanted:
            path = os.path.join(library, root)
            if not os.path.isfile(path):
                fail("no library root %s (give --library)" % path)
            rattle.append({"name": n, "root": path, "deps": deps, "library": True})
    seen = {r["name"] for r in rattle}
    closure = {}
    for r in rattle:
        closure[r["name"]] = set(r["deps"]).union(*[closure[d] for d in r["deps"]])
    for r in rows:
        if r["kind"] != "rattle":
            continue
        for d in r["deps"]:
            if d not in foreign and d not in seen:
                fail("%s: `%s` comes before `%s`, which it uses; list a crate after its dependencies" %
                     (r["where"], d, r["name"]))
        # A step needs every crate below, not only the direct ones (a dependency's interface names
        # the crates it was built against), in the file's order.
        below = set()
        for d in r["deps"]:
            if d not in foreign:
                below.add(d)
                below.update(closure[d])
        closure[r["name"]] = below
        rattle.append({"name": r["name"], "root": r["root"], "library": r["name"] in LIBRARY_NAMES,
                       "deps": [x["name"] for x in rattle if x["name"] in below],
                       "direct": [d for d in r["deps"] if d not in foreign],
                       "foreign": [d for d in r["deps"] if d in foreign]})
        seen.add(r["name"])
    programs = [r for r in rattle if not r["library"]]
    if not programs:
        fail("%s has no Rattle crate of its own" % crates)
    rust = [r for r in rows if r["kind"] in ("rust", "cargo")]
    for r in rust:
        for d in r["deps"]:
            if d not in by_name or by_name[d]["kind"] not in ("rust", "cargo"):
                fail("%s: a Rust crate may only name Rust crates, not `%s`" % (r["where"], d))
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "rattle.crates"), "w") as f:
        for r in rattle:
            f.write(" ".join([r["name"], r["root"]] + r["deps"]) + "\n")
    out = {"program": programs[-1]["name"], "rattle": rattle, "rust": rust,
           "c": [r for r in rows if r["kind"] == "c"]}
    json.dump(out, open(os.path.join(outdir, "plan.json"), "w"), indent=1)
    print(programs[-1]["name"])


class Recorder(dict):
    """The globals of a BUILD.bazel file: every call is recorded, every other name is a function."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def __missing__(self, key):
        if key in ("True", "False", "None", "len", "range", "str", "dict", "list", "enumerate"):
            raise KeyError(key)

        def call(*args, **kwargs):
            self.calls.append((key, args, kwargs))
            return None
        return call


def read_build(package):
    """The calls of a package's BUILD.bazel, evaluated as Python with every unknown name a recorder."""
    text = open(os.path.join(package, "BUILD.bazel")).read()
    rec = Recorder()
    rec["glob"] = lambda include, **kw: sorted(
        os.path.relpath(p, package) for pat in include for p in __import__("glob").glob(os.path.join(package, pat)))
    rec["select"] = lambda d: d.get("//conditions:default", [])
    exec(compile(ast.parse(text), "BUILD.bazel", "exec"), {"__builtins__": __builtins__}, rec)
    return rec.calls


def foreign_line(repo, package, label, seen):
    """The crates line of a rust_library or cc_library label, relative to PACKAGE (a folder of REPO)."""
    if label.startswith("//"):
        where, _, name = label[2:].partition(":")
        package, name = os.path.join(repo, where), name or os.path.basename(where)
    elif label.startswith(":"):
        name = label[1:]
    else:
        fail("can't read the label %s" % label)
    found = [c for c in read_build(package) if c[2].get("name") == name and c[0] in ("rust_library", "cc_library")]
    if not found:
        fail("%s/BUILD.bazel has no rust_library or cc_library `%s`" % (package, name))
    kind, _, kw = found[0]
    srcs = [s for s in kw.get("srcs", []) if not s.endswith(".h")]
    key = (package, name)
    if key in seen:
        return None
    seen.add(key)
    if kind == "rust_library":
        root = kw.get("crate_root") or (srcs[0] if len(srcs) == 1 else "lib.rs")
        ed = kw.get("edition", "2021")
        return "%s rust:%s edition=%s" % (kw.get("crate_name", name), os.path.join(package, root), ed)
    # Bazel's default compilation mode, fastbuild, doesn't optimize, and tests rely on it: at build.sh's
    # -O2, clang shrinks tests/ffi/probes' `volatile uint8_t page[4096]` to one byte, so its use_stack no
    # longer reaches a thread's guard. The rule's own copts come after, and so win.
    # -mcmodel=medium is the x86-64 code model of objects over 2 GB; arm64 Mach-O has none.
    flags = ["cflag=-O0"] + ["cflag=" + f for f in kw.get("copts", []) if not f.startswith("-mcmodel")]
    for d in kw.get("defines", []):
        flags.append("cflag=-D" + d)
    files = [os.path.join(package, s) for s in srcs]
    # C names only have to be distinct: the package goes into them.
    tag = os.path.relpath(package, repo).replace("/", "_").replace("-", "_").replace(".", "_")
    return " ".join(["c_%s_%s" % (tag, name.replace("-", "_")), "c:" + files[0]] + files[1:] + flags)


def bazel(repo, package, labels):
    seen = set()
    for label in labels:
        line = foreign_line(repo, package, label, seen)
        if line:
            print(line)


def bazel_crates(repo, labels):
    """The foreign lines of every rattle crate label's own cc_deps and rust_deps (//pkg:name)."""
    seen = set()
    for label in labels:
        if not label.startswith("//") or label.startswith("//library/"):
            continue
        where, _, name = label[2:].partition(":")
        package = os.path.join(repo, where)
        if not os.path.isfile(os.path.join(package, "BUILD.bazel")):
            continue
        for kind, _, kw in read_build(package):
            if kw.get("name") == name and kind.startswith("rattle_"):
                for dep in list(kw.get("cc_deps") or []) + list(kw.get("rust_deps") or []):
                    line = foreign_line(repo, package, dep, seen)
                    if line:
                        print(line)


def unar(archive, outdir):
    """Writes each member of a BSD (macOS) or GNU ar archive to OUTDIR as NNNN-NAME and prints the paths.
    Members with the same name stay apart, which `ar x` would overwrite."""
    data = open(archive, "rb").read()
    if data[:8] != b"!<arch>\n":
        fail("%s is not an ar archive" % archive)
    os.makedirs(outdir, exist_ok=True)
    pos, n = 8, 0
    while pos + 60 <= len(data):
        head = data[pos:pos + 60]
        name = head[:16].decode().strip()
        size = int(head[48:58].decode().strip())
        body = data[pos + 60:pos + 60 + size]
        if name.startswith("#1/"):  # BSD: the name's length, then the name, at the start of the body
            k = int(name[3:])
            name, body = body[:k].rstrip(b"\0").decode(), body[k:]
        pos += 60 + size + (size & 1)
        if name.startswith("__.SYMDEF") or name in ("/", "//") or not name.endswith(".o"):
            continue
        n += 1
        path = os.path.join(outdir, "%04d-%s" % (n, os.path.basename(name.rstrip("/"))))
        open(path, "wb").write(body)
        print(path)


def keys(last_build, store, name, step):
    s = json.load(open(last_build))
    print(os.path.join(store, "crates", name, s["keys"][name], name + "." + step))


def main():
    if len(sys.argv) >= 5 and sys.argv[1] == "plan":
        plan(sys.argv[2], sys.argv[3], sys.argv[4])
    elif len(sys.argv) >= 4 and sys.argv[1] == "bazel":
        bazel(sys.argv[2], sys.argv[3], sys.argv[4:])
    elif len(sys.argv) >= 3 and sys.argv[1] == "bazel-crates":
        bazel_crates(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) == 6 and sys.argv[1] == "keys":
        keys(*sys.argv[2:])
    elif len(sys.argv) == 4 and sys.argv[1] == "unar":
        unar(sys.argv[2], sys.argv[3])
    else:
        sys.stderr.write(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
