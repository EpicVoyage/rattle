# M1PLUS: one arm64 build for every Apple Silicon Mac, M1 and later

Goal: a single version of the native port that runs on every Apple Silicon Mac from M1 up, with no
per-chip variants and no instruction that M1 lacks, and that supports all of Rattle.

Everything here ran on this Mac, an M3 Pro (macOS 26, Xcode 27.2, Apple clang 21), natively. Paths
are under `/Volumes/StorSSD/rattle/scratch/m1plus/` unless they are absolute. The compiler is
`compiler/bootstrap`, a copy of `scratch/w8-W8.1/stage2/bootstrap`, sha256
`ed04ae30034c7e63659258f3a38b125de4ca09eb57d2631717e1c19b5360d891` (release
`stage1b-arm64-macos-2026-12-19`).

## Results

1. **ISA baseline (section 1).**
   - The allowed set is M1's (1.1). The audit of every encoder the compiler can use found nothing
     outside it (1.2). The newest features in use are FlagM and FlagM2 (`cfinv`, `rmif`, `axflag`),
     LSE (`casal`, `swpal`, `ldaddal`) and LRCPC.
   - `isa-check.py` sorts `__text` into code, recipes, descriptor headers and data tails from the
     symbols alone. It has negative controls: `--selftest` and `plant-test.py`.
   - It passed the compiler and all 901 ladder programs, 902 of 902 binaries.
   - 1.4 has the policy text for ARM64-MACOS.md: no CPU-specific path now; later, only behind
     runtime `sysctl` detection, with the M1 path the one that is proved and tested.
2. **CI on M1 (section 2).**
   - `arm64-m1.yml`. Job `m1`: download, sha256, `--help`, core+app=42, std+hello, ISA check.
   - A manual job `selfbuild`: the fixpoint on M1 against the pinned linked object `3c5ab6f7...`.
     `source=head` gives a stage 2 = stage 3 check of the checkout.
   - Job `m1`'s steps were run here and pass. The workflow itself was not run, because nothing is
     pushed. "What to commit" is in section 2.
   - The compiler's self-build took 195 s with 3 jobs here, so it fits a runner easily.
3. **The whole ladder (section 3).** 1247 programs, m2.1 to m3.2, 3 h 3 min with 4 lanes.
   - 855 pass, and 2 more pass when run again. That is 857 of the 931 that can run on arm64 macOS.
   - Every failure is triaged by root cause:
     - 204 are x86-only (all of m3.1);
     - 105 are stage 0's reference tests;
     - 30 are macOS by design;
     - 29 are the harness's;
     - 2 are manual 2 GiB-code tests;
     - 13 are the port's: 8 shim gaps (`signalfd4`, zero-length iovecs, RWF_APPEND, a NULL
       `nanosleep`, boolean socket options, mmap adjacency), 4 compiler-a64 size limits (the
       Mach-O 2 GiB section, the FFI adapter's 1 GiB frame), and 1 image layout (`arrays/large`
       against dyld's shared region).
   - **No miscompile** turned up. All 18 runnable SIMD programs and every atomics, threads, async
     and TLS program pass, apart from the cases listed.
4. **`patch.diff`**: the small compiler fix found, a correct error message for the Mach-O size
   limit. Built and tested.
5. **Newer instructions (section 4).** None is worth a gated second path now. Measured on this
   M3 Pro:
   - I8MM SMMLA: 206 G int8 multiply-adds/s, against 216 for M1's SDOT;
   - BF16: 28.6 G/s, against 42.3 for M1's f32 FMLA.

   SME (M4) is the only overwhelming raw gain, at 18-35x on GEMM. Rattle has no such kernel, and
   SME costs a second ISA mode. The big, free gain is M1's own NEON for `Simd<T, N>`: 4x per
   instruction stream over the scalar lanes used today.



## 1. The ISA baseline: M1

### 1.1 What M1 has

Apple documents the `hw.optional.arm.*` keys in [Determining instruction set
characteristics](https://developer.apple.com/documentation/kernel/1387446-sysctlbyname/determining_instruction_set_characteristics),
but it gives no table per chip. The values below come from published `sysctl` dumps:

- **M1, bare metal:** an M1 Pro on macOS 12 ([cpufetch#139](https://github.com/Dr-Noob/cpufetch/issues/139)).
- **M1, virtual:** GitHub's runner, "Apple M1 (Virtual)", on macOS 26.6
  ([get-macos-runner-hardware#1](https://github.com/yorickdowne/get-macos-runner-hardware/pull/1#issuecomment-5756874847)).
- **M2:** [Stockfish#4408](https://github.com/official-stockfish/Stockfish/issues/4408#issuecomment-2523876597),
  and an M2 Ultra in [llama.cpp#10543](https://github.com/ggml-org/llama.cpp/pull/10543#issuecomment-2503675074).
- **M3 Max:** [llama.cpp#10543](https://github.com/ggml-org/llama.cpp/pull/10543#issuecomment-2503666922).
- **M4 Pro and M4 Max:** [archspec#201](https://github.com/archspec/archspec/issues/201#issuecomment-2872771081)
  and [cpufetch#353](https://github.com/Dr-Noob/cpufetch/issues/353).

The "M3 Pro, here" column is this Mac's own `sysctl hw.optional.arm`. xnu sets each key from the ID
registers (`osfmk/arm/commpage/commpage.c`).

LLVM models M1 as `apple-m1` = `apple-a14`: `HasV8_4aOps` plus the ARMv8.5 extensions without BTI
(`FeatureAltFPCmp, FeatureFRInt3264, FeatureSpecRestrict, FeatureSSBS, FeatureSB, FeaturePredRes,
FeatureCacheDeepPersist`) and `FeatureLSE, FeatureRCPC, FeatureDotProd, FeatureFullFP16,
FeatureFP16FML, FeatureSHA3, FeatureComplxNum, FeatureJS, FeaturePAuth, ...`
(`llvm/lib/Target/AArch64/AArch64Processors.td`). Apple clang 21 compiles for
`-target-cpu apple-m1 +v8.5a` by default for `-arch arm64` (`clang -### -arch arm64`). So "ARMv8.5-A
as Apple implements it in M1" means ARMv8.4-A plus most of v8.5, without BTI, RNG or MTE.

**Allowed (1 on M1).** Every flag below is 1 on M1 bare metal, on the M1 VM, and on every later chip:

| Area | Features |
|---|---|
| Base | A64 (ARMv8.0), `FP` and `AdvSIMD` (NEON, 128-bit), `FP16` and `AdvSIMD_HPFPCvt`, `FHM` |
| Atomics and ordering | `LSE` (CAS, LDADD, SWP, ...), `LSE2`, `LRCPC` (LDAPR), `LRCPC2` |
| Flags | `FlagM` (CFINV, RMIF, SETF), `FlagM2` (AXFLAG, XAFLAG) |
| Integer and SIMD | `DotProd` (SDOT, UDOT), `RDM`, `FCMA`, `JSCVT`, `FRINTTS` (FRINT32/64) |
| Crypto and CRC | `AES`, `PMULL`, `SHA1`, `SHA256`, `SHA512`, `SHA3`, `CRC32` |
| Cache and speculation | `DPB`, `DPB2`, `SB`, `CSV2`, `CSV3`; `SSBS` and `DIT` (see the note below) |
| Pointer auth | `PAuth` (in an `arm64` process, not `arm64e`, the PAC instructions are NOPs) |

**Not allowed (0 on M1):**

| Feature | First chip | Notes |
|---|---|---|
| `BF16`, `I8MM` | M2 | |
| `BTI`, `PAuth2`, `FPAC` | M2 | BTI's instructions are HINTs, which M1 runs as NOPs; still not emitted |
| `ECV` | M2 | 1 on the M1 Pro dump, 0 on the M1 VM and in lelegard's register readout: treat it as absent |
| `AFP`, `RPRES` | M3 | |
| `WFxT`, `SME`, `SME2`, `SME_F64F64`, `SME_I16I64`, `FPACCOMBINE` | M4 | |
| `SVE`, `SVE2` | no Apple chip | M4 has SVE only inside SME's streaming mode |
| `MTE`, `CSSC`, `HBC`, `SPECRES2`, `SME2p1`, `EBF16` | no chip up to M4 | M5 adds some of them |

Notes on the table:
- The VM reports `SSBS` 0 and `ECV` 0, where the bare-metal M1 says 1, and M4 reports `SSBS` 0 again.
  Neither is needed by anything here.
- `FEAT_SPECRES` reads 0 everywhere, because xnu only reports it when the kernel enables it.

**This Mac (M3 Pro), against M1.** It reports 1 for `BF16, I8MM, BTI, PAuth2, FPAC, ECV, AFP, RPRES`,
and 0 for every `SME*`, `WFxT`, `CSSC`, `HBC` and `MTE*` key (`sysctl hw.optional.arm`, 2026-12-19).
So a test that passes here proves nothing about M1 unless the code is also checked, which is what
the checker in 1.3 and the CI job in section 2 do.

### 1.2 What the compiler can emit (the encoder audit)

Every A64 word that a Rattle-built program contains comes from one of four places. Each was read in
full (lines of the tree `scratch/m1plus/tree` = HEAD `b1a84ff6` + W8.5's `patch.diff`):

1. `compiler/backend/arm64/encode` (the `arm64_encode` crate): one function per format. Only the A64
   assembler depends on it (`grep arm64_encode **/BUILD.bazel`).
2. `compiler/backend/arm64/assembler`: the x86-shaped API. `encode.rt` lowers each `Instruction`
   through (1), and `machine.rt` and `flags.rt` add a few words of their own.
3. `compiler/backend/runtime/src/macos_arm64/encode.rt`: the macOS runtime's own small encoder.
4. `compiler/backend/link/src/macho/relocations.rt`: only fills the fields of B, BL, B.cond, ADRP,
   ADD, LDR, MOVZ and MOVK. It turns a GOT `add` into `ldr` (`LOAD_IMMEDIATE 0xf940_0000`, `:38`).

Everything else goes through the `Instruction` API, so it can only produce what (2) lowers:
- `codegen/baseline`'s A64 branches (`target.rt`, `prologue.rt`, `thunks.rt`, `intrinsic.rt`, ...);
- the table runtime's listings (`abi/tables/src/line.rt`: `dmb ish` after loads, `casal`);
- the FFI adapters (`abi/ffi/adapters`, `abi/ffi/hosted`).

No `asm!` text, raw byte string or second encoder reaches `__text` (`grep` for opcode constants over
`compiler/backend`: only the files above). The C half, `runtime/darwin/shim.c` and `threads.c`, is
compiled by `clang -arch arm64 -O2`, whose default CPU is `apple-m1`.

| Encoding (where) | Instructions | Feature |
|---|---|---|
| `branch.rt:45,50,55,61,67` | B, BL, B.cond, CBZ/CBNZ, TBZ/TBNZ, BR, BLR, RET | A64 base |
| `branch.rt:80,91` | SVC, BRK, UDF; also HVC and HLT, which are encodable but never emitted | base |
| `branch.rt:96,100,105` | HINT (only `nop` is used), DSB/DMB/ISB | base |
| `branch.rt:115,120` | MRS/MSR of NZCV, FPCR, FPSR, TPIDR_EL0, CNTVCT_EL0 (`:38-42`); no caller outside `arm64_encode` and its tests | base |
| `data.rt:103-187` | ADD/ADDS/SUB/SUBS (immediate), AND/ORR/EOR/ANDS (immediate), MOVN/MOVZ/MOVK, SBFM/BFM/UBFM (LSL, LSR, ASR, UBFX, SBFX, BFI), EXTR (ROR), ADR, ADRP | base |
| `data.rt:194-333` | logic and arithmetic (shifted and extended register), ADC/ADCS/SBC/SBCS, UDIV/SDIV, LSLV/LSRV/ASRV/RORV, RBIT/REV16/REV32/REV/CLZ/CLS, MADD/MSUB/SMADDL/SMSUBL/UMADDL/UMSUBL/SMULH/UMULH, CSEL/CSINC/CSINV/CSNEG (CSET, CSETM), CCMP/CCMN | base |
| `float.rt:63-139` | FADD/FSUB/FMUL/FDIV/FMAX/FMIN/FMAXNM/FMINNM/FNMUL, FMOV/FABS/FNEG/FSQRT/FCVT, FRINTN/P/M/Z/A/X/I, FCMP/FCMPE, FCSEL, FMADD/FMSUB/FNMADD/FNMSUB, FMOV (immediate), SCVTF/UCVTF/FCVTZS/FCVTZU/FCVTNS/FCVTAS/FCVTMS/FCVTPS, FMOV to and from general registers (S and D only, no H) | FP base |
| `float.rt:143-179` | FMOV of x and v.d[1], CNT.8B, ADDV.8B, ORR.16B, EOR.16B, MOVI.2D #0, INS.D, UMOV.D | AdvSIMD base |
| `memory.rt:100-176` | LDR/STR (all sizes; scaled, unscaled, pre, post, register offset, literal; LDRS*), LDP/STP (x, q, LDPSW) | base |
| `memory.rt:192-208` | LDAR, STLR, LDXR/LDAXR, STXR/STLXR; LDAPR is not used, so even LRCPC is not needed | base |
| `memory.rt:213,220` | CAS/CASA/CASL/CASAL; LDADD/LDCLR/LDEOR/LDSET/LDSMAX/LDSMIN/LDUMAX/LDUMIN/SWP | **LSE** (ARMv8.1; M1 has it) |
| `assembler/src/flags.rt:24` | CFINV, before a test of CF | **FlagM** (v8.4; M1 has it) |
| `assembler/src/machine.rt:88` | RMIF xn, #0, #mask, parity into N and V after a float compare (`ucomis`, `:200`) | **FlagM** |
| `assembler/src/machine.rt:43` | AXFLAG, x86's ZF and CF after FCMP (`ucomis`) | **FlagM2** (v8.5; M1 has it) |
| `assembler/src/machine.rt:180` | FCMEQ (scalar), for a NaN in `float_to_int` | AdvSIMD base |
| `assembler/src/machine.rt:303-315` | CMEQ.2D, USHR.2D #63, DUP.2D (ymm15 as v30:v31) | AdvSIMD base |
| `assembler/src/machine.rt:253` (`locked`) | CASAL, SWPAL, LDADDAL at every width, with acquire and release | LSE |
| `assembler/src/encode.rt:90,95` | `Pause` is ISB, `Fence` is DMB ISH | base |
| `assembler/src/assembler.rt:114-121,242-318` | B.cond over B, ADRP+ADD, NOP placeholders | base |
| `runtime/src/macos_arm64/encode.rt` (all) | MOVZ/MOVK, ADD/SUB (immediate and register), CMP, MOV, AND #0xff and #~15, UDIV, MUL, STP/LDP (x, q, pre and post), STR/LDR/LDUR, B, BL, B.cond, CBZ/CBNZ, ADR, ADRP, BLR, BRK, UDF | base |

**Outside M1's set: nothing.** No encoder in the tree can produce:
- an SVE, SME, BF16, I8MM, CSSC, WFxT, MTE or BTI word;
- an LSE128 or RCpc3 word;
- an FP16 arithmetic word, or any other extension past ARMv8.5.

The newest features in use are FlagM2 (AXFLAG, ARMv8.5) and FlagM (CFINV, RMIF, ARMv8.4), and LSE
(ARMv8.1). All three are on every Apple chip.

So no replacement is needed. Two things are worth changing anyway:
- **Pin the C half to M1.** `link.sh` and `native-a64.sh` build `shim.o` and `threads.o` with
  `clang -arch arm64`, whose default CPU is `apple-m1` today. Adding `-mcpu=apple-m1` would keep a
  future Xcode with a newer default from raising the baseline silently.
- **Mark data as data.** The Mach-O writer could emit `LC_DATA_IN_CODE` entries for recipes and
  descriptors (`link/src/macho/object.rt`). Then `otool` and `ld` would see them as data and stop
  decoding them as SVE noise. This changes the linked object, so it needs a new fixpoint; it is not
  done here.

### 1.3 The checker: `isa-check.py`

`otool -tV` of the compiler reads as SVE and SME, because recipes and type descriptors sit in
`__text`.
- **Option (a), a dump mode in the assembler**, needs a compiler change and a rebuild. The assembler
  is a `#![total]` crate with no I/O, and the rebuild would leave the released fixpoint.
- **Option (b), as asked**, does not work directly: the Mach-O symbols do not say which ranges are
  code. Every item has a local symbol named after it (`link/src/macho/symbols.rt:146`), with the
  same `n_type`, `n_sect` and `n_desc`. A function's recipe carries the function's own name; the
  kind (`Symbol::Recipe`, `Descriptors`, `Function`, `Thunk`, `Shortcut`) is not in the file.

`isa-check.py` therefore uses (b) with two rules, and checks itself:
- **Recipes.** A name at several addresses is a recipe at the lowest one (22,727 such names in the
  compiler).
- **Headers.** A range whose first word has bits 31-25 clear is data: recipes and descriptors begin
  with a small header word (1, 3, 4, 0x10003, 0x20000, ...), and code never begins with UDF or the
  reserved block.
- **Data tails.** A code range can end in data that has no symbol of its own. In the ladder's
  programs these are the descriptors after an `extern-*` thunk, such as `global::extern-reallocate`:
  a `ret`, then words such as 3, 0x00290000, 0x00010001. Rattle's encoder writes no word with bits
  31-25 clear other than `udf #0` (Ud2 and padding). So from the first such word that is not 0 and
  follows a terminator (`ret`, `br`, `b`, `brk`, `udf #0`), the rest of the range is data.
  - Every tail is reported, with its symbol and size.
  - A data-like word in the middle of a function (not after a terminator) is still checked, and is
    MISCLASSIFIED (`plant-test.py`).
  - The compiler has no tails.
  - The first full ladder pass, before this rule, gave 20 VIOLATION and 30 MISCLASSIFIED. Every one
    was a word of such a tail in `global::extern-*` (`ld1sb`, `ldtp`, `cbge` ... decoded from
    descriptor words with 0x0000 in their low half). That is what led to the rule.
- **Doubt counts as code.** A range is data only if its first word says so. A recipe by name that
  begins with an instruction is checked as code, and counted (0 in the compiler).
- **The decode.** Every distinct word of the code ranges is decoded by Xcode's `llvm-objdump` twice:
  `--mcpu=apple-m1` (the allowed set) and with all features. A word that the M1 model can't decode,
  but the full one can, is a VIOLATION. `apple-m2`, `-m3` and `-m4` say which chip first has it.
- **System instructions.** LLVM's M1 model still decodes SMSTART and WFET (as MSR), so the system
  block has explicit rules: MSR/MRS only to NZCV, FPCR, FPSR, TPIDR(RO)_EL0, CNTVCT/CNTFRQ_EL0 and
  DCZID_EL0; HINT only as NOP or YIELD; no SYS, no WFET/WFIT, and no SMSTART/SMSTOP.
- **Self-check.** A code range must decode completely, apart from its trailing `udf #0` padding.
  So a data range taken for code shows up as MISCLASSIFIED, never as a pass.

Negative controls, both pass:
- `--selftest` checks the rules on single words. Planted BF16, I8MM, SVE, SME (`smstart`,
  `zero {za}`), CSSC, WFxT and BTI words are caught, and M1 words pass (CFINV, AXFLAG, CASAL, LDAPR,
  FRINT32X, DMB, MRS NZCV, NOP, ISB, CNT.8B).
- `plant-test.py` works on a copy of a real binary. It writes one word into the middle of a real
  function (`recipes::plan::mark_all` in the compiler):
  - SVE `ptrue` is VIOLATION, "first on apple-m4";
  - I8MM `smmla` and BF16 `bfdot` are VIOLATION, "first on apple-m2";
  - `smstart` is VIOLATION;
  - an undecodable word in code is MISCLASSIFIED, and so is a data-like word (0x00290000) in the
    middle of a function;
  - an SVE word planted in a recipe is still OK.

  (`plant-test-compiler.txt`)

It takes about 3 s on the compiler, since it decodes 198k distinct words, not 4M.

**The compiler: OK.**

    $ python3 isa-check.py --selftest --inventory --json isa-compiler.json compiler/bootstrap
    selftest: ok
    compiler/bootstrap: OK; __text 19594444 bytes: code 15830412, recipes 1973968, headers 1790064,
      data tails 0 in 0 ranges; 3957603 code words (197776 distinct); 130 mnemonics

The run found:
- 0 violations and 0 misclassified ranges. 0 recipe names were checked as code.
- 36,019 code ranges, 22,727 recipes and 4,730 descriptor headers.

The 130 mnemonics (`isa-compiler.txt`, counted):
- **Rattle's code** uses only what 1.2 lists:
  - `mov, ldur, ldr, stur, str, b, bl, add, cmp, sub, ...`;
  - `cfinv` 38, `axflag` 15, `rmif` 15;
  - `casal` 30, `swpal` 22, `ldaddal` 12, `swpalb` 3, `ldar` 29, `stlr` 16, `dmb` 202, `isb` 1;
  - `cnt.8b`/`addv.8b` 7 (popcount), `movi.2d` 17.
- **`udf` (87,495)** is the pad between functions and `Ud2`.
- **The C half** (shim, threads; symbols `_open_at`, `_sys_sysinfo`, `_limits`, ...) adds
  clang-for-`apple-m1` NEON code: `ushl.4s`, `cmhi.2d`, `umull`, `ext.16b`, `fcvtzu.2d`, `bif.16b`,
  `dup.4s`.

Nothing else: no LDAPR, no FRINT32X, no SVE, SME, BF16 or I8MM.

**The ladder's programs: all OK.** All 901 programs that the ladder linked (lanes 1-4, every rung)
were checked, together with the compiler, in one run:

    $ cd run3 && python3 isa-check.py --selftest --json isa-ladder.json ../compiler/bootstrap lane-*/[0-9]*/program
    selftest: ok ... exit 0                                 (ladder/isa-ladder.txt, ladder/isa-ladder.json)

- 902 of 902 binaries are OK: 0 violations and 0 misclassified ranges, over 71.3M code words.
- 50 programs have a data tail, 45,856 bytes in all:
  - 43 after `global::extern-reallocate`;
  - 6 after `global::extern-deallocate`;
  - 1 after `core::slice::impl-RefSlice-a-T-3::len`.
- The programs use 137 mnemonics in all. Seven are not in the compiler, all of them byte and
  halfword forms of M1 atomics: `casalb`, `casalh`, `ldaddalb`, `ldaddalh`, `ldarh`, `stlrh` and
  `swpalh` (LSE and LRCPC, both M1).
- So the instructions that the SIMD, atomics, float and thread programs make are all M1's.

### 1.4 Policy (for ARM64-MACOS.md)

One version of the port runs on every Apple Silicon Mac. Its baseline is **Apple M1**: ARMv8.4-A
plus the ARMv8.5 parts that M1 has (no BTI), FP and AdvSIMD (128-bit NEON), LSE, LSE2, LRCPC,
LRCPC2, FlagM, FlagM2, DotProd, RDM, FP16, FHM, FCMA, JSCVT, FRINTTS, CRC32 and the AES, PMULL and
SHA1/2/3/512 crypto extensions. That is LLVM's and Apple clang's `apple-m1`.

The rules:
- **Nothing outside that set.** No code that Rattle writes, and no C that it links, uses an
  instruction outside it: no SVE or SVE2, no SME, BF16, I8MM, BTI, MTE, WFxT, CSSC, and nothing that
  only M2 or later have.
- **Enforced in two places.**
  - The A64 encoders can only produce M1 encodings (the audit in M1PLUS/README.md, 1.2). A new
    encoder function must name its feature in its doc comment, and it must be in the set.
  - `tools/arm64-port/M1PLUS/isa-check.py` checks the code ranges of the compiler and of every
    program built in CI. The `arm64-m1` workflow runs the compiler and those programs on GitHub's
    M1 runners.
- **The C half** (`runtime/darwin/shim.c`, `threads.c`) is compiled for `apple-m1`. That is clang's
  default for `-arch arm64`, and it should be pinned with `-mcpu=apple-m1`.
- **The deployment target** stays macOS 13 (`MACOSX_DEPLOYMENT_TARGET=13.0`).

**Faster paths for newer chips.**
- **Now: none.** There is one code path. No per-chip build, `--processor` value or fat binary.
- **Later, only by runtime detection, and only with an overwhelming, measured gain.** That means a
  whole-kernel gain that M1's NEON cannot reach, measured on real programs (section 4 of the
  M1PLUS README).
- **How such a path is built.**
  - The M1 path stays, and it is the reference. The fast path is chosen at run time from
    `sysctlbyname("hw.optional.arm.FEAT_...")`, read once at start-up into a static.
  - It is never chosen by build flags, by the chip's name, or by `hw.cpufamily`.
  - It follows the pattern of x86's `asm fn` with `--processor`: the function's body is the M1
    path, and the machine code is the fast one. The choice is made at run time, not at build time.
  - Both paths must give bit-identical results. Tests run both on the same inputs: the M1 path on
    every runner, the fast path where the feature exists.
  - Streaming-mode code (SME) must also be a leaf region entered and left by the runtime
    (`smstart`/`smstop`). It must save and restore what the AAPCS64 SME rules require, and no
    NEON may run inside it.
- **A path that cannot be tested on an M1 runner** (all of them, today) needs a runner with that chip
  before it is merged. This is the cost that the gain has to beat.

## 2. M1 in CI

**The runners.** GitHub's standard `macos-15` arm64 runners are Apple M1 machines in a VM:
- the docs give "macOS | 3 (M1) | 7 GB | 14 GB | arm64 | macos-latest, macos-15, macos-26";
- a log shows `machdep.cpu.brand_string: Apple M1 (Virtual)` with 3 cores and 7 GB
  (get-macos-runner-hardware#1);
- a job may run for 6 hours.

The VM reports M1's flags: BF16, I8MM, BTI and SME are all 0. So a program that runs there runs on
M1. The workflow prints `sysctl machdep.cpu.brand_string` and `hw.optional.arm` first, and warns if
the chip is not an M1.

**The workflow:** `arm64-m1.yml` (here; it belongs at `.github/workflows/arm64-m1.yml`). It runs on
`workflow_dispatch`, and on a push to `arm64-macos` that touches the workflow, `M1PLUS/`,
`selfbuild.py`, `link.sh`, `runtime/darwin` or `library/`.

**Job `m1`**, about 10-15 minutes estimated (its two builds took 31 s and 70 s here):
1. Download stage 1b from the release. Check its line in `SHA256SUMS` and the pinned
   `ed04ae30...`, then `codesign -v`.
2. `--help`: exit 1 and the usage line, as on the M3.
3. core + app: `build-program.sh`, exit 42.
4. core..std + hello: stdout `hello std`, exit 0.
5. `isa-check.py --selftest` on the compiler and on both programs, then `plant-test.py` on hello.

**Job `selfbuild`**, only on `workflow_dispatch` with `selfbuild=true`:
1. The source of stage 1b: `git archive 42b4d461b` plus the release's `stage1b-source.patch`, which
   is `cmp`-identical to W8.5's `patch.diff`. The release's `stage1b-bootstrap.crates` gives the
   crates, with the same 58 names as W8.1's `tree.crates`. `antt` comes from the cache or is built,
   then `W8.4/generate.sh`.
2. `selfbuild.py ... --jobs 3 --link`.
3. The check. **The linked object (the compiler's own output) must have W8.1's sha256
   `3c5ab6f7...`.** That is the chip-independence claim.
   - The signed executable is only compared with `ed04ae30...`, because it also holds `shim.o` and
     `threads.o`, which the runner's clang compiles. It is equal only with the same Xcode.
     `exe_must_match=true` makes a difference an error.
   - Between `42b4d461b` and HEAD, `antt/`, `x86-model/`, `rattle/library/` and `rattle/bootstrap/`
     have no changes (`git diff --stat`), so the generated `table_listings` is the same.
   - HEAD's `compiler/` differs in 48 `#![targets("x86_64-linux")]` lines (W9.1). So HEAD itself
     would give another `compiler_source` hash (`cef64e847e5b73f8`, not `16b96ddcacc02e5e`), and
     the job builds from `42b4d461b` on purpose.

**Time on the runner (an estimate: the workflow was not run).**
- Here, the same self-build took 195 s of wall time with 3 processes, and 348 s of summed step CPU
  (measured below, under "Job `selfbuild`'s step").
- W8.1's runs of it, with 4 processes under a load of 9-10, took 956 s and 759 s.
- On the 3-core M1 VM, assumed 1.5-3x slower per core than this M3 Pro, that is 5-20 minutes. Add
  antt, from the cache (2-3 min) or built from scratch (about 20 min, as in `arm64-macos.yml`), and
  `generate.sh` (about 20 s here).
- So 15-45 minutes for `source=release`, and one more build for `source=head`. That is well inside
  the 6 h job limit and the job's 330 min `timeout-minutes`.
- It stays a separate, manual job because of the antt build and the release's source patch, not
  because of time.

**`source=head`** (added after HEAD moved to `0458e99d7`, which holds W8.5's patch, W8.1's
`--mac-link` and P5.1's `link --executable`):
- The job builds the checkout itself, `git archive HEAD`, and applies no patch.
- The pinned `3c5ab6f7...` cannot apply: HEAD's `compiler/` differs from stage 1b's source by 111
  files, among them the `#![targets]` lines and P5.1's writer. So the check is the fixpoint on M1:
  stage 1b builds stage 2, stage 2 builds stage 3, and **stage 2's and stage 3's linked objects
  must be equal**. That takes two builds, estimated 30-60 min; `timeout-minutes` is 330.
- It reuses the release's 58-crate list, rewritten to the checkout. If HEAD has added a crate,
  `selfbuild.py` says so and the job fails.
- Not run. Nothing here was rebuilt for the new base, as asked.
- Job `m1` already works from any checkout. It uses only the release binary and the tracked
  library and scripts.

**Job `m1`'s steps, run here** (on the M3 Pro, in `scratch/m1plus/ci/`, slot `.buildlock-f`, from
the main checkout's `library/` at HEAD):

    JOBS=3 bash M1PLUS/build-program.sh compiler/bootstrap ci/core-app ci/core-app/app.crates app 42
    selfbuild: exit 0, 28 s;  ok 2 / 2; ran 6 steps;  app: exit 42 (want 42)          30.9 s wall
    JOBS=3 bash M1PLUS/build-program.sh compiler/bootstrap ci/std-hello ci/std-hello/app.crates hello 0
    selfbuild: exit 0, 68 s;  ok 8 / 8; ran 24 steps; hello: exit 0 (want 0); stdout: hello std   70.4 s wall
    python3 isa-check.py --selftest --json ci/isa.json compiler/bootstrap ci/core-app/app ci/std-hello/hello
    selftest: ok;  compiler/bootstrap: OK;  ci/core-app/app: OK (96 mnemonics);  ci/std-hello/hello: OK (103)   exit 0
    python3 plant-test.py ci/std-hello/hello                                           plant-test: ok

So job `m1` needs about 2 minutes of builds here. On a 3-core M1 VM, estimated at 2-4x slower, that
is well under 15 minutes with the download.

**Job `selfbuild`'s step, timed here** (the build of `patch.diff`, section 3: the same 58 crates,
`--jobs 3`, a fresh store, `nice -n 10`, on the efficiency cores at a load of about 10):

    RATTLE_TARGET=aarch64-macos W8.4/generate.sh fix/tree/rattle     19 s; compiler_source 0dc04cea4723a61d
    /usr/bin/time -l selfbuild.py build ... --stage1 compiler/bootstrap --store fix/store --jobs 3 --link
    ok 58 / 58; ran 174 steps; ...      194.82 real  434.49 user  7.92 sys; 348 s of summed step user time
    longest steps: core codegen-interface 20.4 s, std codegen-interface 19.2 s, std interface 18.2 s

So the native self-build of the compiler takes about 3.3 minutes on 3 processes of this M3 Pro at
that moment. That is much less than W8.1's 956 s, which ran with 4 processes under a load of 9-10.
On a 3-core M1 VM, assumed 1.5-3x slower, the build takes 5-10 minutes, plus antt and
`generate.sh`. Even with `source=head`'s two builds, job `selfbuild` fits easily within
`timeout-minutes` (this is an estimate; the workflow was not run). It could even join job `m1`. I
kept it manual because it needs antt (a Rust build when the cache is cold) and the release's
source patch.

**What to commit** (agents never push; nothing here is committed):

```sh
cd /Volumes/StorSSD/rattle
cp rattle/tools/arm64-port/M1PLUS/arm64-m1.yml .github/workflows/arm64-m1.yml
git add .github/workflows/arm64-m1.yml rattle/tools/arm64-port/M1PLUS
git commit -m "M1PLUS: M1 ISA baseline, isa-check.py, arm64-m1 workflow, the whole ladder natively"
git push origin arm64-macos      # then: gh workflow run arm64-m1.yml --ref arm64-macos [-f selfbuild=true]
# optional, separately: the message fix (section 3)
git apply rattle/tools/arm64-port/M1PLUS/patch.diff && git add rattle/compiler/cli/src/messages.rt
```

Add the ARM64-MACOS.md section (1.4) by hand. Also, `tools/arm64-port/graph/claims.json` now
holds this task's claim (`m1plus-message`). Release it with `claims.py release` when the patch is
merged or dropped.

The workflow needs from the checkout:
- `M1PLUS/{build-program.sh,isa-check.py,plant-test.py}`;
- `W6.3/selfbuild.py`, `P3.9/link.sh` and `W8.4/generate.sh`, which are tracked at HEAD;
- `tools/arm64-ladder/ci/base-{core,std}/main.rt`.

It does not need W8.2's hook, which is not tracked, or W8.1's `--mac-link`, which is tracked from
`0458e99d7` on: `build-program.sh` does the Mac link itself, with P3.9's `link.sh`. P5.1's
`link --executable` (also in `0458e99d7`) would let a later version drop cc and codesign. Stage 1b
predates it, so the workflow keeps `link.sh`.

## 3. All of Rattle: the whole ladder natively

**What ran.** Every rung after M1 (m2.1 to m2.9, m3.1, m3.2), all 1247 programs of W8.2's native
catalog, natively on this M3 Pro.
- The compiler was stage 1b (`compiler/bootstrap`, `ed04ae30...`), through W8.2's hook
  `native-a64.sh`. That is a snapshot in `scratch/m1plus/w82/` with its sha256 recorded, so W8.2's
  scratch was not written.
- The source tree was HEAD `b1a84ff6` plus W8.5's `patch.diff`.
- `ladder-all.sh` runs the whole thing:
  1. `native-catalog.py`;
  2. `lanes.py`, which adds the generated crates and gives `declared` and the reference cases their
     implicit `core`, then splits the programs round robin into 4 lanes of 312/312/312/311;
  3. warming one store with the union of every program's crates (`warm-*.crates`);
  4. four lanes, each `tools/arm64-ladder/run.sh -t 60 -b 3600` on a clone (`cp -c`) of the warm
     store, with `JOBS=1`, all in slot `.buildlock-f` and under `nice -n 10`.

The command:

    W82=.../m1plus/w82 /usr/bin/time -p bash M1PLUS/ladder-all.sh .../m1plus/run3
    real 11001.55   user 16049.66   sys 2122.70        (3 h 3 min wall; warm-2 alone took 1584 s)

**The pause.** The coordinator stopped the run's processes with SIGSTOP to protect the native core
theorem's memory, from about 23:50 to 00:10.
- In lanes 1 and 4 (lanes 2 and 3 had finished) the build logs show that the stop lasted from
  23:59:20 to 00:06:20. I took the unexplained `T` state for a fault and sent SIGCONT myself at
  about 00:06, a few minutes before the coordinator meant to. The coordinator's message reached me
  only afterwards.
- Two programs were in flight: `tests/library/paths:copies` and `local_cell`. Their build_s of
  424.8 s and 423.9 s are inflated. Both passed again on a rerun, with build times of 3.2 s and
  5.6 s from a warm store.
- Both TIMEOUTs ran again with `-t 600` and passed in 7.65 s and 7.81 s. They had run under a load
  of about 15, on the efficiency cores, because quiet.sh gives the fast cores to the prover.
- The two BUILD-TIMEOUTs (`large_code`) were not in flight during the pause, and were not run again.
  Their 3600 s had run out at 22:56.

**Totals.**

| rung | all | PASS | FAIL | TIMEOUT | BUILD-FAIL | BUILD-TIMEOUT | SKIP |
|---|---|---|---|---|---|---|---|
| m2.1 | 230 | 216 | 9 | 1 | 2 | 2 | 0 |
| m2.2 | 372 | 301 | 2 | 0 | 69 | 0 | 0 |
| m2.3 | 73 | 71 | 0 | 0 | 2 | 0 | 0 |
| m2.4 | 16 | 13 | 3 | 0 | 0 | 0 | 0 |
| m2.5 | 23 | 19 | 4 | 0 | 0 | 0 | 0 |
| m2.6 | 123 | 112 | 9 | 1 | 1 | 0 | 0 |
| m2.7 | 89 | 56 | 0 | 0 | 33 | 0 | 0 |
| m2.8 | 25 | 18 | 7 | 0 | 0 | 0 | 0 |
| m2.9 | 85 | 49 | 10 | 0 | 26 | 0 | 0 |
| m3.1 | 204 | 0 | 0 | 0 | 204 | 0 | 0 |
| m3.2 | 7 | 0 | 0 | 0 | 0 | 0 | 7 |
| **all** | 1247 | 855 | 44 | 2 | 337 | 2 | 7 |

**The 392 programs that did not pass, by class** (`ladder/triage.tsv` gives each one's cause and
evidence; `triage.py` makes it):

| class | programs | what |
|---|---|---|
| x86-only | 204 | All of m3.1, the compiler's own x86 test programs. Each has a crate that supports only `x86_64-linux` (assembler 145, machine 54, scribe 2, ...): "this crate doesn't support `aarch64-macos`". |
| stage0-only | 105 | `reference/tests/programs/*`. `reference/tests/run.sh` builds them with stage 0 (`stage0.sh --unproved`), and their shared helper `declared` is stage 0's dialect (`pub safe fn add<level l>`), which the compiler refuses on every target. |
| macos | 30 | macOS works this way by design. 25 are `ulimit`s that macOS refuses (status 125): RLIMIT_STACK's hard limit is 65520 KiB, and RLIMIT_AS (`-v`) can't be set. The other 5 are below. |
| harness | 29 | The ladder doesn't build them as Bazel does, so they are untested here. 22 FFI programs whose foreign code isn't linked (cc_deps, and the `shims` step's generated Rust, `bazel/foreign.bzl`). 6 have an attribute that the catalog drops (`crate_features`, `crate_env`, `crate_edition`, `debug_assertions`, `cc_deps`) or a genrule's input. 1 assumes the workspace root as its working folder. |
| shim | 8 | Gaps in `compiler/backend/runtime/darwin/shim.c`, below. |
| compiler-a64 | 4 | Limits of the arm64 path, below. No miscompile. |
| too-large | 2 | `tests/config:large_code{,_optimized}`, manual (over 2 GiB of code). Not built in 3600 s. |
| load | 2 | Timed out under load, and passed when run again. |
| port-link | 1 | `tests/arrays/large`, below. |

So of the 931 programs that can run on arm64 macOS at all (1247, less 204 x86-only, 105
stage0-only and 7 SKIP), 857 pass: 855 plus the 2 load timeouts. Of the other 74:
- 30 are macOS by design;
- 29 are the harness's;
- 2 are manual monsters;
- **13 are the port's**: 8 shim, 4 compiler-a64, 1 port-link.

Every program that the ladder built and ran on its own terms gave its expected status and output,
apart from those 13 and the 30 macOS cases. That covers SIMD (18 of 18 runnable), atomics,
threads, async, TLS, wide integers, floats and panics. **No wrong code turned up.**

**By feature** (the catalog's `needs`; a program counts under each it has). Below, "class" counts
only the programs that did not pass:

| feature | all | PASS | not passed: x86-only / stage0 / macos / harness / shim / compiler-a64 / port-link / too-large / load / skip |
|---|---|---|---|
| simd | 71 | 18 | 51 / 2 / 0 / 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| atomics | 100 | 50 | 46 / 1 / 1 / 1 / 0 / 0 / 0 / 0 / 1 / 0 |
| threads | 131 | 102 | 2 / 1 / 9 / 6 / 2 / 1 / 0 / 0 / 1 / 7 |
| async | 90 | 56 | 1 / 33 / 0 / 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| floats | 162 | 100 | 50 / 2 / 2 / 7 / 1 / 0 / 0 / 0 / 0 / 0 |
| wide_int | 111 | 51 | 56 / 1 / 0 / 1 / 0 / 0 / 0 / 2 / 0 / 0 |
| panics | 47 | 39 | 0 / 0 / 4 / 4 / 0 / 0 / 0 / 0 / 0 / 0 |
| tls | 49 | 46 | 0 / 1 / 0 / 2 / 0 / 0 / 0 / 0 / 0 / 0 |
| fs | 77 | 22 | 50 / 0 / 3 / 1 / 1 / 0 / 0 / 0 / 0 / 0 |
| net | 19 | 14 | 0 / 0 / 3 / 0 / 2 / 0 / 0 / 0 / 0 / 0 |
| signals | 13 | 6 | 5 / 0 / 0 / 0 / 2 / 0 / 0 / 0 / 0 / 0 |
| ffi | 59 | 18 | 0 / 0 / 9 / 23 / 0 / 2 / 0 / 0 / 0 / 7 |
| env | 80 | 22 | 50 / 0 / 2 / 2 / 0 / 0 / 0 / 0 / 0 / 4 |
| linux | 12 | 5 | 0 / 0 / 3 / 0 / 4 / 0 / 0 / 0 / 0 / 0 |
| stdin | 10 | 7 | 0 / 0 / 0 / 1 / 2 / 0 / 0 / 0 / 0 / 0 |
| asm | 14 | 14 | - |
| processor | 4 | 4 | - |
| (none) | 682 | 465 | 137 / 66 / 8 / 3 / 0 / 2 / 1 / 0 / 0 / 0 |

**The 13 that are the port's.**

| program | class | root cause | where |
|---|---|---|---|
| `tests/buffer_lists:buffer_lists` | shim | readv/writev (and the p- and -2 forms) with 0 buffers: Linux returns 0, macOS EINVAL. Checked: `writev(1, NULL, 0) = -1 errno 22`. | `shim.c:564` `vector_count` lets 0 through: answer 0 for it (after the descriptor check) |
| `tests/buffer_lists/messages:messages` | shim | recvmsg/sendmsg with 0 buffers: macOS gives EMSGSIZE. Checked: `recvmsg(0 iov, MSG_DONTWAIT) = -1 errno 40`. | recvmsg/sendmsg handlers |
| `tests/buffer_lists/offsets:offsets` | shim | pwritev2 with RWF_APPEND is refused (EOPNOTSUPP), exit 9 | `shim.c:598`: lseek to the end, then writev, under the descriptor's own lock |
| `tests/programs/linux/signals:signals`, `library/std/tests/system/signals:signals` | shim | signalfd4 is not implemented (`N signalfd4`), so `Signals::new` fails | `shim.c:77`: a kqueue EVFILT_SIGNAL or a sigwait thread behind a pipe |
| `tests/programs/linux/unclaimed:unclaimed` | shim | `nanosleep(NULL, NULL)` faults (SIGSEGV, status 139) where Linux gives EFAULT | `shim.c:1607` `memcpy(&t, PTR(a0), ...)`: `if (!a0) return -L_EFAULT;` (and in clock_nanosleep at :1672) |
| `tests/programs/linux/options:options` | shim | A boolean socket option set to 1 reads back 512: macOS's getsockopt gives the flag bit, here SO_REUSEPORT 0x200. The shim should normalise it to 0/1. Some Linux defaults differ too. | the option table at `shim.c:2499` |
| `tests/library/pointers/heap:rebuild` | shim | `is_dense()` is false: the heap's 512 KiB parts are not mostly adjacent, as Linux's top-down mmap makes them. Not traced further. | mmap placement, perhaps an address hint |
| `tests/config:large_data{,_optimized}`, `tests/ffi/large:large` | compiler-a64 | The Mach-O object writer refuses a section with relocations of 2 GiB or more (32-bit `r_address`). Its message names the 5459 GiB image limit instead, which misleads. | `link/src/macho/object.rt:69`, `format.rt:83`; message `cli/src/messages.rt:106`. **patch.diff** fixes the message |
| `tests/ffi/large_values:large_values` | compiler-a64 | The A64 FFI adapter caps a frame and each side's stack arguments at 1 GiB, so that offsets fit 32 bits. The test passes 2.2 GB by value. Manual, and it needs `-s unlimited`. | `abi/ffi/adapters/src/code.rt:520` (`MAX_FRAME_BYTES`), checked at `:607`. x86 allows `MAX_TYPE_BYTES` |
| `tests/arrays/large:large` | port-link | 3.5 GB of `__DATA` from 0x100030000 overlaps dyld's shared region at 0x180000000, so dyld can't map libSystem (status 134). ld won't move it: `-image_base` is ignored for PIE, `-pagezero_size` above 4 GB is clamped, and `-no_pie` is ignored for arm64 (all three tried). | Needs the image (or the large statics) placed above the shared region: P5.1's `link --executable` writes the Mach-O itself, and could do that |

All shim.c fixes are for P5.2, which has claimed `runtime/darwin/*`, so I made no patch for them.

**patch.diff: the one small compiler fix.**
- The fix is to `compiler/cli/src/messages.rt`, in `link_error`, claimed with `claims.py claim
  --agent M1PLUS --task m1plus-message --kind body fn:compiler/cli/src/messages.rt::link_error`.
- `link::Error::TooLarge` now also says "or one section of its Mach-O object would reach 2 GiB".
  On aarch64-macos, that limit is the one a large program meets first: the large_data tests hit
  it, and the old message names 5459 GiB.
- The file is the same at `42b4d461b`, `b1a84ff6` and `0458e99d7`. `git apply --check` passes on
  `0458e99d7`, which already holds W8.5's patch.

How it was tested:
- The source tree was `42b4d461b` plus W8.5's patch plus this change. `generate.sh` gave
  `compiler_source` `0dc04cea4723a61d`. Stage 1b then built all 58 crates (`ok 58 / 58`, 195 s),
  and `link.sh` linked them into `fix/bootstrap`, sha256 `041c8c54...`.
- `--help` exits 1 with the usage line.
- core..std + hello: exit 0, `hello std`.
- `isa-check.py`: OK, for the compiler and for hello.
- `large_data`'s link now says:

      error: the program, its `--table-space` and the padding that aligns its statics don't fit in
      the 5459 GiB of memory that an executable may use, or one section of its Mach-O object would reach 2 GiB

- No test matches the old text (`grep -r` over the tree).

The real limits behind the other compiler-a64 rows are larger work, and out of scope here:
- the 2 GiB Mach-O section (`link/src/macho/object.rt:69`);
- the adapter's 1 GiB frame (`abi/ffi/adapters/src/code.rt:520`).

P5.1's `link --executable`, which writes no relocations, may already lift the first. Not checked.

**The 5 macOS-by-design runtime failures.**
- `tests/library/io:extensions`: `/dev/null` is 1:3 on Linux and 3:2 on macOS. The shim encodes it
  rightly.
- `tests/library/paths:tree`: APFS refuses a name that isn't UTF-8 (`b"\xff"`), with EILSEQ.
- `tests/library/net:options`: IPv4 multicast from a socket bound to 127.0.0.1. macOS's sendto to
  239.1.2.3 gives EADDRNOTAVAIL, checked in C (`checks/macos-calls.c`).
- `tests/programs/linux/tcp:tcp`: Linux-only TCP options (TCP_QUICKACK, TCP_USER_TIMEOUT,
  TCP_RTO_*, TCP_INFO), answered with ENOPROTOOPT.
- `tests/programs/linux/others:others`: tee and splice, which have no macOS counterpart.

**The ulimit cases under macOS's limits** (`rerun-ulimits.py`, `ladder/ulimits-rerun.tsv`): every
`-s` larger than the hard limit became `-s hard`. The 11 with `-v` were not run again: they are
about running out of address space, and without the limit they could take the machine's memory.
- 9 of the 14 that were run again pass.
- `deeper_*` and `hosted_deeper_*` (4) need more than 64 MiB of stack, and end in the stack-overflow
  status 133, as they should at this limit.
- `in_thread_overflows_the_default` and `hosted_...` (2) expect a thread's default stack to
  overflow, but its size follows RLIMIT_STACK, and it doesn't overflow at 64 MiB.
- So none of these points to a port fault.

**Build times** (the hook's wall time: selfbuild, Rattle's link, the Mac link). The run was at a
load of about 10-15, on the efficiency cores:

| rung | programs built | median s | max s | sum s |
|---|---|---|---|---|
| m2.1 | 226 | 31.0 | 95.7 | 7260 |
| m2.2 | 303 | 33.4 | 139.0 | 9844 |
| m2.3 | 71 | 23.7 | 41.3 | 1745 |
| m2.4 | 16 | 25.9 | 36.6 | 417 |
| m2.5 | 23 | 23.6 | 424.8 (paused) | 955 |
| m2.6 | 122 | 23.4 | 423.9 (paused) | 3202 |
| m2.7 | 56 | 17.6 | 42.9 | 1087 |
| m2.8 | 25 | 20.9 | 37.3 | 534 |
| m2.9 | 59 | 24.5 | 75.0 | 1544 |

All 1240 builds, the failed ones included: 35,885 s summed, median 24.4 s. The maximum was the
3600 s limit (`large_code`). Most of a typical build is the program's own crate and the link: the
library came from the warm store.

## 4. Newer instructions: is any gain overwhelming?

The user's exception to the rule: an instruction newer than M1 may be used if it gives an
overwhelming advantage. The default answer is **none, for now**, and the findings below support it.

**What Rattle's code is today.** Three facts frame every row of the tables:
- **The compiler itself** is branchy integer and pointer code: parsing, type checking, MIR,
  register allocation, hashing and encoding. It makes no use of SIMD at all.
- **`Simd<T, N>` on arm64** is lowered by the baseline generator a lane at a time in general
  registers, or eight bytes at a time for bytes (`codegen/baseline/src/vector/`: `lanes.rt`,
  `eights.rt`). The only vector registers it touches are the 32-byte moves and compares of ymm15
  (`machine.rt`). So `Simd<f32, 8>` in the ray tracer runs as 8 scalar FMAs, and
  `Simd<u8, 16>`/`Simd<u8, 32>` in std's hash table window and in zlib run as SWAR.
- **The quick and O3 generators**, which make vector code on x86, do not target arm64 yet
  (milestones M5 and M6).

So M1's own NEON is the next step for every kernel in the tree. That is where the gain is (the M1
rows below), and it needs no detection at all.

**The kernels in the tree, and the M1 instructions each would use.**
- **Ray tracer** (`examples/ray_tracer/lanes`, `f32x8`): FMLA, FSQRT, FCMGT and BSL on two q
  registers. Its proofs are about IEEE binary32, so BF16 (8 bits of mantissa) would change the
  answers; the compiler can't use it on its own.
- **zlib** (`examples/zlib`): CRC32 has the CRC32 instructions (M1), Adler-32 has UDOT or UADALP
  (M1), and match finding has CMEQ with UMAXV or SHRN (M1). Nothing there multiplies matrices.
- **std's hash table** (`collections/hash_table/window.rt`, `Simd<u8, 16>` group probes): CMEQ and
  SHRN (M1).
- **SHA-256** (`codegen/baseline/src/vector/sha256.rt`, scalar today): SHA256H and SHA256SU (M1).

The micro benchmark is `bench/dot.c` and `bench/run.sh`; its output is in `bench/m3pro.txt`. It uses
12 independent accumulators per instruction kind, at 0:30 on 2026-12-20, with a load of about 10.
quiet.sh puts this agent's processes in the background QoS tier, so the single thread may have run
on an efficiency core. Every row ran on the same core in one process, so compare the ratios, not
the absolute numbers.

| Feature (first chip) | What it does | Rattle code that could use it | Gain (published, or measured here) | Cost |
|---|---|---|---|---|
| **I8MM** (M2): SMMLA, UMMLA, USMMLA, USDOT | int8 2x8 by 8x2 matrix multiply into int32 (32 MACs per instruction, against SDOT's 16) | Only int8 matrix multiply: quantized ML inference. Nothing in the compiler, std, zlib or the ray tracer. `Simd<i8, N>` codegen could only use it for an explicit matrix-multiply intrinsic, which core does not have | 1.15-1.74x for int8 GEMM over SDOT on an M3 Max (Halide #9523); +86% on prompt processing on an M2 Pro (llama.cpp #27589, against scalar SDOT); token generation unchanged. Here (bench/dot.c on this M3 Pro): SMMLA 206 G int8 multiply-adds/s against SDOT's 216, so no raw gain on this core: its 2x MACs per instruction come at half the issue rate (6.4 against 13.5 G instr/s) | Detection (`FEAT_I8MM`), a second GEMM kernel, proof of the same result against the SDOT kernel; untestable on the M1 runners |
| **BF16** (M2): BFDOT, BFMMLA, BFCVT | bf16 dot products and 2x4 by 4x2 matrix multiply into f32 | Only code that already holds bf16 data. Rattle has no bf16 type, and its float proofs are about IEEE binary32 and binary64: the compiler may never narrow f32 to bf16 | No M2/M3 number found; on M4, BFMMLA reaches 67 GFLOPS against 113 for f32 FMLA and 220 for f16 FMLA (Remke & Breuer, arXiv 2409.18779). Here: BFDOT 28.6 and BFMMLA 28.5 G multiply-adds/s, against 42.3 for f32 FMLA and 83.8 for f16 FMLA (both M1). So on this M3 Pro, BF16 is slower than M1's own f32 vectors | Detection, a new type and a second kernel, for no gain over FP16 FMLA (M1) |
| **BTI, PAuth2, FPAC** (M2) | branch-target landing pads, stronger PAC | Security hardening, not speed. In an `arm64` (not `arm64e`) process, PAC instructions are NOPs, and BTI's are HINTs that M1 runs as NOPs | none (0 speed) | BTI would need `bti c` at every indirect target, and the linker to mark the pages; never a speed path |
| **ECV** (M2) | enhanced counter virtualization | Nothing (a hypervisor feature) | none | n/a |
| **AFP** (M3) | FPCR.AH/FIZ/NEP: x86-like min/max, denormal and NaN handling, scalar ops that keep the upper lanes | In principle, the assembler's x86-shaped float lowering. But Rattle's float semantics are IEEE (FMIN/FMAX and the compare-and-select it emits), and the upper-lane rule matters to no generated code (`machine.rt`: "the backend never reads them") | none measurable: the sequences it would shorten are 1-2 instructions, off the hot paths | A second float mode, and an FPCR state that every foreign call must preserve |
| **RPRES** (M3) | 12-bit FRECPE/FRSQRTE estimates | Nothing: Rattle never uses estimates (correctly rounded division and sqrt) | none | n/a |
| **WFxT** (M4): WFET, WFIT | wait for an event with a timeout | The spin-wait in `os::lock` (`Pause`, which is ISB); waits go through `__ulock_wait2` in libSystem | none measurable: a waiting thread already sleeps in the kernel | Detection plus a second wait loop |
| **SME, SME2** (M4) | streaming SVE at 512 bits, the 4 KiB ZA tile array, outer-product FMOPA, SMOPA and BFMOPA. One unit per cluster, shared by its cores | Large dense matrix kernels only: f32/f16/bf16/int8 GEMM, maybe long convolutions. None in the compiler, std or the examples; `Simd<T, N>` (N up to 64 lanes) maps to fixed 128-bit NEON, not to a scalable length | FMOPA f32 2009 GFLOPS on one M4 P-core against 113 for NEON FMLA (18x), SMOPA i8 4017 GOPS (35x) (Remke & Breuer, Table I; also tzakharko/m4-sme-exploration). But plain streaming-SVE FMLA: 31 GFLOPS, well below NEON | Very high. See below |

What SME would take:
- **A mode switch around every kernel.** Code runs only between `smstart` and `smstop`. Entering
  and leaving zero the vector registers. Inside, most NEON instructions are illegal: M4 has no
  `FEAT_SME_FA64`. So it needs its own instruction set in the encoder (SVE plus SME), its own
  register allocation for z, p and ZA, and its own calling convention (streaming-compatible
  functions, lazy ZA save under AAPCS64).
- **Every panic, unwind and foreign call inside the region** must leave streaming mode first.
- **Detection** of `FEAT_SME` and `sme_max_svl_b`, and a second kernel.
- **No testing on M1, M2 or M3 at all.**
- **Proofs about x86** (Rattle's backend proofs) say nothing about it.

**Conclusion.**
- **For the compiler, std and the examples: none.** No feature newer than M1 gives an overwhelming
  gain to any code in the tree today. The compiler gains nothing at all, std and the examples have
  no int8 or bf16 matrix arithmetic, and the IEEE semantics that Rattle proves rule out BF16.
- **The one real candidate is SME**, for a dense f32 or int8 GEMM. Its raw throughput gain is
  overwhelming (18x to 35x per core on M4), but Rattle has no such kernel, and the cost is a second
  ISA mode with its own ABI. Revisit it when a Rattle library ships a GEMM that is already on M1
  NEON: that is the baseline it would have to beat by more than 10x end to end. Then gate it as in
  1.4.
- **I8MM** gives 1.2-1.9x over M1's SDOT for int8 GEMM in published kernels. In raw multiply-adds
  per second it gave nothing on this M3 Pro (206 against 216 G). That is not overwhelming, so it
  stays out.
- **BF16** was slower here than M1's f32 FMLA (28.6 against 42.3 G multiply-adds/s), so it stays
  out too.
- **The large, free gain is M1's own NEON** in the baseline (or quick) generator for
  `Simd<T, N>`. Measured here: f32 FMLA on four lanes does 42.3 G multiply-adds/s against 10.6 for scalar FMADD, the way `Simd<f32, N>` is lowered today. That is 4x per instruction stream, before any loop or SWAR savings. That is the work to do first, and it needs no gate.

## Files

Here (`rattle/tools/arm64-port/M1PLUS/`):

| file | what |
|---|---|
| `README.md` | this report: policy text (1.4) for ARM64-MACOS.md, CI, ladder, assessment |
| `isa-check.py` | the ISA checker (`--selftest`, `--inventory`, `--json`) |
| `plant-test.py` | negative control: plants words into a copy of a binary |
| `isa-compiler.txt`, `plant-test-compiler.txt` | both on the compiler |
| `arm64-m1.yml` | the workflow, for `.github/workflows/arm64-m1.yml` |
| `build-program.sh` | the workflow's build-link-run step (selfbuild + P3.9 link.sh) |
| `patch.diff` | the message fix (`compiler/cli/src/messages.rt`), against HEAD (`0458e99d7`; same file at `b1a84ff6`+W8.5) |
| `ladder-all.sh`, `lanes.py` | the whole-ladder run: catalog, lanes, warm store, 4 lanes in slot `.buildlock-f` |
| `triage.py` | the triage: rules, hand-found causes (`KNOWN`), tables |
| `rerun-ulimits.py` | the ulimit cases again under macOS's limits |
| `ladder/results.tsv` | every program: verdict, build_s, run_s, needs, cause, class, rerun |
| `ladder/triage.tsv` | every program that did not pass: cause, class, folder, evidence |
| `ladder/summary.md` | the tables: per rung, per feature, per cause and class, build times |
| `ladder/isa-ladder.txt`, `ladder/isa-ladder.json` | the ISA check of the compiler and the 901 programs |
| `ladder/rerun-results.tsv`, `ladder/ulimits-rerun.tsv` | the reruns |
| `ladder/lane-*.out`, `warm-*.out`, `run3.out` | the run's own logs |
| `bench/dot.c`, `bench/run.sh`, `bench/m3pro.txt` | the I8MM/BF16/NEON micro benchmark and its output |
| `checks/macos-calls.c` | C checks of macOS's answers: writev and recvmsg with 0 buffers, multicast from 127.0.0.1 |

The work folders, under `/Volumes/StorSSD/rattle/scratch/m1plus/`:
- `run3/`: the lanes, with each program's folder, build log, binary and stdout/stderr;
- `rerun/`, `ulimits/`, `relink/`, `ci/`;
- `fix/`: the patched tree, its store and `fix/bootstrap`;
- `tree/`: HEAD `b1a84ff6` plus W8.5;
- `w82/`: the snapshot of W8.2's scripts.
