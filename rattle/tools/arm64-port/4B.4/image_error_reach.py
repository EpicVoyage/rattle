#!/usr/bin/env python3
"""4B.4: checks that messages::image_error (the "isn't a valid ELF executable for x86-64" text) is not
reached on stage 1's aarch64-macos link path.

Facts checked in REPO (default: this tree), all by text, since the planner's function graph covers only
compiler/backend/**:
 1. messages::image_error is called only from cli/src/steps.rt's image_error wrapper.
 2. steps.rt's image_error is called only inside fn link_hosted (steps.rt) and in compiler/cli/rattle (stage 2).
 3. link_hosted is called only from link_inputs, and only after link_inputs returns an error for
    BuildTarget::Arm64Macos when --image is given.
 4. compiler/cli/rattle is not in stage 1 (compiler/cli/bootstrap's crates), given as STAGE1_CRATES.
Exit 0 if all hold. Usage: image_error_reach.py [REPO [STAGE1_CRATES]]
"""
import os, re, sys

repo = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..')
stage1 = sys.argv[2] if len(sys.argv) > 2 else None
ok = True

def say(good, text):
    global ok
    ok &= good
    print(('ok:   ' if good else 'FAIL: ') + text)

def files(top):
    for root, _, fs in os.walk(os.path.join(repo, top)):
        for f in fs:
            if f.endswith('.rt') and os.path.isfile(os.path.join(root, f)):
                yield os.path.join(root, f)

def strip_comments(text):
    return re.sub(r'//[^\n]*', '', text)

def fn_spans(text):
    """(name, start, end) of each `fn` by brace matching (enough for these files)."""
    out = []
    for m in re.finditer(r'\bfn\s+([a-z_0-9]+)\b', text):
        i = text.find('{', m.end())
        semi = text.find(';', m.end())
        if i < 0 or (0 <= semi < i):
            continue
        depth, j = 0, i
        while j < len(text):
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
                if depth == 0:
                    break
            j += 1
        out.append((m.group(1), m.start(), j))
    return out

def enclosing(spans, pos):
    best = None
    for name, s, e in spans:
        if s <= pos <= e and (best is None or s > best[1]):
            best = (name, s, e)
    return best and best[0]

# 1
callers = []
for p in files('compiler'):
    t = strip_comments(open(p, encoding='utf-8', errors='replace').read())
    for m in re.finditer(r'messages::image_error\s*\(', t):
        callers.append((os.path.relpath(p, repo), enclosing(fn_spans(t), m.start())))
say(callers == [('compiler/cli/src/steps.rt', 'image_error')], f'messages::image_error callers: {callers}')

# 2
steps_p = os.path.join(repo, 'compiler/cli/src/steps.rt')
steps = strip_comments(open(steps_p, encoding='utf-8').read())
spans = fn_spans(steps)
inside = sorted({enclosing(spans, m.start()) for m in re.finditer(r'(?<![:\w])image_error\s*\(', steps)} - {'image_error'})
say(inside == ['link_hosted'], f'steps.rt functions that call image_error: {inside}')
other = []
for p in files('compiler'):
    if os.path.abspath(p) == os.path.abspath(steps_p) or p.endswith('messages.rt'):
        continue
    t = strip_comments(open(p, encoding='utf-8', errors='replace').read())
    if re.search(r'(?<![:\w])image_error\s*\(', t):
        other.append(os.path.relpath(p, repo))
say(all(o.startswith('compiler/cli/rattle/') for o in other), f'other callers, all in compiler/cli/rattle: {other}')

# 3
calls = [(enclosing(spans, m.start()), m.start()) for m in re.finditer(r'(?<![.:\w])link_hosted\s*\(', steps)
         if not re.match(r'fn\s', steps[max(0, m.start() - 3):m.start()])]
real = [c for c in calls if steps[max(0, c[1] - 3):c[1]] != 'fn ']
say([c[0] for c in real] == ['link_inputs'], f'link_hosted is called from: {[c[0] for c in real]}')
li = [s for s in spans if s[0] == 'link_inputs']
if li and real:
    body = steps[li[0][1]:real[0][1]]
    guard = re.search(r'arguments\.target\s*==\s*BuildTarget::Arm64Macos', body) and \
        re.search(r'if\s+let\s+Some\(path\)\s*=\s*arguments\.image\s*\{\s*if\s+is_mach_object\s*\{\s*return\s+Err', body)
    say(bool(guard), 'link_inputs returns Err for --image on Arm64Macos before calling link_hosted')
else:
    say(False, 'link_inputs or its link_hosted call not found')

# 4
if stage1:
    labels = [l.strip() for l in open(stage1) if l.strip()]
    say(not any(l.startswith('compiler/cli/rattle') for l in labels) and 'compiler/cli/bootstrap' in labels,
        f'compiler/cli/rattle is not among the {len(labels)} stage-1 crates')
sys.exit(0 if ok else 1)
