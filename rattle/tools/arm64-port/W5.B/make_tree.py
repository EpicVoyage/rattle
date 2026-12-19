#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""make_tree.py e2e|x86 SNAP OUT: lays out the crates of W5.B's stage0 test programs under OUT, with a
`crates` manifest for bootstrap/stage0-cache.sh on P3.9's e2e WORK (core .. object, from this repository's
paths, so that they are kept).

SNAP is the snapshot of the repository (run.sh snap), whose sources are the ones under test.

- `adapters`: SNAP's aapcs.rt, classes.rt, plan.rt and code.rt byte for byte, and its lib.rt with what
  needs the real object model, mir and pointers.rt cut out (as P4.1's make_crates.py cuts it), and stubs for
  the three functions that hosted's boundary.rt calls; what is left of lib.rt is verbatim, including
  `define_for`, which the tests call.
- e2e: `adapters_p41`, the same with P4.1's own code.rt (tools/arm64-port/P4.1/proposed), the negative
  control; `hosted`, SNAP's boundary.rt, enter.rt and routines.rt under e2e/hosted/lib.rt; the stand-ins
  (standin/); the real link, arm64 encode, A64 assembler and runtime from SNAP; and e2e/app, whose module
  `program` is e2e/app/support.rt followed by `link_hosted_mach_object` cut out of SNAP's codegen
  program.rt.
- x86: `adapters_head`, git HEAD's adapters (classes.rt, plan.rt, code.rt, and lib.rt cut the same way),
  next to `adapters`, on SNAP's x86 assembler, and x86/app.

MUTANT (env, e2e only): `code` adds a type error to adapters/code.rt (negative control of the build).
"""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "../../.."))

CUT = ["imported_names", "exports", "thread_end", "needs_image", "add", "add_for", "declare_functions",
       "adapter_id", "imported_name", "crossings", "declared_items", "definitions"]

STUBS = '''
// Stubs by tools/arm64-port/W5.B/make_tree.py for what hosted's boundary.rt calls; the test gives hosted
// its boundary itself.

pub fn imported_names(objects: &[Object]) -> Vec<Name> {
    let _ = objects;
    Vec::new()
}

pub fn exports(objects: &[Object]) -> Vec<(Name, ItemId)> {
    let _ = objects;
    Vec::new()
}

pub fn thread_end(objects: &[Object]) -> Option<ItemId> {
    let _ = objects;
    None
}
'''

P41_COMPILES = [
    ("                if let Some(register) = self.register(to)\n"
     "                    && register != R10\n"
     "                {\n"
     "                    self.pass(piece, register);\n",
     "                if let Some(register) = self.register(to) {\n"
     "                    if !matches!(register, R10) {\n"
     "                        self.pass(piece, register);\n"
     "                    }\n"),
    ("                if self.register(to) == Some(R10) {\n",
     "                if let Some(R10) = self.register(to) {\n"),
]

BASE_CRATES = [
    "core @/library/core/src/lib.rt",
    "os @/library/os/src/lib.rt core",
    "access @/library/access/src/lib.rt core os",
    "global @/library/global/src/lib.rt core",
    "alloc @/library/alloc/src/lib.rt core global",
    "heap @/library/heap/src/lib.rt core access os",
    "std @/library/std/src/lib.rt core access alloc global heap os",
    "std_lemmas @/compiler/lemmas/std/src/lib.rt core std",
    "goal_lemmas @/compiler/lemmas/goals/src/lib.rt core std_lemmas std",
    "limits @/compiler/limits/src/lib.rt core goal_lemmas std",
    "base @/compiler/base/src/lib.rt core goal_lemmas std_lemmas limits std",
    "encoding @/compiler/encoding/src/lib.rt core base goal_lemmas std_lemmas limits std",
    "pool @/compiler/pool/src/lib.rt core goal_lemmas limits std",
    "object @/compiler/backend/object/src/lib.rt core base encoding goal_lemmas std_lemmas limits pool std",
]


def cut_function(text, name):
    """Removes a top-level fn and its doc comments and attributes."""
    m = re.search(r"((?:^///[^\n]*\n|^#\[[^\n]*\]\n)*)^(?:pub )?fn " + name + r"\b[^\n]*\n(?:.*\n)*?^}\n\n?",
                  text, re.M)
    if not m:
        return text
    return text[:m.start()] + text[m.end():]


def lib(text):
    for name in CUT:
        text = cut_function(text, name)
    for old, new in [("mod pointers;\n", ""),
                     ("use layout::{ItemMap, Types};", "use layout::Types;"),
                     ("use limits::CompilationConfig;\n", ""),
                     ("use mir::PackedDeclaration;\n", ""),
                     ("use std::collections::HashSet;\n", "")]:
        assert old in text, old
        text = text.replace(old, new)
    for name in CUT:
        assert not re.search(r"^(?:pub )?fn " + name + r"\b", text, re.M), name
    return text + STUBS


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def adapters_crate(out, name, files, lib_text):
    folder = os.path.join(out, name)
    os.makedirs(folder)
    for file, text in files.items():
        write(os.path.join(folder, file + ".rt"), text)
    write(os.path.join(folder, "lib.rt"), lib(lib_text))


def read(path):
    with open(path) as f:
        return f.read()


def git_head(path):
    return subprocess.run(["git", "-C", REPO, "show", "HEAD:rattle/" + path], check=True,
                          capture_output=True, text=True).stdout


def cut_program(snap):
    """link_hosted_mach_object of codegen's program.rt, with its doc comment and attribute."""
    text = read(os.path.join(snap, "compiler/backend/codegen/src/program.rt"))
    m = re.search(r"((?:^///[^\n]*\n)*)(#\[never_panics\]\n)pub fn link_hosted_mach_object\b(?:.*\n)*?^}\n", text, re.M)
    assert m, "program.rt has no link_hosted_mach_object"
    return m.group(0)


def main():
    mode, snap, out = sys.argv[1], os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    for name in ["mir", "layout", "foreign"]:
        shutil.copytree(os.path.join(HERE, "standin", name), os.path.join(out, name))
    src = os.path.join(snap, "compiler/backend/abi/ffi/adapters/src")
    now = {f: read(os.path.join(src, f + ".rt")) for f in ["aapcs", "classes", "plan", "code"]}
    if os.environ.get("MUTANT") == "code":
        now["code"] += "\nfn mutant() -> u8 {\n    let wrong: u8 = KEPT_C_STACK;\n    wrong\n}\n"
    adapters_crate(out, "adapters", now, read(os.path.join(src, "lib.rt")))
    deps = "core assembler base foreign layout limits mir object std"
    crates = [line.replace("@", REPO, 1) for line in BASE_CRATES]
    if mode == "e2e":
        p41 = dict(now)
        p41_code = read(os.path.join(REPO, "tools/arm64-port/P4.1/proposed/adapters/src/code.rt.txt"))
        # P4.1's code compares `Register`s, which have no `PartialEq` (stage0: "a bound doesn't hold"),
        # so it would not build at all. These two lines become the matches of W5.B's code.rt, which emit
        # the same; the rest stays P4.1's.
        for old, new in P41_COMPILES:
            assert p41_code.count(old) == 1, old
            p41_code = p41_code.replace(old, new)
        p41["code"] = p41_code
        adapters_crate(out, "adapters_p41", p41, read(os.path.join(src, "lib.rt")))
        os.makedirs(os.path.join(out, "hosted"))
        shutil.copyfile(os.path.join(HERE, "e2e/hosted/lib.rt"), os.path.join(out, "hosted/lib.rt"))
        for f in ["boundary", "enter", "routines"]:
            shutil.copyfile(os.path.join(snap, "compiler/backend/abi/ffi/hosted/src", f + ".rt"),
                            os.path.join(out, "hosted", f + ".rt"))
        os.makedirs(os.path.join(out, "app"))
        shutil.copyfile(os.path.join(HERE, "e2e/app/main.rt"), os.path.join(out, "app/main.rt"))
        write(os.path.join(out, "app/program.rt"), read(os.path.join(HERE, "e2e/app/support.rt")) + "\n" + cut_program(snap))
        crates += [
            f"link {snap}/compiler/backend/link/src/lib.rt core object base goal_lemmas std_lemmas limits pool std",
            f"arm64_encode {snap}/compiler/backend/arm64/encode/src/lib.rt core std",
            f"assembler {snap}/compiler/backend/arm64/assembler/src/lib.rt core arm64_encode limits object std",
            f"runtime {snap}/compiler/backend/runtime/src/lib.rt core object assembler base goal_lemmas limits std",
            f"mir {out}/mir/lib.rt core base std",
            f"layout {out}/layout/lib.rt core base mir std",
            f"foreign {out}/foreign/lib.rt core base mir std",
            f"adapters {out}/adapters/lib.rt {deps}",
            f"adapters_p41 {out}/adapters_p41/lib.rt {deps}",
            f"hosted {out}/hosted/lib.rt core adapters assembler base goal_lemmas limits object runtime std",
            f"app {out}/app/main.rt core adapters adapters_p41 assembler base foreign hosted layout limits link mir"
            " object pool runtime std",
        ]
    elif mode == "x86":
        head = {f: git_head("compiler/backend/abi/ffi/adapters/src/" + f + ".rt") for f in ["classes", "plan", "code"]}
        adapters_crate(out, "adapters_head", head, git_head("compiler/backend/abi/ffi/adapters/src/lib.rt"))
        os.makedirs(os.path.join(out, "app"))
        shutil.copyfile(os.path.join(HERE, "x86/app/main.rt"), os.path.join(out, "app/main.rt"))
        crates += [
            f"assembler {snap}/compiler/backend/x86/assembler/src/lib.rt core object base goal_lemmas limits std",
            f"mir {out}/mir/lib.rt core base std",
            f"layout {out}/layout/lib.rt core base mir std",
            f"foreign {out}/foreign/lib.rt core base mir std",
            f"adapters_head {out}/adapters_head/lib.rt {deps}",
            f"adapters {out}/adapters/lib.rt {deps}",
            f"app {out}/app/main.rt core adapters adapters_head assembler base foreign layout mir object std",
        ]
    else:
        sys.exit("make_tree.py: mode is e2e or x86")
    write(os.path.join(out, "crates"), "\n".join(crates) + "\n")
    print(f"{mode} tree in {out}")


if __name__ == "__main__":
    main()
