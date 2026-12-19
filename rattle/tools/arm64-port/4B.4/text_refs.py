#!/usr/bin/env python3
"""4B.4: textual check that no Rattle (.rt) code of stage 1, outside the deferred crates,
names a deferred crate (o3_graph, o3_words, ids, mid, machine, x64, x64_support, parts).

Comments and ghost blocks are reported apart, since they matter only for proofs.
Usage: python3 text_refs.py REPO STAGE1_CRATES_FILE
(STAGE1_CRATES_FILE: one Bazel label per line, e.g. from `crates compiler/cli/bootstrap` in steps.sh)
"""
import os, re, sys

repo, listing = sys.argv[1], sys.argv[2]
labels = [l.strip() for l in open(listing) if l.strip()]
DEFERRED_DIRS = ['compiler/backend/x86/inst', 'compiler/backend/x86/machine', 'compiler/backend/x86/support',
                 'compiler/backend/x86/encode', 'compiler/backend/codegen/optimizing/ir/ids',
                 'compiler/backend/codegen/optimizing/ir/mid', 'compiler/backend/codegen/common/graph',
                 'compiler/backend/codegen/common/words']
NAMES = ['o3_graph', 'o3_words', 'ids', 'mid', 'machine', 'x64', 'x64_support', 'parts']
pat = re.compile(r'(?<![A-Za-z0-9_:.])(' + '|'.join(NAMES) + r')::')
use_pat = re.compile(r'^\s*(pub\s+)?use\s+(' + '|'.join(NAMES) + r')\b')
hits = {'code': [], 'ghost_or_comment': []}
scanned = 0
for label in labels:
    path = label.split(':')[0]
    if any(path == d or path.startswith(d + '/') for d in DEFERRED_DIRS):
        continue
    src = os.path.join(repo, path, 'src')
    if not os.path.isdir(src):
        continue
    # A crate can name only the crates it depends on (BUILD.bazel deps), so only those count.
    build = open(os.path.join(repo, path, 'BUILD.bazel')).read()
    name = label.split(':')[1] if ':' in label else path.rsplit('/', 1)[-1]
    block = re.search(r'name = "' + re.escape(name) + r'".*?\n\)', build, re.S)
    deps = re.findall(r'"//([^"]+)"', block.group(0) if block else '')
    dep_names = {d.split(':')[1] if ':' in d else d.rsplit('/', 1)[-1] for d in deps}
    allowed = dep_names & set(NAMES)
    if not allowed:
        continue
    print('checking', label, 'which depends on', sorted(allowed))
    for root, dirs, files in os.walk(src):
        # nested crates have their own BUILD.bazel; skip them (they are listed separately)
        if root != src and os.path.exists(os.path.join(root, 'BUILD.bazel')):
            dirs[:] = []
            continue
        for f in files:
            if not f.endswith('.rt'):
                continue
            p = os.path.join(root, f)
            scanned += 1
            # local modules that shadow a crate name (e.g. link's `mod parts;`)
            text = open(p, encoding='utf-8', errors='replace').read()
            local_mods = set(re.findall(r'^\s*(?:pub\s+)?mod\s+([a-z_0-9]+)', text, re.M))
            for i, line in enumerate(text.splitlines(), 1):
                m = pat.search(line) or use_pat.search(line)
                if not m:
                    continue
                name = m.group(1) if m.re is pat else m.group(2)
                if name not in allowed or name in local_mods or re.search(r'\b(crate|self|super)::' + name + r'\b', line):
                    continue
                kind = 'ghost_or_comment' if ('ghost' in line or line.lstrip().startswith('//')) else 'code'
                hits[kind].append(f'{os.path.relpath(p, repo)}:{i}: {line.strip()}')
print('files scanned:', scanned)
for k, v in hits.items():
    print(f'{k}: {len(v)}')
    for h in v[:40]:
        print('   ', h)
sys.exit(1 if hits['code'] else 0)
