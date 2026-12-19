export const meta = {
  name: 'exp1-arm-A',
  description: 'PARALLEL-AGENTS experiment, arm A: one agent writes the whole kvmap crate',
  phases: [{ title: 'A', detail: 'one agent' }],
}
const C = args.common
const OUT = args.out || '/Volumes/StorSSD/rattle/scratch/exp1/arms/A'  // the arm's own folder
const R = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['done', 'partial', 'blocked'] },
    check_runs: { type: 'number' }, check_failures: { type: 'number' },
    notes: { type: 'array', items: { type: 'string' } },
  },
  required: ['status', 'check_runs', 'check_failures', 'notes'],
}
phase('A')
const r = await agent(`${C}
ARM A. You alone write the whole crate. Copy the skeleton to ${OUT}/kvmap (mkdir -p ${OUT}; cp -R .../skeleton ${OUT}/kvmap) and write it there: types, signatures, bodies, everything in TASK.md. Iterate with check.sh ${OUT}/kvmap until it passes. Finish when it passes and you believe it meets TASK.md. Count your check.sh runs and failures.`, { label: 'A: single agent', phase: 'A', schema: R })
return r
