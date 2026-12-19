"""D2: a task = a concept crate with `todo!()` stubs + the list of functions to fill + the spec and tools.

A task directory holds `task.json`:

    {"crate": "kvmap",                          # crate name (eval, check, test binary)
     "concept": "PATH/kvmap",                   # a crate folder: src/*.rt with `{ todo!() }` stubs
     "functions": "functions.json",             # [{"name": "KvMap::insert", "fn": "insert",
                                                #   "file": "src/lib.rt", "impl": "KvMap"}, ...]
     "spec": "PATH/TASK.md", "crib": "PATH/crib.md",
     "check": "PATH/check.sh", "eval": "PATH/eval.sh", "skeleton": "PATH/skeleton"}

Relative paths are relative to the task directory. `file` defaults to src/lib.rt; `impl`, if given,
is the type whose `impl` block holds the function (to tell apart two `fn new(`); by default a name
`T::f` means impl `T`.
"""

import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
STUB = re.compile(r"\{[ \t]*\n\s*todo!\(\)\s*\n[ \t]*\}")  # `{` (own line or the signature's), todo!(), `}`
NEXT_FN = re.compile(r"^\s*(pub(\([a-z]+\))? )?(const )?fn \w+", re.M)


class Task:
    def __init__(self, tdir):
        self.dir = pathlib.Path(tdir).resolve()
        j = json.loads((self.dir / "task.json").read_text())
        p = lambda k: (self.dir / j[k]).resolve() if j.get(k) else None
        self.crate = j["crate"]
        self.concept_dir = p("concept")
        self.spec, self.crib = p("spec"), p("crib")
        self.check, self.eval, self.skeleton = p("check"), p("eval"), p("skeleton")
        fl = json.loads((self.dir / j.get("functions", "functions.json")).read_text())
        self.funcs = []
        for f in fl:
            f = dict(f)
            f.setdefault("file", "src/lib.rt")
            if "impl" not in f and "::" in f["name"]:
                f["impl"] = f["name"].split("::")[0]
            f.setdefault("fn", f["name"].split("::")[-1])
            self.funcs.append(f)
        self.names = [f["name"] for f in self.funcs]
        self.by_name = {f["name"]: f for f in self.funcs}
        # the concept's files, relative to the crate folder (src/...)
        self.files = {str(q.relative_to(self.concept_dir)): q.read_text()
                      for q in sorted((self.concept_dir / "src").rglob("*.rt"))}
        for n in self.names:  # every stub must be found
            self.stub_span(self.files[self.by_name[n]["file"]], n)

    # ------------------------------------------------------------------------------------ splicing
    def stub_span(self, src, name):
        """(start, end, indent) of the `{ todo!() }` of function `name` in the text of its file."""
        f = self.by_name[name]
        pos = 0
        if f.get("impl"):
            m = re.search(r"^\s*impl(<[^>]*>)?\s+(\w+\s+for\s+)?" + re.escape(f["impl"]) + r"\b", src, re.M)
            if not m:
                raise KeyError(name + ": no impl " + f["impl"])
            pos = m.end()
        m = re.compile(r"^( *)(pub(\([a-z]+\))? )?(const )?fn " + re.escape(f["fn"]) + r"\b", re.M).search(src, pos)
        if not m:
            raise KeyError(name)
        indent = m.group(1)
        s = STUB.search(src, m.end())
        nxt = NEXT_FN.search(src, m.end())
        if not s or (nxt and nxt.start() < s.start()):
            raise KeyError(name + " (no todo stub)")
        return s.start(), s.end(), indent

    def splice(self, bodies):
        """{name: block} -> {file: text}: the concept with those stubs replaced (all files)."""
        out = dict(self.files)
        per_file = {}
        for name, block in bodies.items():
            if block is not None:
                per_file.setdefault(self.by_name[name]["file"], []).append((name, block))
        for file, items in per_file.items():
            src = out[file]
            spans = []
            for name, block in items:
                a, b, ind = self.stub_span(src, name)
                ls = block.split("\n")
                spans.append((a, b, "\n".join([ls[0]] + [(ind + l) if l.strip() else "" for l in ls[1:]])))
            for a, b, text in sorted(spans, reverse=True):
                src = src[:a] + text + src[b:]
            out[file] = src
        return out

    def write_crate(self, d, bodies):
        d = pathlib.Path(d)
        for file, text in self.splice(bodies).items():
            (d / file).parent.mkdir(parents=True, exist_ok=True)
            (d / file).write_text(text)
        if self.skeleton and (self.skeleton / "BUILD.bazel").exists():
            (d / "BUILD.bazel").write_text((self.skeleton / "BUILD.bazel").read_text())

    def module_path(self, file):
        """src/lib.rt -> '', src/a.rt -> 'a::', src/a/b.rt -> 'a::b::' (src/a/mod.rt -> 'a::')."""
        parts = pathlib.PurePosixPath(file).with_suffix("").parts[1:]
        if parts and parts[-1] in ("lib", "main", "mod"):
            parts = parts[:-1]
        return "".join(p + "::" for p in parts)


def default_task():
    return Task(HERE / "tasks/kvmap")


def scan(concept_dir):
    """functions.json entries for every `{ todo!() }` stub of a concept crate: the function's name
    (`Type::fn` inside `impl Type`), its file, and its impl. For a task without a functions.json."""
    concept_dir = pathlib.Path(concept_dir)
    out = []
    for q in sorted((concept_dir / "src").rglob("*.rt")):
        src = q.read_text()
        impl = None
        for m in re.finditer(r"^( *)impl(<[^>]*>)?\s+(\w+\s+for\s+)?(\w+)|^( *)(pub(\([a-z]+\))? )?(const )?fn (\w+)", src, re.M):
            if m.group(4) is not None:
                impl = m.group(4) if not m.group(1) else impl
                continue
            ind, fn = m.group(5), m.group(9)
            stub = STUB.search(src, m.end())
            nxt = NEXT_FN.search(src, m.end())
            if not stub or (nxt and nxt.start() < stub.start()):
                continue
            inside = impl if ind else None
            out.append({"name": f"{inside}::{fn}" if inside else fn, "fn": fn,
                        "file": str(q.relative_to(concept_dir)), **({"impl": inside} if inside else {})})
    return out


if __name__ == "__main__":
    import sys
    print(json.dumps(scan(sys.argv[1]), indent=1))
