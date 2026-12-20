#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0

"""Writes catalog.json: every test program with an expected result, as a ladder for the arm64 port.

    python3 -I tools/arm64-ladder/catalog.py [--repo DIR] [--output FILE]

It reads the BUILD.bazel files with a small evaluator of Starlark's expressions (never exec), so a
file it can't read is listed under "unread" rather than run. The programs are:

  program_test  (//tests:defs.bzl)              status and stdout, as tests/defs.bzl checks them
  joined_test   (//tests:defs.bzl)              a crate joined to a foreign image (listed, not runnable here)
  printing_test (//compiler/test-harness:defs.bzl)  stdout of a program built on the compiler's crates
  reference cases (reference/tests/programs/*/*.rt) "//=" lines: what they print, then "returns N"

Each gets the crates it needs in link order, as stage0.sh's CRATES list wants them.
"""

import argparse
import ast
import json
import os
import re
import sys

PROGRAM_RULES = {
    ("program_test", "//tests:defs.bzl"): "program_test",
    ("joined_test", "//tests:defs.bzl"): "joined_test",
    ("printing_test", "//compiler/test-harness:defs.bzl"): "printing_test",
}
LIBRARY_RULES = {"rattle_library", "rattle_binary", "unit_tests"}
SKIP_DIRS = {"build", ".git", "node_modules", "bazel-out"}
# The library's crates that std and the like stand on. Anything outside library/ is the program's own.
ALLOC_FAMILY = {"alloc", "bump", "heap", "global", "arena", "access", "os"}
PANICKED, OVERFLOWED = 132, 133


class Unsupported(Exception):
    pass


class Recorder:
    def __init__(self, name, origin):
        self.name, self.origin = name, origin


class Evaluator:
    """Evaluates the expressions that BUILD files use. Rules are Recorders, whose calls are kept."""

    def __init__(self, repo, package, packages):
        self.repo, self.package, self.packages = repo, package, packages
        self.scope = {
            "True": True, "False": False, "None": None,
            "len": len, "str": str, "int": int, "sorted": sorted, "list": list, "dict": dict,
            "enumerate": lambda it: list(enumerate(it)), "zip": lambda *a: list(zip(*a)),
            "range": lambda *a: list(range(*a)), "any": any, "all": all,
            "Label": lambda text: text, "fail": self._fail, "print": lambda *a, **k: None,
            "glob": self.glob, "select": self.select, "package_name": lambda: self.package,
        }
        self.calls = []

    def _fail(self, *args, **kwargs):
        raise Unsupported("fail(%r)" % (args,))

    def select(self, choices, **kwargs):
        return choices.get("//conditions:default", next(iter(choices.values())))

    def glob(self, include, exclude=(), allow_empty=True, exclude_directories=1):
        base = os.path.join(self.repo, self.package)
        def regex(pattern):
            out, i = "", 0
            while i < len(pattern):
                if pattern.startswith("**/", i):
                    out, i = out + "(?:.*/)?", i + 3
                elif pattern.startswith("**", i):
                    out, i = out + ".*", i + 2
                elif pattern[i] == "*":
                    out, i = out + "[^/]*", i + 1
                elif pattern[i] == "?":
                    out, i = out + "[^/]", i + 1
                else:
                    out, i = out + re.escape(pattern[i]), i + 1
            return re.compile(out + r"\Z")
        wanted, unwanted = [regex(p) for p in include], [regex(p) for p in exclude]
        found = []
        for top, dirs, files in os.walk(base):
            rel = os.path.relpath(top, base)
            dirs[:] = sorted(d for d in dirs if not os.path.exists(os.path.join(top, d, "BUILD.bazel"))
                             and not os.path.exists(os.path.join(top, d, "BUILD")))
            for name in sorted(files):
                path = name if rel == "." else rel + "/" + name
                if any(w.match(path) for w in wanted) and not any(u.match(path) for u in unwanted):
                    found.append(path)
        return sorted(found)

    # Statements
    def run(self, tree):
        for node in tree.body:
            if isinstance(node, ast.Expr):
                self.value(node.value)
            elif isinstance(node, ast.Assign):
                value = self.value(node.value)
                for target in node.targets:
                    self.assign(target, value)
            elif isinstance(node, ast.AugAssign):
                current = self.value(node.target)
                self.assign(node.target, self.binop(node.op, current, self.value(node.value)))
            elif isinstance(node, (ast.Pass,)):
                pass
            else:
                raise Unsupported("statement %s at line %d" % (type(node).__name__, node.lineno))

    def assign(self, target, value):
        if isinstance(target, ast.Name):
            self.scope[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            for t, v in zip(target.elts, list(value)):
                self.assign(t, v)
        else:
            raise Unsupported("assignment to %s" % type(target).__name__)

    def binop(self, op, a, b):
        if isinstance(op, ast.Add):
            return a + b
        if isinstance(op, ast.Mod):
            return a % b
        if isinstance(op, ast.BitOr):
            return a | b if not isinstance(a, dict) else {**a, **b}
        if isinstance(op, ast.Mult):
            return a * b
        if isinstance(op, ast.Sub):
            return a - b
        if isinstance(op, ast.LShift):
            return a << b
        if isinstance(op, ast.RShift):
            return a >> b
        if isinstance(op, ast.FloorDiv):
            return a // b
        raise Unsupported("operator %s" % type(op).__name__)

    def comprehension(self, generators, emit):
        saved = dict(self.scope)
        try:
            def loop(index):
                if index == len(generators):
                    emit()
                    return
                generator = generators[index]
                for item in self.value(generator.iter):
                    self.assign(generator.target, item)
                    if all(self.value(test) for test in generator.ifs):
                        loop(index + 1)
            loop(0)
        finally:
            self.scope = saved

    def value(self, node):
        kind = type(node)
        if kind is ast.Constant:
            return node.value
        if kind is ast.Name:
            if node.id not in self.scope:
                # A name that nothing defined or loaded is one of Bazel's own rules, like genrule.
                return Recorder(node.id, "builtin")
            return self.scope[node.id]
        if kind is ast.List:
            return [self.value(e) for e in node.elts]
        if kind is ast.Tuple:
            return tuple(self.value(e) for e in node.elts)
        if kind is ast.Dict:
            out = {}
            for k, v in zip(node.keys, node.values):
                if k is None:
                    out.update(self.value(v))
                else:
                    out[self.value(k)] = self.value(v)
            return out
        if kind is ast.BinOp:
            return self.binop(node.op, self.value(node.left), self.value(node.right))
        if kind is ast.UnaryOp:
            operand = self.value(node.operand)
            if isinstance(node.op, ast.Not):
                return not operand
            if isinstance(node.op, ast.USub):
                return -operand
            raise Unsupported("unary %s" % type(node.op).__name__)
        if kind is ast.BoolOp:
            if isinstance(node.op, ast.And):
                result = True
                for v in node.values:
                    result = self.value(v)
                    if not result:
                        return result
                return result
            result = False
            for v in node.values:
                result = self.value(v)
                if result:
                    return result
            return result
        if kind is ast.Compare:
            left = self.value(node.left)
            for op, right_node in zip(node.ops, node.comparators):
                right = self.value(right_node)
                ok = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b,
                      ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
                      ast.Lt: lambda a, b: a < b, ast.Gt: lambda a, b: a > b,
                      ast.LtE: lambda a, b: a <= b, ast.GtE: lambda a, b: a >= b}.get(type(op))
                if ok is None:
                    raise Unsupported("comparison %s" % type(op).__name__)
                if not ok(left, right):
                    return False
                left = right
            return True
        if kind is ast.IfExp:
            return self.value(node.body) if self.value(node.test) else self.value(node.orelse)
        if kind is ast.Subscript:
            target = self.value(node.value)
            if isinstance(node.slice, ast.Slice):
                s = node.slice
                return target[slice(*(self.value(x) if x is not None else None for x in (s.lower, s.upper, s.step)))]
            return target[self.value(node.slice)]
        if kind is ast.ListComp:
            out = []
            self.comprehension(node.generators, lambda: out.append(self.value(node.elt)))
            return out
        if kind is ast.DictComp:
            out = {}
            self.comprehension(node.generators, lambda: out.__setitem__(self.value(node.key), self.value(node.value)))
            return out
        if kind is ast.Attribute:
            if isinstance(node.value, ast.Name) and node.value.id == "native":
                return {"glob": self.glob, "package_name": lambda: self.package}.get(node.attr) or \
                    Recorder("native." + node.attr, "native")
            target = self.value(node.value)
            if isinstance(target, str) and node.attr in (
                    "split", "rsplit", "format", "replace", "removesuffix", "removeprefix", "startswith",
                    "endswith", "join", "upper", "lower", "strip", "rstrip", "lstrip", "capitalize", "partition",
                    "rpartition", "find", "count", "title"):
                return getattr(target, node.attr)
            if isinstance(target, dict) and node.attr in ("get", "items", "keys", "values"):
                method = getattr(target, node.attr)
                return (lambda *a: list(method(*a))) if node.attr != "get" else method
            if isinstance(target, list) and node.attr in ("index", "count"):
                return getattr(target, node.attr)
            raise Unsupported("attribute .%s at line %d" % (node.attr, node.lineno))
        if kind is ast.Call:
            if isinstance(node.func, ast.Name) and node.func.id == "load":
                origin = self.value(node.args[0])
                constants = bzl_constants(self.repo, origin)
                for arg in node.args[1:]:
                    symbol = self.value(arg)
                    self.scope[symbol] = constants.get(symbol, Recorder(symbol, origin))
                for keyword in node.keywords:
                    symbol = self.value(keyword.value)
                    self.scope[keyword.arg] = constants.get(symbol, Recorder(symbol, origin))
                return None
            func = self.value(node.func)
            args = []
            for a in node.args:
                if isinstance(a, ast.Starred):
                    args.extend(self.value(a.value))
                else:
                    args.append(self.value(a))
            kwargs = {}
            for k in node.keywords:
                if k.arg is None:
                    kwargs.update(self.value(k.value))
                else:
                    kwargs[k.arg] = self.value(k.value)
            if isinstance(func, Recorder):
                self.calls.append({"rule": func.name, "origin": func.origin, "args": args, "kwargs": kwargs,
                                   "line": node.lineno})
                # A rule gives None; a helper macro's result is unknown, so stand in a string for it.
                return None if func.origin == "builtin" or func.name.endswith("_test") else "<%s()>" % func.name
            if callable(func):
                return func(*args, **kwargs)
            raise Unsupported("call of %r" % (func,))
        if kind is ast.JoinedStr:
            raise Unsupported("f-string")
        raise Unsupported("expression %s at line %d" % (kind.__name__, getattr(node, "lineno", 0)))


_BZL = {}


def bzl_constants(repo, origin):
    """The top-level constants of a .bzl file (like PANICKED = 132), for the symbols that BUILD files load."""
    if origin in _BZL:
        return _BZL[origin]
    _BZL[origin] = {}
    parsed = normalize(origin, "") if origin.startswith("//") else None
    if not parsed:
        return _BZL[origin]
    path = os.path.join(repo, parsed[0], parsed[1])
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return _BZL[origin]
    evaluator = Evaluator(repo, parsed[0], set())
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], (ast.Name, ast.Tuple)):
            try:
                value = evaluator.value(node.value)
            except Exception:
                continue
            if isinstance(value, (int, str, bool, list, tuple, dict)):
                evaluator.assign(node.targets[0], value)
                names = [node.targets[0]] if isinstance(node.targets[0], ast.Name) else node.targets[0].elts
                for name in names:
                    if isinstance(name, ast.Name):
                        _BZL[origin][name.id] = evaluator.scope[name.id]
    return _BZL[origin]


def find_packages(repo):
    packages = []
    for top, dirs, files in os.walk(repo):
        rel = os.path.relpath(top, repo)
        dirs[:] = sorted(d for d in dirs if not (rel == "." and d in SKIP_DIRS) and d != ".git"
                         and not d.startswith("bazel-"))
        if "BUILD.bazel" in files:
            packages.append("" if rel == "." else rel)
    return packages


def normalize(label, package):
    """('pkg', 'name') for a label, or None for an external one."""
    if not isinstance(label, str):
        return None
    if label.startswith("@"):
        if label.startswith("@//"):
            label = label[1:]
        else:
            return None
    if label.startswith("//"):
        body = label[2:]
        if ":" in body:
            pkg, name = body.split(":", 1)
        else:
            pkg, name = body, body.split("/")[-1]
        return pkg, name
    if label.startswith(":"):
        return package, label[1:]
    return package, label


def read_lines(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return 0, 0
    return data.count(b"\n"), len(data)


# What a program's own source says it needs. Each is a regex over the text, with comments left in, so
# the flags are a guide for ordering, not a proof.
NEED_PATTERNS = [
    ("threads", r"\bthread::(spawn|scope|Builder)|\bspawn\s*\(|\bJoinHandle\b|\bMutex\b|\bCondvar\b|\bRwLock\b|\bmpsc\b|\bBarrier\b|\bKeyedMutex\b"),
    ("tls", r"\bthread_local!|#\[thread_local\]"),
    ("atomics", r"\bAtomic(U|I|Bool|Ptr)\w*|\bOrdering::(SeqCst|Acquire|Release|AcqRel|Relaxed)\b|\bfence\s*\("),
    ("fs", r"\bstd::fs\b|\bfs::|\bFile::|\bOpenOptions\b|\bread_dir\b|\bcreate_dir|\bremove_file\b|\bopenat2?\b|\brenameat\b|\bfsync\b|system_call\s*=\s*\"(open|openat|close|rename|unlink|mkdir|fstat|stat|lseek|getdents)"),
    ("net", r"\bTcpStream\b|\bTcpListener\b|\bUdpSocket\b|\bSocketAddr\b|\bsocket\b|\bsetsockopt\b|\bloopback\b|\bconnect\s*\(|\baccept4?\b"),
    ("async", r"\basync\s+(fn|move|\{)|\.await\b|\bFuture\b|\bPoll::"),
    ("floats", r"\bf32\b|\bf64\b|(?<![.\w])\d+\.\d+(e[+-]?\d+)?\b|\.sqrt\(|\bMaybeNan\b"),
    ("simd", r"\bsimd\b|\bSimd\b|\b[uif](8|16|32|64)x\d+\b|__m(128|256|512)|\b_mm(256)?_\w+|core::arch|std::arch"),
    ("asm", r"\basm!|\bglobal_asm!|\basm\s+fn\b|#\[naked\]"),
    ("ffi", r"extern\s+\"C\"|#\[link\b|\brattle_exports?\b|extern\s+\"Rust\""),
    ("raw_syscall", r"#\[system_call\b|\bsystem_call\s*="),
    ("linux", r"\bos::linux\b|\blinux::|\bepoll_\w+|\bfutex\b|\bprctl\b|\bsignalfd\b|\bclone3\b"),
    ("signals", r"\bSIG[A-Z]{2,}\b|\bsigaction\b|\bsignal::"),
    ("wide_int", r"\b[iu]128\b"),
    ("env", r"\benv::(args|var|vars)\b|\bargs\s*\(\s*\)|\benviron\b"),
    ("stdin", r"\bstdin\s*\(|\bread_line\b|\bio::stdin\b"),
]
NEED_REGEX = [(name, re.compile(pattern)) for name, pattern in NEED_PATTERNS]

RUNGS = [
    # id, milestone, title, what passing it proves
    ("m1.1", "M1", "core only, exit code", "Plain arithmetic, calls and control flow; status is main's u8."),
    ("m1.2", "M1", "core only, exit code, floats / atomics / u128",
     "The same, with FP, atomics (single thread) or 128-bit integers: the P3.6 hooks and FP lowering."),
    ("m1.3", "M1", "core only, raw write / raw system calls",
     "#[system_call] or an expected stdout without std: the raw-write path through the shim."),
    ("m1.4", "M1", "core + alloc family, no std", "A global allocator, Box/Vec over bump/heap/arena, but no std."),
    ("m2.1", "M2", "std through the shim, exit code only", "std's start-up and exit with no output."),
    ("m2.2", "M2", "std through the shim, stdout", "println!/write_all and formatting, one thread."),
    ("m2.3", "M2", "std, floats", "Float formatting and arithmetic under std."),
    ("m2.4", "M2", "std, arguments / environment / stdin", "argv, env and stdin through the shim."),
    ("m2.5", "M2", "std, files", "open/read/write/rename/stat through the shim's Linux personality."),
    ("m2.6", "M2", "threads and thread locals", "Spawn, join, Mutex, futex-style wait/wake (ulock), TLS."),
    ("m2.7", "M2", "async", "Futures, wakers and executors (usually threads too)."),
    ("m2.8", "M2", "net, signals, raw Linux calls", "Loopback sockets, signals, Linux-only raw calls: the shim's edges."),
    ("m2.9", "M2", "asm, SIMD, FFI, processor features",
     "x86 asm and intrinsics, C/Rust FFI, CPU features: these need porting, not only a backend."),
    ("m3.1", "M3", "the compiler's crates", "Programs built on compiler/ crates (printing_test and the like)."),
    ("m3.2", "M3", "not runnable by the ladder", "Foreign images (joined_test): listed for completeness."),
]
RUNG_INDEX = {r[0]: i for i, r in enumerate(RUNGS)}

# Programs that stage0 (reference/stage0, the ladder's compiler today) can't build or can't build right,
# though the compiler can: they need Rattle's runtime type tables. Each calls a generic function with a
# larger type every time (polymorphic recursion), or nests generic arguments past a limit that only the
# runtime enforces. stage0 compiles every instance before the program runs, so its survey of the items to
# compile never ends (bootstrap/assemble.sh stops it at a limit), or the program runs without the runtime's
# check. They stay in their rungs, not runnable, with this reason; the M1 ladder of run 50473600055 showed
# each (BUILD-TIMEOUT after 3600 s, or a wrong status).
POLYMORPHIC = ("calls a generic function with a larger type at each step (polymorphic recursion), which needs "
               "Rattle's runtime type tables; stage0 compiles each instance ahead of time, so its survey never ends")
STAGE0_CANNOT = {
    "tests/config:tables_fit": POLYMORPHIC,
    "tests/config:tables_overflow": POLYMORPHIC + "; it also needs table_space, which stage0 doesn't have",
    "compiler/backend/abi/tables/tests/deep_part:deep_part": POLYMORPHIC,
    "compiler/backend/abi/tables/tests/too_deep:too_deep": POLYMORPHIC,
    "compiler/backend/abi/tables/tests/too_nested:too_nested":
        "wants the runtime's abort (133) when generic arguments nest past twice the depth limit; stage0 has no "
        "runtime type tables and no such limit, so the program counts all 1000 levels and exits 232",
}


def choose_rung(entry):
    needs, crates = set(entry["needs"]), set(entry["crate_kinds"])
    if not entry["runnable"] and "stage0_cannot" not in entry:
        return "m3.2"
    if "compiler" in crates:
        return "m3.1"
    if needs & {"asm", "simd", "ffi", "processor"}:
        return "m2.9"
    if needs & {"net", "signals"} or ("linux" in needs and "raw_syscall" in needs):
        return "m2.8"
    if "async" in needs:
        return "m2.7"
    if needs & {"threads", "tls"}:
        return "m2.6"
    if "fs" in needs:
        return "m2.5"
    if needs & {"env", "stdin"}:
        return "m2.4"
    if "std" in crates:
        if "floats" in needs:
            return "m2.3"
        if entry["expect"]["output"] or entry["expect"].get("text"):
            return "m2.2"
        return "m2.1"
    if "alloc" in crates:
        return "m1.4"
    if entry["expect"]["output"] or "raw_syscall" in needs:
        return "m1.3"
    if needs & {"floats", "atomics", "wide_int"}:
        return "m1.2"
    return "m1.1"


class Catalog:
    def __init__(self, repo):
        self.repo = repo
        self.packages = find_packages(repo)
        self.package_set = set(self.packages)
        self.targets = {}      # (pkg, name) -> call
        self.programs = []     # (kind, pkg, call)
        self.unread = []

    def load_all(self):
        for package in self.packages:
            path = os.path.join(self.repo, package, "BUILD.bazel")
            try:
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read(), path)
            except (SyntaxError, UnicodeDecodeError) as error:
                self.unread.append({"package": package, "reason": "parse: %s" % error})
                continue
            evaluator = Evaluator(self.repo, package, self.package_set)
            try:
                evaluator.run(tree)
            except Exception as error:  # Unsupported, or a type error in an expression
                self.unread.append({"package": package, "reason": "%s: %s" % (type(error).__name__, error)})
                # Keep what was recorded before the failure.
            for call in evaluator.calls:
                name = call["kwargs"].get("name")
                if isinstance(name, str):
                    self.targets[(package, name)] = call
                kind = PROGRAM_RULES.get((call["rule"], call["origin"]))
                if kind:
                    self.programs.append((kind, package, call))

    def root_of(self, package, kwargs, stem):
        if "root" in kwargs and isinstance(kwargs["root"], str):
            root = kwargs["root"]
            parsed = normalize(root, package) if root.startswith(("//", ":")) else None
            return "/".join(x for x in parsed if x) if parsed else os.path.normpath(os.path.join(package, root))
        for ext in (".rs", ".rt"):
            candidate = os.path.join(package, stem + ext)
            if os.path.exists(os.path.join(self.repo, candidate)):
                return candidate
        return os.path.join(package, stem + ".rt")

    def sources_of(self, package, kwargs):
        srcs = kwargs.get("srcs")
        if srcs is None:
            srcs = Evaluator(self.repo, package, self.package_set).glob(["src/**"])
        files = []
        for src in srcs:
            if not isinstance(src, str):
                continue
            if src.startswith(("//", ":")):
                parsed = normalize(src, package)
                if not parsed:
                    continue
                path = os.path.join(parsed[0], parsed[1])
            else:
                path = os.path.join(package, src)
            if os.path.isfile(os.path.join(self.repo, path)):
                files.append(os.path.normpath(path))
        return files

    def crate_info(self, key, seen):
        """A dependency's crate: (name, root, deps as keys), or None if it isn't a Rattle crate here."""
        call = self.targets.get(key)
        if not call or call["rule"] not in LIBRARY_RULES:
            return None
        kwargs = call["kwargs"]
        deps = [normalize(d, key[0]) for d in kwargs.get("deps", []) if isinstance(d, str)]
        deps = [d for d in deps if d]
        uses_core = kwargs.get("uses_core", True) and key != ("library/core", "core")
        if uses_core and ("library/core", "core") not in deps:
            deps = [("library/core", "core")] + deps
        root = self.root_of(key[0], kwargs, "src/lib" if call["rule"] != "rattle_binary" else "src/main")
        return {"name": key[1], "root": root, "deps": deps, "package": key[0],
                "proved": kwargs.get("proved", True)}

    def closure(self, direct):
        """The crates below a program's, in link order (each after those it uses), and what didn't resolve."""
        order, done, missing = [], set(), []
        def visit(key, stack):
            if key in done:
                return
            if key in stack:
                missing.append("cycle at //%s:%s" % key)
                return
            info = self.crate_info(key, done)
            if info is None:
                call = self.targets.get(key)
                missing.append("//%s:%s" % key + (" (made by %s, not a source crate)" % call["rule"] if call else " (not found)"))
                done.add(key)
                return
            for dep in info["deps"]:
                visit(dep, stack | {key})
            done.add(key)
            order.append(info)
        for key in direct:
            visit(key, frozenset())
        return order, missing


def crate_kind(info):
    package = info["package"]
    if "/tests" in "/" + package or package.startswith(("tests/", "examples/", "reference/")):
        return "local"
    if package.startswith("compiler/") or package.startswith("bootstrap/"):
        return "compiler"
    if package == "library/std":
        return "std"
    if package == "library/core":
        return "core"
    if package.startswith("library/") and package.split("/")[1] in ALLOC_FAMILY:
        return "alloc"
    if package.startswith("third_party/"):
        return "third_party"
    if package.startswith("library/"):
        return "library"
    return "local"


def needs_of(repo, files):
    found = set()
    for path in files:
        if not path.endswith((".rt", ".rs")):
            continue
        try:
            with open(os.path.join(repo, path), encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        # Drop line comments, so that a doc comment doesn't count as a use.
        text = re.sub(r"//[^\n]*", "", text)
        for name, regex in NEED_REGEX:
            if name not in found and regex.search(text):
                found.add(name)
    return found


def sources_under(repo, folder):
    """The .rt and .rs files below FOLDER, as stage0.sh's `find` sees them (it doesn't stop at packages)."""
    found = set()
    for top, dirs, files in os.walk(os.path.join(repo, folder)):
        rel = os.path.relpath(top, os.path.join(repo, folder))
        for name in files:
            if name.endswith((".rt", ".rs")):
                found.add(name if rel == "." else rel + "/" + name)
    return found


def stage0_staging(repo, root, own):
    """stage0.sh reads every .rt file below the root's folder, and no .rs file. When that isn't the program's
    sources, they have to be copied to a folder of their own, a .rs one as .rt with #![dialect(Rust)] (which is
    what a .rs file means). Gives (stage, new root, reasons), or None if the sources can stay where they are."""
    folder = os.path.dirname(root)
    mine = {os.path.relpath(f, folder): f for f in own
            if f.endswith((".rt", ".rs")) and (folder == "" or f.startswith(folder + "/"))}
    others = sorted(p for p in sources_under(repo, folder) if p.endswith(".rt") and p not in mine)
    has_rs = any(p.endswith(".rs") for p in mine)
    if not others and not has_rs:
        return None
    stage = []
    for rel, path in sorted(mine.items()):
        item = {"from": path, "to": rel[:-3] + ".rt" if rel.endswith(".rs") else rel}
        if rel.endswith(".rs"):
            item["dialect"] = "Rust"
        stage.append(item)
    reasons = []
    if others:
        reasons.append("%d other .rt files below its root's folder, which stage0 would read too" % len(others))
    if has_rs:
        reasons.append(".rs files, which stage0 doesn't read: copied as .rt with #![dialect(Rust)]")
    rel_root = os.path.relpath(root, folder)
    new_root = "@STAGED@/" + (rel_root[:-3] + ".rt" if rel_root.endswith(".rs") else rel_root)
    return stage, new_root, reasons


def label(key):
    return "//%s:%s" % key


def remember(table, crates):
    """Puts each crate in the shared table, and gives their labels in link order."""
    for info in crates:
        table.setdefault(label((info["package"], info["name"])), {
            "name": info["name"], "root": info["root"], "deps": [d[1] for d in info["deps"]],
            "kind": crate_kind(info), "proved": bool(info["proved"])})
    return [label((info["package"], info["name"])) for info in crates]


def build(repo):
    catalog = Catalog(repo)
    catalog.load_all()
    entries = []
    table = {}

    for kind, package, call in catalog.programs:
        kwargs = call["kwargs"]
        name = kwargs.get("name")
        if kind == "joined_test":
            crate_key = normalize(kwargs.get("crate", ""), package)
            crate_call = catalog.targets.get(crate_key, {"kwargs": {}})
            program_kwargs = crate_call["kwargs"]
            # The crate's sources are in its own package.
            source_package = crate_key[0] if crate_key else package
        else:
            program_kwargs, source_package = kwargs, package
        deps = [normalize(d, source_package) for d in program_kwargs.get("deps", []) if isinstance(d, str)]
        deps = [d for d in deps if d]
        direct = ([("library/core", "core")] if ("library/core", "core") not in deps else []) + deps
        crates, missing = catalog.closure(direct)
        root = catalog.root_of(source_package, program_kwargs, "src/main" if kind != "joined_test" else "src/lib")
        own = catalog.sources_of(source_package, program_kwargs)
        if root not in own and os.path.isfile(os.path.join(repo, root)):
            own = [root] + own
        local_crates = [c for c in crates if crate_kind(c) == "local"]
        local_files = []
        for info in local_crates:
            local_files += catalog.sources_of(info["package"], catalog.targets[(info["package"], info["name"])]["kwargs"])
        lines = bytes_ = 0
        for path in own:
            l, b = read_lines(os.path.join(repo, path))
            lines, bytes_ = lines + l, bytes_ + b
        local_lines = sum(read_lines(os.path.join(repo, p))[0] for p in local_files)

        needs = needs_of(repo, own + local_files)
        if program_kwargs.get("cc_deps") is not None or program_kwargs.get("rust_deps") is not None or kind == "joined_test":
            needs.add("ffi")
        if kwargs.get("loopback"):
            needs.add("net")
        if program_kwargs.get("processor"):
            needs.add("processor")
        if kwargs.get("signal"):
            needs.add("signals")
        if kwargs.get("input"):
            needs.add("stdin")
        if kwargs.get("arguments") or kwargs.get("variables"):
            needs.add("env")
        if package.startswith("tests/programs/linux"):
            needs.add("linux")
        status = kwargs.get("status", 0)
        if status in (PANICKED, OVERFLOWED):
            needs.add("panics")
        kinds = sorted({crate_kind(c) for c in crates})

        if kind == "printing_test":
            output = package + "/stdout" if os.path.exists(os.path.join(repo, package, "stdout")) else None
            arguments = kwargs.get("arguments", [])
            in_source = bool(kwargs.get("in_source"))
            runs = []
            if in_source:
                # compiler/test-harness/compare.sh: each runs/NAME.stdout is what the executable NAME, which
                # the program writes into its scratch folder, has to print; NAME.stdin and NAME.status beside it.
                folder = os.path.join(repo, package, "runs")
                for file in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                    if file.endswith(".stdout"):
                        stem = os.path.join(package, "runs", file[:-len(".stdout")])
                        wanted = 0
                        if os.path.isfile(os.path.join(repo, stem + ".status")):
                            with open(os.path.join(repo, stem + ".status")) as f:
                                wanted = int(f.read().strip() or 0)
                        runs.append({"name": file[:-len(".stdout")], "stdout": stem + ".stdout",
                                     "stdin": stem + ".stdin" if os.path.isfile(os.path.join(repo, stem + ".stdin")) else None,
                                     "status": wanted if wanted >= 0 else 128 - wanted})
            expect = {"status": 0, "output": output, "input": None, "arguments": arguments,
                      # With in_source it runs in its package's folder, and its scratch folder comes first.
                      "argument_is_scratch": in_source, "variables": {}, "ulimits": [], "signal": None,
                      "in_source": in_source, "runs": runs}
        else:
            output = kwargs.get("output")
            expect = {
                "status": status,
                "output": os.path.normpath(os.path.join(package, output)) if isinstance(output, str) else None,
                "input": os.path.normpath(os.path.join(package, kwargs["input"])) if isinstance(kwargs.get("input"), str) else None,
                "arguments": kwargs.get("arguments", []),
                # tests/defs.bzl gives a program with no arguments its scratch folder ($TEST_TMPDIR).
                "argument_is_scratch": not kwargs.get("arguments"),
                "variables": kwargs.get("variables", {}),
                "ulimits": kwargs.get("ulimits", ["-s 8192"]),
                "signal": kwargs.get("signal"),
            }
        runnable = kind != "joined_test"
        crate_name = re.sub(r"\W", "_", name or "app")
        if crate_name[:1].isdigit():
            crate_name = "_" + crate_name
        entry = {
            "id": "%s:%s" % (package, name),
            "kind": kind,
            "package": package,
            "name": name,
            "root": root,
            "build_file": os.path.join(package, "BUILD.bazel"),
            "line": call["line"],
            "proved": bool(program_kwargs.get("proved", True)),
            "deps": ["//%s:%s" % d for d in deps],
            "crate_kinds": kinds,
            "needs": sorted(needs),
            "expect": expect,
            "size": {"files": len(own), "lines": lines, "bytes": bytes_, "local_crate_lines": local_lines,
                     "crates": len(crates) + 1},
            "flags": {k: program_kwargs[k] for k in ("const_eval", "interpret", "optimize_too", "loopback", "processor",
                                                     "o3", "baseline", "stack_size", "foreign_stack", "cc_deps",
                                                     "rust_deps")
                      if k in program_kwargs and program_kwargs[k] not in (None, [], False)},
            "runnable": runnable,
            "crates": remember(table, crates),
            "app": {"name": crate_name, "root": root, "deps": [d[1] for d in direct]},
            "stage": [],
        }
        staging = stage0_staging(repo, root, own)
        if staging:
            entry["stage"], entry["app"]["root"], entry["staged_because"] = staging
        if missing:
            entry["unresolved"] = missing
        if not runnable:
            entry["why_not_runnable"] = "needs a foreign image, which a C or Rust toolchain links"
        if "table_space" in program_kwargs:
            entry["flags"]["table_space"] = program_kwargs["table_space"]
        if entry["id"] in STAGE0_CANNOT:
            entry["runnable"] = False
            entry["stage0_cannot"] = STAGE0_CANNOT[entry["id"]]
            entry["why_not_runnable"] = "stage0 can't build it: " + STAGE0_CANNOT[entry["id"]]
        entries.append(entry)

    unknown = set(STAGE0_CANNOT) - {e["id"] for e in entries}
    if unknown:
        raise SystemExit("catalog.py: STAGE0_CANNOT names programs that aren't there: %s" % ", ".join(sorted(unknown)))

    entries += reference_cases(repo, catalog, table)

    for entry in entries:
        entry["rung"] = choose_rung(entry)
    # In a rung, programs that end normally come before those that must die of a panic (SIGILL or SIGTRAP).
    entries.sort(key=lambda e: (RUNG_INDEX[e["rung"]], "panics" in e["needs"],
                                e["size"]["lines"] + e["size"]["local_crate_lines"],
                                e["size"]["crates"], e["id"]))
    for index, entry in enumerate(entries, 1):
        entry["order"] = index

    counts = {}
    for entry in entries:
        counts[entry["rung"]] = counts.get(entry["rung"], 0) + 1
    return {
        "about": "Test programs with expected results, ordered as a ladder for the arm64 macOS port. "
                 "Written by tools/arm64-ladder/catalog.py; run them with tools/arm64-ladder/run.sh.",
        "fields": {
            "root": "the crate root, relative to the repository",
            "crates": "the labels of the crates below the program's, in link order; the top-level crates table has each one's "
                      "name, root and the names of the crates it uses. With app, these are stage0.sh's CRATES lines "
                      "(run.sh writes them, with absolute roots). @STAGED@ is the folder that run.sh copies `stage` into.",
            "needs": "what the program's own source (and its non-library crates) uses, by regex: a guide, not a proof",
            "crate_kinds": "core / alloc (alloc, bump, heap, global, arena, access, os) / std / library / local / compiler",
            "expect.status": "the exit status, as a shell reports it (128 + signal; 132 = SIGILL panic, 133 = SIGTRAP overflow)",
            "expect.output": "the file that stdout has to equal byte for byte; null means stdout has to be empty",
            "expect.text": "reference cases only: stdout then 'returns N', compared without whitespace",
            "expect.argument_is_scratch": "with no arguments, tests/defs.bzl passes a scratch folder as the one argument",
            "stage": "files that run.sh copies into the program's staged/ folder (`dialect`: prepend #![dialect(Rust)]), "
                     "when stage0 can't read the sources in place; staged_because says why",
            "proved": "the build's `proved` attribute (the port builds everything --unproved)",
            "stage0_cannot": "why stage0 can't build the program (right), though the compiler can; such a program stays in "
                             "its rung but isn't runnable, so run.sh skips it with why_not_runnable",
        },
        "rungs": [{"id": r[0], "milestone": r[1], "title": r[2], "proves": r[3], "count": counts.get(r[0], 0)}
                  for r in RUNGS],
        "suites_not_listed": suites(repo),
        "unread_build_files": catalog.unread,
        "crates": dict(sorted(table.items())),
        "programs": entries,
    }


def reference_cases(repo, catalog, table):
    """reference/tests/programs/*/*.rt: each is a std program whose //= lines say what it prints and returns."""
    out = []
    base = os.path.join(repo, "reference/tests/programs")
    if not os.path.isdir(base):
        return out
    std_crates, _ = catalog.closure([("library/core", "core"), ("library/std", "std")])
    labels = remember(table, std_crates)
    # reference/tests/run.sh adds this crate of declarations, on std, and the cases use os, std and it.
    table["//reference/tests/helpers:declared"] = {"name": "declared", "root": "reference/tests/helpers/declared/lib.rt",
                                                   "deps": ["std"], "kind": "local", "proved": False}
    labels = labels + ["//reference/tests/helpers:declared"]
    for folder in sorted(os.listdir(base)):
        for file in sorted(os.listdir(os.path.join(base, folder))):
            if not file.endswith(".rt"):
                continue
            rel = "reference/tests/programs/%s/%s" % (folder, file)
            with open(os.path.join(repo, rel), encoding="utf-8") as f:
                text = f.read()
            expected = " ".join(m.group(1) for m in re.finditer(r"^//= ?(.*)$", text, re.M))
            match = re.search(r"returns\s+(\d+)\s*$", expected)
            status = int(match.group(1)) if match else 0
            helpers = re.findall(r"^mod (\w+);", text, re.M)
            stage = [{"from": "reference/tests/helpers/%s.rt" % h, "to": "%s.rt" % h} for h in helpers]
            needs = needs_of(repo, [rel] + [s["from"] for s in stage])
            if status in (PANICKED, OVERFLOWED):
                needs.add("panics")
            size_lines, size_bytes = read_lines(os.path.join(repo, rel))
            crate = re.sub(r"\W", "_", "case_%s_%s" % (folder, file[:-3]))
            out.append({
                "id": "%s" % rel,
                "kind": "reference_case",
                "package": "reference/tests/programs/" + folder,
                "name": file[:-3],
                "root": rel,
                "build_file": "reference/tests/run.sh",
                "line": 0,
                "proved": False,
                "deps": ["//library/std", "reference/tests/helpers/declared"],
                "crate_kinds": ["alloc", "core", "local", "std"],
                "needs": sorted(needs),
                "expect": {"status": status, "output": None, "text": expected, "compare": "no_whitespace",
                           "input": None, "arguments": [], "argument_is_scratch": False, "variables": {},
                           "ulimits": [], "signal": None},
                "size": {"files": 1 + len(stage), "lines": size_lines, "bytes": size_bytes,
                         "local_crate_lines": sum(read_lines(os.path.join(repo, s["from"]))[0] for s in stage),
                         "crates": len(labels) + 1},
                "flags": {},
                "runnable": True,
                "crates": labels,
                # The root is staged (copied with its helpers beside it), so the app names the copy.
                "app": {"name": crate, "root": "@STAGED@/" + file, "deps": ["os", "std", "declared"]},
                "stage": [{"from": rel, "to": file}] + stage,
            })
    return out


def suites(repo):
    """Test programs that aren't standalone programs with an expected result, so the ladder only names them."""
    listed = [
        ("compiler/backend/codegen/baseline/tests/programs", "MIR programs built in code, with the results they must give; "
         "run by the baseline generator's own tests, so they need the compiler (M3)."),
        ("compiler/driver/tests/programs", "the programs of tests/programs and samples/ through the front end; no run."),
        ("compiler/driver/tests/programs/samples", "host, collections, calculator, ledger, pipeline, routes, workers, blank: "
         "front-end samples with no expected output."),
        ("compiler/driver/tests/collisions/programs", "single files for a test of name collisions; no run."),
        ("compiler/backend/passes/quick-specialize/tests/programs", "a library of programs for the specializer's tests."),
        ("reference/tests/verdicts", "the reference's verdicts, checked with antt nf; no run."),
        ("tests/programs/variants.sh", "proof variants: each must fail its proof for its own reason; no run."),
        ("third_party/*/tests/first_programs and the like", "copies under third_party with no BUILD rules of their own here."),
    ]
    return [{"path": p, "what": w, "exists": os.path.exists(os.path.join(repo, p.split(" ")[0]))} for p, w in listed]


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--repo", default=os.path.normpath(os.path.join(here, "../..")))
    parser.add_argument("--output", default=os.path.join(here, "catalog.json"))
    options = parser.parse_args()
    result = build(options.repo)
    with open(options.output + ".tmp", "w", encoding="utf-8") as f:
        # One line for each crate and each program, so that grep and diff work on it.
        f.write("{\n")
        keys = list(result)
        for i, key in enumerate(keys):
            f.write(" %s: " % json.dumps(key))
            value = result[key]
            if key in ("crates", "programs"):
                items = list(value.items()) if isinstance(value, dict) else list(enumerate(value))
                f.write("{\n" if isinstance(value, dict) else "[\n")
                for j, (k, item) in enumerate(items):
                    prefix = "  %s: " % json.dumps(k) if isinstance(value, dict) else "  "
                    f.write(prefix + json.dumps(item, ensure_ascii=False, separators=(",", ":")))
                    f.write(",\n" if j + 1 < len(items) else "\n")
                f.write(" }" if isinstance(value, dict) else " ]")
            else:
                f.write(json.dumps(value, indent=1, ensure_ascii=False).replace("\n", "\n "))
            f.write(",\n" if i + 1 < len(keys) else "\n")
        f.write("}\n")
    os.replace(options.output + ".tmp", options.output)
    programs = result["programs"]
    print("%d programs, %d unread BUILD files" % (len(programs), len(result["unread_build_files"])), file=sys.stderr)
    for rung in result["rungs"]:
        print("  %-5s %-3s %4d  %s" % (rung["id"], rung["milestone"], rung["count"], rung["title"]), file=sys.stderr)


if __name__ == "__main__":
    main()
