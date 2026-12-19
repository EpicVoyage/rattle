"""make-functions-json.py: writes concept/functions.json from concept/src/*.rt: one entry per function with a stub
body, its module, its signature, and depends_on, resolved from the `Calls:` line of its doc comment."""
import json, os, re, sys
here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, "concept", "src")
funcs = []
types = {}
for f in sorted(os.listdir(src)):
    mod = f[:-3]
    lines = open(os.path.join(src, f)).read().split("\n")
    impl = None
    doc = []
    for n, line in enumerate(lines, 1):
        m = re.match(r"\s*(?:pub(?:\(crate\))? )?(?:struct|enum) (\w+)", line)
        if m:
            types[m.group(1)] = mod
        m = re.match(r"impl (\w+) \{", line)
        if m:
            impl = m.group(1)
        if line == "}":
            impl = None
        if line.strip().startswith("///"):
            doc.append(line.strip()[3:].strip())
            continue
        m = re.match(r"\s*((?:pub(?:\(crate\))? )?fn (\w+)(?:<[^>]*>)?\(.*)\{$", line)
        if m:
            text = " ".join(doc)
            calls = re.search(r"Calls: (.*)$", text)
            if not calls:
                sys.exit("%s:%d: %s has no Calls: line" % (f, n, m.group(2)))
            c = calls.group(1).strip()
            deps = [] if c == "-" else [x.strip() for x in c.split(",") if x.strip()]
            name = (impl + "::" if impl else "") + m.group(2)
            funcs.append({"id": mod + "::" + name, "name": name, "module": mod, "file": "src/" + f, "line": n,
                          "public": m.group(1).startswith("pub fn"), "signature": m.group(1).strip(),
                          "doc": text[:calls.start()].strip(), "calls": deps})
        doc = [] if not line.strip().startswith("#[") else doc
ids = {x["id"] for x in funcs}
for x in funcs:
    out = []
    for d in x["calls"]:
        d = d.replace("crate::", "")
        parts = d.split("::")
        if len(parts) == 3:                      # module::Type::fn is not used; module::fn
            cand = d
        elif len(parts) == 2 and parts[0] in types:
            cand = types[parts[0]] + "::" + d
        elif len(parts) == 2:
            cand = d
        else:
            same = x["module"] + "::" + d
            cand = same if same in ids else None
            if cand is None:
                hits = [i for i in ids if i.endswith("::" + d) and i.count("::") == 1]
                cand = hits[0] if len(hits) == 1 else None
        if cand not in ids:
            sys.exit("%s: cannot resolve %r" % (x["id"], d))
        out.append(cand)
    x["depends_on"] = out
    del x["calls"]
json.dump({"crate": "cfg", "concept": "concept/src", "functions": funcs}, open(os.path.join(here, "concept", "functions.json"), "w"), indent=1)
pub = sum(1 for x in funcs if x["public"])
print("functions.json: %d functions (%d pub, %d private or pub(crate)), %d dependency edges" % (
    len(funcs), pub, len(funcs) - pub, sum(len(x["depends_on"]) for x in funcs)))
for m in sorted({x["module"] for x in funcs}):
    print("  %s: %d" % (m, sum(1 for x in funcs if x["module"] == m)))
