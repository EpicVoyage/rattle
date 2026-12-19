# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""check_unreached.py [--program F] [--executable F] [--steps F]: W4.2's static check that the ELF
relinker's image (compiler/backend/link/src/relink/image.rt) is not reached for aarch64-macos.

`Image` is private to the link crate's `relink` module, and only `Relinker::link_shared` makes one.
So image.rt runs for a target only if a `Relinker` links for it. The check reads the tree (or the
files given, for the negative controls in run.sh) and fails unless all of these hold:

1. In compiler/backend/link/src, `Image::new(` appears only in relink.rt, and `mod image` is private.
2. Outside the link crate and its tests, only codegen/src/program.rt names `Relinker`, and its one
   call of the relinker (`self.relinker.link…`) is in the `Format::Elf =>` arm of a match.
3. program.rt: `Format::MachObject =>` links with `whole_mach_object`, which calls
   `link::link_macho_object` and never the relinker; `fn patches` is true only for `Format::Elf`.
4. cli/rattle/src/build/executable.rt: for `BuildTarget::Arm64Macos`, `new_program` gives
   `Program::new_mach_object`, and a program that doesn't patch isn't kept for the next link.
5. cli/src/steps.rt: `link_inputs` sends `Arm64Macos` to `link_mach_object`, which makes a
   `Program::new_mach_object`.

It prints one line per check and exits 0 if all pass, 1 otherwise. It uses the standard library only.
"""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
LINK = os.path.join(REPO, "compiler/backend/link")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def code_only(text):
    """Drops // comments, so that a doc comment can't pass for code."""
    return "\n".join(re.sub(r"//.*", "", line) for line in text.splitlines())


def function(text, name):
    """The text of `fn name` up to its matching brace, or ''."""
    m = re.search(r"\bfn\s+%s\b" % re.escape(name), text)
    if not m:
        return ""
    i = text.find("{", m.end())
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[m.start():j + 1]
    return ""


def rt_files(root):
    for top, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "graph", "bazel-out")]
        for f in files:
            if f.endswith(".rt"):
                yield os.path.join(top, f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--program", default=os.path.join(REPO, "compiler/backend/codegen/src/program.rt"))
    ap.add_argument("--executable", default=os.path.join(REPO, "compiler/cli/rattle/src/build/executable.rt"))
    ap.add_argument("--steps", default=os.path.join(REPO, "compiler/cli/src/steps.rt"))
    args = ap.parse_args()
    results = []

    def check(name, ok, detail=""):
        results.append(ok)
        print("%s %s%s" % ("pass" if ok else "FAIL", name, (": " + detail) if detail else ""))

    # 1. Only Relinker::link_shared makes an Image.
    makers = []
    for path in rt_files(os.path.join(LINK, "src")):
        if "Image::new(" in code_only(read(path)):
            makers.append(os.path.relpath(path, LINK))
    relink = code_only(read(os.path.join(LINK, "src/relink.rt")))
    private = re.search(r"^mod image;", relink, re.M) is not None and "pub mod image" not in relink
    in_link_shared = "Image::new(" in function(relink, "link_shared")
    check("1 Image::new only in Relinker::link_shared, image private",
          makers == ["src/relink.rt"] and private and in_link_shared,
          "makers %s, private %s, in link_shared %s" % (sorted(makers), private, in_link_shared))

    # 2. Who names Relinker outside the link crate and its tests.
    program_path = os.path.realpath(args.program)
    users = []
    for path in rt_files(os.path.join(REPO, "compiler")):
        real = os.path.realpath(path)
        if real.startswith(os.path.realpath(LINK) + os.sep):
            continue
        if re.search(r"\bRelinker\b", code_only(read(path))):
            users.append(os.path.relpath(path, REPO))
    program_text = code_only(read(args.program))
    if re.search(r"\bRelinker\b", program_text):
        users.append("compiler/backend/codegen/src/program.rt")
    users = sorted(set(users))
    check("2a only program.rt names Relinker outside link", users == ["compiler/backend/codegen/src/program.rt"],
          str(users))
    calls = [line.strip() for line in program_text.splitlines() if "relinker.link" in line]
    check("2b program.rt calls the relinker only in the Format::Elf arm",
          len(calls) == 1 and calls[0].startswith("Format::Elf =>"), str(calls))

    # 3. The Mach-O arm and `patches`.
    mach_arm = [line.strip() for line in program_text.splitlines() if line.strip().startswith("Format::MachObject =>")]
    link_arm = [a for a in mach_arm if "whole_mach_object" in a]
    whole = function(program_text, "whole_mach_object")
    check("3a Format::MachObject links with whole_mach_object",
          len(link_arm) == 1 and "link::link_macho_object" in whole and "relinker" not in whole,
          "%s; whole_mach_object calls link_macho_object %s" % (link_arm, "link::link_macho_object" in whole))
    patches = function(program_text, "patches")
    check("3b Program::patches only for Format::Elf",
          re.search(r"matches!\(\s*self\.format\s*,\s*Format::Elf\s*\)", patches) is not None, " ".join(patches.split()[-6:]))

    # 4. executable.rt
    exe = code_only(read(args.executable))
    new_program = function(exe, "new_program")
    m = re.search(r"if\s+arguments\.target\s*==\s*BuildTarget::Arm64Macos\s*\{\s*Program::new_mach_object\(", new_program)
    keeps = re.search(r"if\s+!program\.patches\(\)\s*\{\s*return\s+Ok\(\(\)\);", function(exe, "link"))
    check("4 executable.rt: Arm64Macos gets new_mach_object, and it isn't kept",
          m is not None and keeps is not None and "Program::new(" not in exe.replace(new_program, ""),
          "new_mach_object for Arm64Macos %s, not kept %s" % (m is not None, keeps is not None))

    # 5. steps.rt
    steps = code_only(read(args.steps))
    inputs = function(steps, "link_inputs")
    sends = re.search(r"is_mach_object\s*=\s*arguments\.target\s*==\s*BuildTarget::Arm64Macos", inputs) and \
        re.search(r"if\s+is_mach_object\s*\{\s*return\s+link_mach_object\(", inputs)
    makes = "Program::new_mach_object(" in function(steps, "link_mach_object")
    check("5 steps.rt: Arm64Macos goes to link_mach_object, a Program::new_mach_object",
          bool(sends) and makes, "sends %s, makes %s" % (bool(sends), makes))

    print("all passed" if all(results) else "failed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
