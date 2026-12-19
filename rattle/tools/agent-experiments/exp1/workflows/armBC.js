export const meta = {
  name: 'exp1-arm-BC',
  description: 'PARALLEL-AGENTS experiment, arm B or C: concept first, then one agent per function body in parallel (C: N candidates per body, the checker picks), then an integrator',
  phases: [
    { title: 'Concept', detail: 'types, signatures, contracts, stub bodies' },
    { title: 'Bodies', detail: 'one agent per function (x N candidates in arm C)' },
    { title: 'Integrate', detail: 'merge, check, fix' },
  ],
}
const C = args.common
const ARM = args.arm            // 'B' or 'C'
const N = args.n || 1           // candidates per body
const OUT = args.out || `/Volumes/StorSSD/rattle/scratch/exp1/arms/${ARM}`  // the arm's own folder

const CONCEPT = {
  type: 'object',
  properties: {
    functions: { type: 'array', items: { type: 'object', properties: {
      name: { type: 'string', description: 'the function as it appears in src, e.g. KvMap::insert or parse_pairs' },
      file: { type: 'string' },
      depends_on: { type: 'array', items: { type: 'string' }, description: 'other functions of the crate whose bodies it calls (their signatures are fixed)' },
    }, required: ['name', 'file', 'depends_on'] } },
    check_runs: { type: 'number' }, check_failures: { type: 'number' },
    notes: { type: 'array', items: { type: 'string' } },
  },
  required: ['functions', 'check_runs', 'check_failures', 'notes'],
}
const BODY = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['passes', 'fails', 'needs_concept_change'] },
    concept_change: { type: 'string', description: 'if the concept is wrong: what to change and why (do not change it yourself)' },
    check_runs: { type: 'number' }, check_failures: { type: 'number' },
    body_file: { type: 'string', description: 'path of a file holding exactly the function as you wrote it (header unchanged, your body)' },
  },
  required: ['status', 'check_runs', 'check_failures', 'body_file'],
}
const FINAL = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['done', 'partial', 'blocked'] },
    check_runs: { type: 'number' }, check_failures: { type: 'number' },
    concept_changes: { type: 'array', items: { type: 'string' } },
    bodies_redone: { type: 'number' },
    notes: { type: 'array', items: { type: 'string' } },
  },
  required: ['status', 'check_runs', 'check_failures', 'concept_changes', 'bodies_redone', 'notes'],
}

phase('Concept')
const concept = await agent(`${C}
ARM ${ARM}, CONCEPT AGENT. Copy the skeleton to ${OUT}/concept/kvmap (mkdir -p ${OUT}/concept). Write ONLY the concept: the types (with their fields), every function's signature, doc comment and contract (requires/ensures where the dialect allows, type checked only), and a stub body for each function that type checks (e.g. a panic/unimplemented/abort form the dialect has, or a trivial value). State in each doc comment exactly what the body must do, including the TASK.md edge cases, so that another agent can write the body from the comment and the signatures alone. Private helper functions are allowed if you give them a signature and a stub too; list them. Make check.sh ${OUT}/concept/kvmap pass. Do NOT write real bodies. Return the list of functions with their file and which other crate functions each will call.`, { label: `${ARM}: concept`, phase: 'Concept', schema: CONCEPT })
if (!concept || !concept.functions?.length) return { concept, bodies: [], final: null }
log(`${ARM}: concept with ${concept.functions.length} functions`)

phase('Bodies')
const one = (f, k) => agent(`${C}
ARM ${ARM}, BODY AGENT for \`${f.name}\` (${f.file})${N > 1 ? `, candidate ${k + 1} of ${N}` : ''}. The concept is in ${OUT}/concept/kvmap: read it, but never edit it. Copy it to your own folder ${OUT}/bodies/${f.name.replace(/[^A-Za-z0-9_]/g, '_')}-${k}/kvmap and in that copy replace ONLY the stub body of \`${f.name}\` with a real body that does what its doc comment and contract say (and TASK.md). Do not change its header, any other function, or any type. Other functions are still stubs: rely only on their signatures and doc comments. Make check.sh pass on your copy.${N > 1 ? ' Several candidates are written at the same time by other agents; write your own, without looking at theirs.' : ''} If the concept makes the body impossible or wrong (a missing parameter, a contract that cannot hold), set status needs_concept_change and say what, instead of working around it. Write exactly your function (header + body) to body_file.`, { label: `${ARM}: ${f.name}${N > 1 ? ` #${k + 1}` : ''}`, phase: 'Bodies', schema: BODY })

const bodies = await parallel(concept.functions.flatMap(f => Array.from({ length: N }, (_, k) => () => one(f, k).then(r => ({ fn: f.name, k, r })))))

phase('Integrate')
const list = bodies.filter(Boolean).map(b => `${b.fn} #${b.k + 1}: ${b.r ? `${b.r.status}, ${b.r.check_runs} checks / ${b.r.check_failures} failed, ${b.r.body_file}${b.r.concept_change ? `, CONCEPT CHANGE: ${b.r.concept_change}` : ''}` : 'no result'}`).join('\n')
const final = await agent(`${C}
ARM ${ARM}, INTEGRATOR. The concept is ${OUT}/concept/kvmap. Body agents wrote these (one line each: function, candidate, status, checks, file with the function):
${list}
Make ${OUT}/kvmap: copy the concept and put in, for each function, ${N > 1 ? 'the first candidate (in candidate order) whose body passed check.sh in its own copy; the checker decides, not you: do not judge candidates by reading them, except to break a tie when several pass, where you take candidate 1 of those that pass' : 'its body'}. Run check.sh ${OUT}/kvmap. If it fails, or a body agent asked for a concept change, fix it with as little change as possible and record each concept change and how many bodies you had to redo. Finish when check.sh passes.`, { label: `${ARM}: integrate`, phase: 'Integrate', schema: FINAL })

return { concept, bodies, final }
