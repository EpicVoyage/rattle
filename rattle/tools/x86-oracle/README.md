# x86-oracle

This tool computes the expected result of x86 instructions with Rattle's own formal x86 model, the
AnTT version of `x86-model/x86`. It runs an instruction the way the code generators write it
(`compiler/backend/x86/assembler`'s `Instruction`) from given registers and flags, and returns the
registers and flags that result, or the fault. `vectors/*.jsonl` holds the answers for edge-case and
random inputs, so that an A64 harness can replay them against the x86-to-A64 lowering.

| File | What it is |
|---|---|
| `antt/src/Oracle.antt` | The AnTT side. It runs a `Sem Unit` on registers and flags and answers the model's open questions (below). |
| `antt/antt-project.json` | The library `X86Oracle`. It mounts `X86`, `std` and `native` the way `compiler/backend/refinement/model/*` does. |
| `oracle.py` | The driver. It turns an instruction into the model's syntax, writes a batch of cases into one AnTT file, evaluates it with `antt nf`, and parses the answer. |
| `ref.py` | A second, independent reference written from the SDM, in Python. It is used only to cross-check the model and the driver. |
| `gen_vectors.py` | Checks the hand-computed facts, then generates the vector families and compares every case with `ref.py`. |
| `vectors/` | `facts.jsonl` plus one file for each family (`add sub adc sbb and or xor cmp test neg imul mul div idiv shl shr sar setcc cmov`). |

## Running it

```
export ANTT_CACHE_DIR=/Volumes/StorSSD/rattle/antt-cache-side   # the default if unset
python3 tools/x86-oracle/oracle.py run '{"op":"Alu","alu":"Add","dst":"rax","src":{"reg":"rcx"}}' \
    --reg rax=0x7fffffffffffffff --reg rcx=1 --flags cf=0
python3 tools/x86-oracle/gen_vectors.py facts        # 54 hand-checked facts
python3 tools/x86-oracle/gen_vectors.py all          # facts plus all families, then the vector files
python3 tools/x86-oracle/oracle.py replay tools/x86-oracle/vectors/*.jsonl   # recompute and compare
```

The driver needs the native `antt` at `build/cargo-mac/release/antt`; the `ANTT` variable overrides
it. It runs `antt` under `nice -n 15` with `-j 1`. Case files go to
`/Volumes/StorSSD/rattle/scratch/side-oracle/work/` (`--work` overrides it). They sit there with an
`antt-project.json` that uses absolute mounts.

## How the model is used

- **Machine state.** The state is `X86.State.Regs.Regs`. Its `gpr` field is a `Table Gpr (Bits 64)`
  and `flags` is a record with `cf pf af zf sf of df`. `Oracle.setup r values cf pf af zf sf of`
  overwrites only those two fields of an *abstract* `r`.
- **Executing one instruction.** `Instr.exec` dispatches each family to its own function:
  `X86.Insn.General.{Arithmetic,Shift,BitOps,Move}.run : <family> → Sem Unit`. The oracle calls
  those functions directly, which skips the ENDBR check of `Instr.dispatch` and the import of every
  SIMD, x87 and system module. `Sem.run m cpu regs : Prog Regs` gives a tree of requests (the free
  monad in `Machine/Prog.antt`). `Oracle.drive` interprets that tree and answers two kinds of
  request:
  - `Req.any bound` (an open number) is answered with its least or its greatest value.
  - `Req.choice d` is answered `true` when `d` is `Choice.free _`, meaning an undefined flag or result
    may be any value. Every other choice (for example `sarFreesOverflow` or `cmovSkipsLoad`) is
    answered both ways.
  - Any other request (memory, persist, APIC and so on) ends the run with code 3. A case like that
    comes out as `"fault": "mixed"` and shows that the instruction does something this oracle
    doesn't model.
- **Eight policies.** Each case runs eight times: vendor Intel or AMD × other choices shown or not
  × open numbers least or greatest. The CPU model `c` stays a λ-variable apart from its `vendor`,
  so a run that consults anything else about the chip stays stuck in the normal form, and the
  parser refuses it.
- **Undefined values.** An undefined flag comes out 0 under "least" and 1 under "greatest". Any
  register or flag that differs between the eight runs is listed in `undefined` and given no value.
  When it differs only between vendors, `vendor_dependent` also gives each vendor's value.
- **Output.** `antt nf` prints `λ c r. [[...]]`, a list of lists of numerals. Each run is
  `0 ∷ 16 registers ∷ CF PF AF ZF SF OF DF`, or `1 ∷ vector` for a fault (`#DE` = 0), `2` for
  another exit, or `3` for an unanswered request.

The instruction is built directly as the model's syntax (`X86.Syntax.General`), not decoded from
bytes. So the driver's `term()` is what says which model instruction an assembler `Instruction`
means. Nothing checks that mapping against `encode.rt` yet. `X86.Decode.Encodable.decodeBytes` on
`spec.encode`'s bytes would check it. The mapping it uses:

| Assembler | Model |
|---|---|
| `Alu(op, r, Reg/Imm)` | `alu add/sub/and/or/xor b64 (inPlace (reg r src))`. `Adc`/`Sbb` map to `withCarry`, and `Cmp` to `cmp`. An immediate is the i32 sign-extended to the width. |
| `Imul(r, Reg s)` / `Imul(r, Imm n)` | `imul b64 (inPlace r) s` / `imulImm b64 r r n` (`imul r, r, imm32`, as `encode.rt` does) |
| `Mul(s)`, `Div(s)`, `Idiv(s)` | `mul unsigned b64 s`, `div unsigned/signed b64 s` (`rdx:rax`) |
| `Shift(op, r)` / `ShiftImm(op, r, k)` | `shift shl/shr/sar b64 (inPlace r) cl / (imm k)` |
| `Set(c, r)` | `setcc c (reg (low r))` at 8 bits: the low byte, so SIL/DIL and so on take a REX prefix, and the other bytes are kept |
| `Cmov(c, r, s)` | `cmovcc c b64 (inPlace r) s` |
| `Mov`, `MovAbs`, `Cqo`, `ZeroExtend`, `SignExtend`, `Rorx`, `Bits` | Also handled by `oracle.py run` (`ZeroExtend`/`SignExtend` per width as `encode.rt` encodes them). No vectors yet. |

The JSON also takes `"width"` (8/16/32/64; the default is 64) and `Test`, `Neg`, `Not`, `Inc`,
`Dec` and `ImulWide` (one-operand `imul`). The assembler has none of these; they are there for the
facts and for `neg`.

## Vector format

Each line of `vectors/<family>.jsonl` holds one case:

```
{"id": "add-0007", "asm": "add r9, rbx", "insn": {"op":"Alu","alu":"Add","dst":"r9","src":{"reg":"rbx"}},
 "in":  {"regs": {"rax": "0x…", … all 16 …}, "flags": {"cf":0,"pf":1,"af":0,"zf":0,"sf":1,"of":0}},
 "out": {"fault": null, "regs": {"r9": "0x…"}, "flags": {"cf":1,"pf":0,"af":1,"zf":0,"sf":0,"of":1},
         "undefined": []}}
```

To replay a case:

1. Set all sixteen registers and the six flags; DF is 0.
2. Run `insn`.
3. If `out.fault` is set (only `"#DE"` here), the instruction must trap and change no register. A
   fault drops the instruction's register changes in the model.
4. Otherwise, each register in `out.regs` must have that value and every other register must keep
   its input value. Each flag in `out.flags` must match. A flag in `out.undefined` may be anything,
   and it is also absent from `out.flags`.

`facts.jsonl` adds `why`. A harness that reads the flags through `Set` and has no PF or AF (like
P3.4b's) compares only the flags it can read. `rsp` is never an operand, but it does carry a random
value.

## Checks done, and their results (2026-12-18)

- **54 hand-computed facts.** All 54 pass against both the model and `ref.py`. They include:
  - 32-bit `0x7fffffff+1`, which sets OF and SF but not CF, and clears the upper half; the same sum
    in 64 bits does not overflow.
  - `sub 0, 1`, which sets CF, SF, AF and PF.
  - `INT64_MAX+1` and `INT64_MIN-1`.
  - `xor r,r`.
  - `adc`/`sbb` with a carry in.
  - `neg 0` and `neg INT64_MIN`.
  - Overflow of `imul`.
  - `mul` of `(2^64-1)^2`.
  - `#DE` for a zero divisor, a quotient of `2^64` and `INT64_MIN/-1`.
  - The truncation of `idiv` (`-7/2 = -3 r -1`).
  - Shift counts taken mod 64: a count of 64 changes nothing and keeps the flags.
  - OF for a shift by 1.
  - `setcc` keeping the upper bytes.
  - A 32-bit `cmov` that is not taken still clearing the upper half.

  A deliberately wrong fact (`sub 0,1` claimed to leave CF clear) fails as it should.
- **4411 generated cases in 19 families.** All of them agree with `ref.py`: registers, defined
  flags, and exactly which flags are undefined. 159 of them are `#DE` cases. `setcc` and `cmov`
  cover all 16 conditions × all 32 combinations of CF ZF SF OF PF. `oracle.py replay` reproduces all
  4465 lines.
- **Speed.** The speed is measured under `nice -n 15`, at `-j 1`, on a machine that was otherwise
  busy. With 200 cases a batch and 8 runs per case, it takes about 0.4 s of `antt` per 200 cases.
  All 4411 cases took 7.5–8.8 s, or about 30,000–35,000 cases per minute. A single `run` takes
  about 0.15–0.3 s, almost all of it the cost of starting `antt` and loading the cache. The first
  `antt check` of the 92 imported X86 modules, from an empty cache, took under a second.

## Limits

- Only register and immediate operands are covered. There is no memory, so there is no `Load`,
  `Store`, `Locked` or `Alu` with `Mem`. A memory operand would need `Req.translate`/`load`/`store`
  answered in `Oracle.drive`.
- All non-free choices in one run get the same answer. A combination where some are shown and
  others are not is not tried, and neither are open numbers between least and greatest. This could
  hide undefinedness that only appears under mixed answers.
- The X86 source is `build/x86-model/x86`, mounted through
  `compiler/backend/refinement/model/source/x86`. That folder is the copy of
  `x86-model/x86/antt/X86` that Rattle builds against; it lacks the license headers, which
  `build/x86-model/HEADERS` keeps. Mounting `x86-model/x86/antt` itself would need the
  `x86-model/antt.lib` link that `env.sh` makes, and that link is not there.
- The vectors are 64-bit, as the assembler's instructions are, except for the facts.
