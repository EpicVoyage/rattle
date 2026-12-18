# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""Shared helpers for the arm64 port planner: lexing Rattle (.rt) sources, the graph file, SCCs.

Python 3 standard library only. Nothing here writes outside tools/arm64-port/graph/.
"""

import hashlib
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))  # .../rattle/rattle
TOP = os.path.dirname(REPO)  # .../rattle (git work tree root)
GRAPH = os.path.join(HERE, "graph.json")
STATUS = os.path.join(HERE, "status.json")


def sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8", "surrogateescape")
    return hashlib.sha256(data).hexdigest()[:16]


def read_text(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "surrogateescape")


def rel(path):
    return os.path.relpath(path, REPO)


def git(*args):
    """Read-only git queries (log, diff --name-only, show). Never changes git state."""
    out = subprocess.run(["git", "-C", TOP] + list(args), capture_output=True, text=True)
    return out.stdout


# ---------------------------------------------------------------------------------------------
# Lexing. Both cleaned texts keep every offset and newline of the source, so a match in one is a
# match at the same place in the original.


def clean_rt(src):
    """Returns (code, blank): `code` has comments blanked; `blank` also blanks the insides of string
    and char literals. Lifetimes ('a) are kept."""
    n = len(src)
    code = list(src)
    blank = list(src)
    i = 0

    def wipe(a, b, also_code):
        for k in range(a, b):
            if src[k] != "\n":
                blank[k] = " "
                if also_code:
                    code[k] = " "

    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            wipe(i, j, True)
            i = j
        elif c == "/" and i + 1 < n and src[i + 1] == "*":
            depth, j = 1, i + 2
            while j < n and depth:
                if src.startswith("/*", j):
                    depth, j = depth + 1, j + 2
                elif src.startswith("*/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            wipe(i, j, True)
            i = j
        elif c == "r" and i + 1 < n and src[i + 1] in '#"' and (i == 0 or not (src[i - 1].isalnum() or src[i - 1] == "_")):
            m = re.match(r'r(#*)"', src[i:])
            if not m:
                i += 1
                continue
            end = '"' + m.group(1)
            j = src.find(end, i + len(m.group(0)))
            j = n if j < 0 else j + len(end)
            wipe(i + len(m.group(0)), max(i + len(m.group(0)), j - len(end)), False)
            i = j
        elif c == '"':
            j = i + 1
            while j < n and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            wipe(i + 1, min(j, n), False)
            i = j + 1
        elif c == "'":
            m = re.match(r"'(\\u\{[0-9a-fA-F]+\}|\\x[0-9a-fA-F]{2}|\\.|[^\\'\n])'", src[i:])
            if m:
                wipe(i + 1, i + len(m.group(0)) - 1, False)
                i += len(m.group(0))
            else:
                i += 1  # a lifetime
        else:
            i += 1
    return "".join(code), "".join(blank)


def clean_antt(src):
    """AnTT comments are `--` to the end of the line."""
    out = []
    for line in src.split("\n"):
        k = line.find("--")
        out.append(line if k < 0 else line[:k] + " " * (len(line) - k))
    return "\n".join(out)


def match_brace(text, open_at):
    """Offset just after the brace that closes the one at `open_at` (text must be blanked)."""
    depth = 0
    pairs = {"{": 1, "}": -1}
    for k in range(open_at, len(text)):
        d = pairs.get(text[k])
        if d:
            depth += d
            if depth == 0:
                return k + 1
    return len(text)


def line_starts(text):
    starts = [0]
    for m in re.finditer("\n", text):
        starts.append(m.end())
    return starts


def line_of(starts, offset):
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


# ---------------------------------------------------------------------------------------------
# Use trees: `use a::{b, c::d as e, f::*};` into flat (segments, alias, is_glob).


def expand_use(tree):
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|::|\{|\}|,|\*", tree)
    out = []

    def parse(pos, prefix):
        # one use tree starting at tokens[pos]; returns the next position
        segs = list(prefix)
        while pos < len(tokens):
            t = tokens[pos]
            if t == "::":
                pos += 1
            elif t == "{":
                pos += 1
                while pos < len(tokens) and tokens[pos] != "}":
                    if tokens[pos] == ",":
                        pos += 1
                        continue
                    pos = parse(pos, segs)
                return pos + 1
            elif t == "*":
                out.append((segs, None, True))
                return pos + 1
            elif t in (",", "}"):
                break
            elif t == "as":
                alias = tokens[pos + 1] if pos + 1 < len(tokens) else None
                out.append((segs, alias, False))
                return pos + 2
            else:
                segs = segs + [t]
                pos += 1
                if pos >= len(tokens) or tokens[pos] in (",", "}"):
                    out.append((segs, None, False))
                    return pos
        if segs != list(prefix):
            out.append((segs, None, False))
        return pos

    pos = 0
    while pos < len(tokens):
        if tokens[pos] == ",":
            pos += 1
            continue
        pos = parse(pos, [])
    # `self` inside braces names the prefix itself
    fixed = []
    for segs, alias, glob in out:
        if segs and segs[-1] == "self" and len(segs) > 1:
            segs = segs[:-1]
        fixed.append((segs, alias, glob))
    return fixed


# ---------------------------------------------------------------------------------------------
# Graph algorithms.


def tarjan(nodes, succ):
    """Strongly connected components, iterative. succ(n) -> iterable. Returns a list of lists, in
    reverse topological order (a component comes after all it depends on... i.e. sinks first)."""
    index = {}
    low = {}
    on = set()
    stack = []
    comps = []
    counter = [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(succ(root)))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter[0]
                    counter[0] += 1
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(succ(w))))
                    advanced = True
                    break
                elif w in on:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                u = work[-1][0]
                low[u] = min(low[u], low[v])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                comps.append(comp)
    return comps


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def save_json(path, data, compact=False):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        if compact:
            json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
        else:
            json.dump(data, f, indent=1, sort_keys=False, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


class Graph:
    """graph.json in memory: nodes by id, edges with adjacency in both directions."""

    def __init__(self, data):
        self.data = data
        self.nodes = data["nodes"]
        self.edges = data["edges"]
        self.out = {}
        self.inc = {}
        for e in self.edges:
            self.out.setdefault(e["from"], []).append(e)
            self.inc.setdefault(e["to"], []).append(e)

    @classmethod
    def load(cls, path=GRAPH):
        return cls(load_json(path))

    def deps(self, n, kinds=None):
        return [e["to"] for e in self.out.get(n, []) if kinds is None or e["kind"] in kinds]

    def users(self, n, kinds=None):
        return [e["from"] for e in self.inc.get(n, []) if kinds is None or e["kind"] in kinds]


DEPENDS = {"depends", "uses", "calls", "calls-exact", "refs", "imports", "path-ref", "plan-dep", "code-dep"}
