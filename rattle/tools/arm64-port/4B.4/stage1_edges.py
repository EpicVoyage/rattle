#!/usr/bin/env python3
"""4B.4: edges from the non-deferred part of stage 1 into the deferred crates.

Reads tools/arm64-port/graph/graph.json (read only). Prints, per (edge kind, from crate,
to crate), the count and examples. 'calls-exact' edges are MIR edges; the rest are the
planner's approximate edges. Usage: python3 stage1_edges.py [graph.json]
"""
import collections, json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, '..', 'graph', 'graph.json')
g = json.load(open(path))
nodes = g['nodes']
s1 = {i for i, n in nodes.items() if n['level'] == 'crate' and n.get('in_stage1')}
DEFERRED = ['x86/inst', 'x86/machine', 'x86/support', 'x86/encode', 'optimizing/ir/ids',
            'optimizing/ir/mid', 'common/graph', 'common/words']
deferred = {c for c in s1 if any(nodes[c]['path'].endswith(t) or ('/' + t + '/') in nodes[c]['path'] + '/'
                                for t in DEFERRED)}
print('stage-1 crates:', len(s1))
print('deferred (by path) in stage 1:', sorted(deferred))

def crate_of(i):
    n = nodes.get(i)
    if not n:
        return None
    return i if n['level'] == 'crate' else n.get('crate')

skip = {'depends', 'owns', 'plan-dep', 'exercises', 'contains', 'test-dep'}
cnt = collections.Counter()
ex = collections.defaultdict(list)
for e in g['edges']:
    if e['kind'] in skip:
        continue
    cf, ct = crate_of(e['from']), crate_of(e['to'])
    if ct in deferred and cf in s1 and cf not in deferred:
        k = (e['kind'], cf, ct)
        cnt[k] += 1
        ex[k].append((e['from'], e['to'], e.get('how')))
for k, v in sorted(cnt.items(), key=lambda x: (-x[1], x[0])):
    print(v, *k)
    for x in ex[k][:6]:
        print('    ', *x)
print('total cross edges:', sum(cnt.values()))
print('calls-exact cross edges:', sum(v for k, v in cnt.items() if k[0] == 'calls-exact'))

# Positive control: the same edges from crates outside stage 1 (quick, optimizing) must exist, or the graph
# would have no edges of this kind at all and the zero above would mean nothing.
outside = collections.Counter()
for e in g['edges']:
    if e['kind'] in skip:
        continue
    cf, ct = crate_of(e['from']), crate_of(e['to'])
    if ct in deferred and cf not in s1 and cf is not None:
        outside[e['kind']] += 1
print('control, edges into them from crates outside stage 1:', dict(outside))
calls_exact_any = sum(1 for e in g['edges'] if e['kind'] == 'calls-exact')
print('calls-exact edges in the graph:', calls_exact_any)
mir_crates = sorted({c for w in g['meta'].get('mir', []) for c in w.get('crates', {})})
print('crates with MIR in some WORK:', mir_crates)
sys.exit(1 if sum(cnt.values()) or not outside else 0)
