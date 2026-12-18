# backend-a64: interfaces for wave 2 (P1.4-P1.9)

This note fixes what the six M1 packages share. Section 0 lists where it departs from PLAN.md. If
code and this note disagree, the note wins until P1.10 changes both. Names are AnTT names in
`RattleMiniA64` (mounted as `RattleMini`). `Register`, `Condition`, `Instruction`, `Access`,
`Transfer`, `Offset` always mean the types in `RattleMiniA64.A64.Instructions`. `Width`
(`Bits8`..`Bits64`) and `byte_count` stay the x86 spec types from `Rattle.assembler.specs`, because
Words, Objects and Arithmetic use them.

## 0. Decisions that refine PLAN.md and wave 1

1. **The register map is the plan's main-compiler map**, also in stage 1 (section 2). x6 (Rax) holds
   results and call targets. x0-x5 hold arguments. So a system-call stub needs no register moves.
2. **Temporaries stay below sp** (256 bytes, as on x86). Plan.size and Frames do not change. This
   is safe because word code never calls, stage 1 installs no signal handler, and C code runs only
   inside runtime routines, never in the middle of a word.
3. **Code size must not depend on places or offsets** (section 1). The survey compiles everything
   with `anywhere` (every item at 0, start 0). Every form that encodes an item offset, `start` or
   `here` therefore has a fixed size.
4. **Function code has no relocations.** Items are reached as image base (from [x29-8]) plus a
   fixed 2-instruction offset. Each function's prologue gets the image base with one `adrp`.
5. **Runtime code uses only `WordLow` relocations.** That is the one kind that
   `Rattle.object.specs.Code.fill` gets right for A64: it writes `target - place` into a 4-byte
   word. Section 6.4 shows how.
6. **start.c fills in the pointers**, not Start, before it calls the image. dyld has already
   zeroed the thread locals.
7. **The module is `A64.antt`; `X64.antt` is deleted.** A parent module may import a sibling that
   imports the parent's child; I checked this with antt in scratch/w2-iface/cyc.
8. **Runtime.reserve = 65536** (x86: 4112). The shim's deepest frame is 16.5 KiB, plus libSystem.

## 1. Rules every package follows

- All machine code is 4-byte words: `emit i` gives `piece 4 w`. Every `Code` an A64 module makes
  has `size_of % 4 = 0`. Padding is zero bytes (`udf #0`). Items start 16-aligned.
- **Size invariance.** Fixed-size forms are required for any value that comes from `places`, an
  item offset, `start` or `here`: `set_offset`, `image_base`, `branch_at`, `call_at`,
  `branch_if_at` and WordLow literals. Variable-size forms (`set_number`, `add_offset`,
  `load_from`/`store_into` offsets, `jump_if`) may only take values that depend on the MIR and the
  frame plan alone. `is_valid` should not depend on places either; an out-of-reach branch is the
  only allowed exception.
- **x16 and x17 are scratch.** Any emitter may clobber them, so nothing keeps a value in them across
  another emitter's code. The Code helpers clobber only their destination register, x16 and x17,
  and they **never change NZCV**. Nothing may sit between a compare and its `jump_if` except
  flag-free code.
- Never touch x18, x19-x26 (only Start, after saving them) or v8-v15. Never write the result of an
  instruction to sp unless sp stays 16-aligned.
- `A64/Instructions.antt`, `Encoding.antt` and `Golden.antt` are frozen. Only P1.4 may add to
  them, additively (new constructors plus their `encode` clauses at the end), and it must then
  rerun `python3 -I /Volumes/StorSSD/rattle/scratch/P1.3/compare.py`. Others must use what exists.
  For example, a literal load is `adr` + `ldrsw` (Transfer `Ldrs Size64 Bytes4`).
- `src/Source.antt` is an alias of `bootstrap/backend/src/Source.antt` (mounted as `RattleMiniX86`),
  not a copy (P1.10). reference/stage0 mounts bootstrap/backend as its own RattleMini whatever BACKEND
  is, so the program `Whole` has the x86 backend's `Source` type; a record of the same text here would
  be another type and `first_need Whole` would not check. stage0-cache.sh hashes the x86 Source.antt
  for every backend, so one base WORK serves both.

## 2. Stage-1 register convention

| A64 | x86 name in ported code | Role |
|---|---|---|
| x0-x5 | Rdi Rsi Rdx Rcx R8 R9 | arguments 0-5 (`word_register i` = x_i); working registers |
| x6 | Rax | accumulator; function and routine result; call target for `blr`/`br` |
| x7 | R10 | working register |
| x8 | R11 | result address at a call; the prologue stores it at [x29-16] |
| x9-x15 | – | extra temporaries inside one word, command or routine; never live across a call |
| x16, x17 | – | scratch (section 1); x16 also carries `sp - frame` in the prologue |
| x18 | – | never (Apple platform register) |
| x19-x26 | – | never used by image code; preserved for C |
| x27 | R15 | stack limit: the lowest sp a prologue may set (stack_low + reserve) |
| x28 | R14 | thread pointer: 0 on the main thread (locals sit at their image addresses) |
| x29 | Rbp | frame pointer |
| x30 | – | link register; saved by every prologue and by routines that call |
| sp | Rsp | always 16-aligned |
| v0-v7, v16-v31 | Xmm0-7 | floats (P2.1); v16/v17 are scratch for `cnt`/`addv` |

The x86 working set {rax rcx rdx rsi rdi r8 r9 r10} becomes {x6 x3 x2 x1 x0 x4 x5 x7}. Words that
are not chains may clobber all of these plus x9-x17 and NZCV. They never clobber x8, x18-x30 or sp.

Conditions after `cmp a, b` (`subs`): Equal→Eq, NotEqual→Ne, Below→Lo, AboveOrEqual→Hs, Above→Hi,
BelowOrEqual→Ls, Less→Lt, GreaterOrEqual→Ge, Greater→Gt, LessOrEqual→Le, Sign→Mi, NotSign→Pl,
Overflow→Vs, NoOverflow→Vc. A64 C is "no borrow" after a subtract, but "carry" after an add. So
`adds`/`adcs` and `subs`/`sbcs` chains work as x86 add/adc and sub/sbb do. The exception: x86
"Below" after an ADD (carry set) is A64 **Hs**. Float conditions (after fcmp) belong to P2.1.

## 3. Code.antt (P1.4): words, labels-by-distance, places

Unchanged and still exported: `Code`, `Parts` (`of_size bytes_in both need failure`), `piece`,
`mention`, `invalid`, `size_of`, `is_valid`, `bytes_before`, `bytes_of`, `mentions_before`,
`merged`, `longest_piece`, `ahead_of`, `before`, `parts_of`, `◌++◌`, `nothing`, `concat`,
`given`, `number_in`. Removed: every x86 form (`fits`, `by_spec`, `quickly`, `Lead`, `in_memory`,
the x86 `above`/`below`, and so on). There are no label objects. As on x86, every jump is a byte
distance computed from the sizes of the `Code` between, so callers' arithmetic does not change.

```
emit         : Instruction → Code                 -- piece 4 w, or invalid if it doesn't encode
assemble     : List Instruction → Code
access_of    : Width → Access                     -- Bits8 ↦ Bytes1 … Bits64 ↦ Bytes8
pub record Place : Type 0 where { pub base : Register; pub offset : ℤ }
above below  : Register → (offset : ℕ) → Place    -- base + offset, base - offset
further      : Place → ℕ → Place
set_number   : Register → ℕ → Code   -- rd = n % 2^64; load_constant, 1-4 words (value-sized)
set_offset   : Register → ℕ → Code   -- movz+movk lsl 16, always 8 bytes; invalid unless n < 2^32
add_offset   : (rd rn : Register) → ℤ → Code   -- rd = rn + k; rd/rn may be SP; 0-2 add/sub imm
                                     -- when |k| < 2^24, else set_number x17 |k| and add/sub (UXTX form if SP)
point_to     : Register → Place → Code                -- add_offset rd base offset ("lea")
load_from    : Width → (rt : Register) → Place → Code  -- zero-extends into x rt
store_into   : Width → Place → (rt : Register) → Code  -- rt ∉ {x16, x17}
  -- form: Unsigned (0 ≤ off, scaled, < 4096·size), else Unscaled (-256..255),
  --       else add_offset x16 base off, then [x16, #0]
jump         : (distance : ℕ) → Code    -- b distance+4 (4 bytes); distance counts from the jump's END
jump_if      : Condition → (distance : ℕ) → Code  -- b.cond (4 bytes) if distance+4 < 2^20,
                                                  -- else b.!cond #8; b distance+4 (8 bytes)
jump_back    : (distance : ℕ) → Code    -- b (4 - distance); target = end - distance; distance ≥ 4
jump_size jump_if_size : ℕ              -- both 4; add jump_if_size by hand only for short jumps
branch_at    : (here target : ℕ) → Code  -- b target-here, 4 bytes, ±128 MiB (image offsets)
call_at      : (here target : ℕ) → Code  -- bl, 4 bytes
branch_if_at : Condition → (here target : ℕ) → Code  -- always 8: b.!cond #8; b target-(here+4)
image_base   : Register → (here : ℕ) → Code  -- adrp rd, #-(here/4096), 4 bytes: rd = image base
```
Every jump form is `invalid` unless its distances are multiples of 4 and in reach. `here` is the
image offset of the first byte of the form itself.

## 4. A64.antt (P1.5): Words → A64

The file keeps its three `pub mod` lines and adds the generator. P1.5 deletes `X64.antt`, removes
`pub mod X64` from `Lib.antt`, and changes `Control.antt`'s one import to
`from RattleMiniA64.A64 use jump_if_zero`. Exports (x86 `Address` becomes `Place`; the A64
`Register` and `Condition` replace the x86 ones):

```
Target : Type 0 = Register → (depth : ℕ) → Code
is_working : Register → Bool                -- x0-x7
temporary  : (depth : ℕ) → Place           -- below SP (8·depth + 8)
spill      : (depth : ℕ) → Code            -- stur x6; invalid if 8·depth+8 > temporary_bytes
reload     : Register → (depth : ℕ) → Code
small_number : Word → Option ℕ ;  displacement : Binary → Word → Option ℕ
depth_of : Word → Option ℕ ;  frame_address : Word → Option Place   -- base X29
is_chain : Word → Bool
mod _ (places : Places) where
  item_address : Register → Item → Code     -- mention; ldur r,[x29,#-8]; set_offset x17 off;
                                            -- add r,r,x17 (always 16 bytes)
  into     : Word → Target                  -- result in the register; must be X6 unless is_chain
  based    : Word → Register → (depth : ℕ) → Option (Code × ℕ)
  compared : Word → (depth : ℕ) → Option (Code × Condition)  -- the condition: the word is zero
  word_code    : Word → (depth : ℕ) → Code  -- into word X6
  jump_if_zero : Word → (depth distance : ℕ) → Code  -- jumps `distance` past its end if zero
```
Contract of `into w r d`: if `is_chain w`, it writes only r, x16, x17 and NZCV, so Commands can
compute a chain after the other registers are already set. Otherwise r = X6 and it may clobber the
working set (section 2). `thread_pointer` is `mov r, x28`. `below n` and `above n` are x29 ∓ n.
Loads zero-extend. Shift amounts are taken mod 64 (lslv does this). `multiply_high` is umulh.
`leading_zeros` is clz, `trailing_zeros` is rbit+clz, `count_ones` is fmov d16 + cnt + addv
+ fmov, and all three give 64 for 0. `divide`/`remainder` are udiv/msub. Tests give 0/1 (`cset`).
`compare_bytes` gives -1/0/1 as a 64-bit word.

Harness (P1.5 owns `tools/a64-harness/`; P1.6 adds files only under
`tools/a64-harness/commands/`): `build.sh OUT` builds `OUT/runword`. Then
`runword WORDS [xN=V | xN=@mem+K]...` reads whitespace-separated words (decimal or 0x hex) from the
file WORDS, appends `ret`, and runs them in MAP_JIT memory (`pthread_jit_write_protect_np`,
`sys_icache_invalidate`). Before the run: x29 points into a 1 MiB stack with [x29-8] = the address
of `@mem` (a zeroed 1 MiB buffer), sp = x29 - 4096, x27 = the stack's bottom + 64 KiB, x28 = 0.
After the run it prints `xN=0x…` for x0-x17 and `nzcv=0x…`. `--dump K:LEN` prints `@mem` bytes in
hex.

## 5. Commands.antt and Streams.antt (P1.6)

Exports kept with their types (Register = A64): `Wanted`, `locate : Register → Word → Wanted ×
Place`, `jump_over : (distance : ℕ) → Code` (used by Control) and, under `mod _ (places : Places)`,
`in_registers`, `copying` and `command_code : Command → Code` (used by Calls and Control). Streams
exports `Way`, `bytes_up`, `words_up`, `all_up`, `all_down` and `all_filled` (`words_up` moves 8-byte
chunks; `spread` uses it for 8 ≤ size < 16, because `all_up` moves 16 at once and would read bytes of
the copy before they are written). Their register contract: they
write x2 bytes at x0, copying from x1 or filling with the bytes of x6 (Rdx, Rdi, Rsi, Rax). Down
loops start with x0/x1 past the end. They may use x3, x9-x15 and post-index or ldp/stp forms. Unlike x86 (rdx = 0), they leave x2 at
the remainder minus the chunk, not 0; nothing reads x2 afterwards.
`command_code` may clobber x0-x7, x9-x17 and NZCV, and never x8 or x18-x30.
`store`/`store_long`/`copy` go through `locate` (x0 for `to`, x1 for `from`), `load_from` and
`store_into`. Commands.antt drops its own `further`, `plus`, `widest`-on-Address and uses Code's.

## 6. Calls.antt and Frames.antt (P1.7); Floats/Atomics stubs (P1.7)

### 6.1 Frame (Frames.antt: same numbers, comments say x29)
```
x29+16+8k   stack argument 6+k (the caller stored it at its sp+8k)
x29+8       saved x30          x29+0   saved x29 of the caller    (stp x29,x30,[sp,#-16]!)
x29-8       image base (image_depth = 8)
x29-16      result address from x8 (result_depth = 16)
x29-24..-64 incoming x0..x5: spare_depth i = 24 + 8i
x29-64-…    homes from first_home = 64, then storage and constant copies, down to plan.limit
sp+8k       outgoing stack arguments; sp = x29 - plan.size (plan.size % 16 = 0, unchanged)
sp-8·d-8    A64.antt temporaries (temporary_bytes = 256), never live across a call
```
### 6.2 Sequences (exported names and types as today; Register = A64)
- `prologue places plan parameters start`, with sizes measured, never assumed:
  `add_offset x16 SP -(plan.size+16)`; `cmp x16, x27`; `branch_if_at Lt here Overflow` (the
  signed check, as x86 `Less`); `stp x29,x30,[sp,#-16]!`; `mov x29, sp`; `mov sp, x16`;
  `image_base x16 here`; `stur x16,[x29,#-8]`; `stur x8,[x29,#-16]`; then `stur x_i,
  [x29,#-(24+8i)]` for i < min(parameters, 6); then `receive_all` through `command_code`.
- `leave` = `mov sp, x29; ldp x29, x30, [sp], #16; ret`. `return_code` = `put X6 it ++ leave`
  for word results, and writes through [x29-16] for others.
- `call_code plan target passed result` = `word_code target` (into x6); for i < 6, `put x_i`; for
  i ≥ 6, `put X9 it ++ store_into Bits64 (above SP (8(i-6))) X9`; then
  `point_to X8 (below X29 result.depth)`; `blr x6`. `put` writes only its register, x16 and x17.
  `keep_result` stores x6.
- `put r (word_at d)` = `load_from Bits64 r (below X29 d)`; `address_at d` = `point_to`;
  `a_number n` = `set_number`.
- `go_to item` = `word_code (address_of item)`; `br x6`. `stub start` = `mention Overflow` and
  `branch_at start Overflow`: exactly 4 bytes, valid with `anywhere`.
- New export `word_register : ℕ → Register` (0..5 ↦ X0..X5), which replaces
  `Rattle.x64_refinement.specs.Convention.word_register`. `padded` may still come from Convention.
### 6.3 Floats.antt and Atomics.antt
These keep every exported name and type that Control imports: `float_code`, `load_code`,
`update_code` (still takes the x86 `LockedOp`), `exchange_code`, `fetch_code` and `fence_code`.
In M1 their bodies give `none`, or `invalid` for `fence_code`, so a function that uses them becomes
a stub. `fence_code = emit (Dmb Ish)` is allowed. They must not import x86 emitters. P2.1 fills them
in later.

## 7. Container (P1.8): layout, header, link

**Layout** (all 16384-aligned). The header page is 16384 bytes. Directory.antt gets
`pub header_bytes : ℕ = 16384`, `Pointers ↦ 16384`, `rodata = 16384 + in_pages pointers`,
`marker_offset PointersStart = 16384`, `PointersEnd = 16384 + sizes.pointers` and
`LocalsAlign = 16384`. `in_pages n = (n/16384+1)·16384` stays as P1.2 made it. Then
`text = rodata + in_pages rodata`, `data = text + in_pages text`, `bss = data + in_pages data`,
`tables = bss + in_pages bss`, `locals = tables + 16384` and `end = locals + in_pages locals`. The
assemble.sh awk must give the same numbers. It takes the page from `BACKEND` (`page=16384` for
backend-a64, else 4096) for `pages()`, the `rodata = page + …` start and the `+ page` tables page.
The x86 path must stay byte-identical.

**Header page** (Header.antt: `header_page : Sizes → (entry : ℕ) → List ℕ`, exactly 16384 bytes;
the ELF headers are gone). Little-endian u64s at image offset 0. The first 40 bytes are P1.1's:
```c
struct rattle_image_header {    // container/image.h (P1.8); the rest of the page is zero
  char magic[8];                // "RATTLEA6"
  uint64_t entry;               //  8: offset of Runtime Start
  uint64_t data;                // 16: start of Data; text.bin = [0, data), r-x
  uint64_t bss;                 // 24: end of the file; data.bin = [data, bss), rw
  uint64_t end;                 // 32: end of the image; zero-fill [bss, end), rw
  uint64_t pointers;            // 40: PointersStart = 16384
  uint64_t pointers_end;        // 48: PointersEnd; 24-byte entries (where, 8, target)
};
```
**Link** (variant b, NOTE.md, with all three gotchas kept). `container/link.sh FLAT OUT [X]` reads
the header from FLAT and splits it into text.bin and data.bin. It builds `zero.o`
(`-DZERO_SIZE=end-bss`, empty `__RATTLE_TEXT,__image` first, `.zerofill __RATTLE_DATA,__zero,…,14`),
`start.o` (`clang -arch arm64 -Wall -Werror -O2 -c container/start.c`) and `shim.o` (the same
flags, `compiler/backend/runtime/darwin/shim.c`). Then it links `zero.o start.o shim.o` with
`-sectcreate`, `-segprot` rx/rw, `-segaddr __RATTLE_TEXT X`, `-segaddr __RATTLE_DATA X+data` and
`-sectalign …,0x4000`, where X = 0x110000000 by default and end < 0x180000000 - X. After the link
it checks with `otool -l` that the `__RATTLE_DATA` vmaddr minus the `__RATTLE_TEXT` vmaddr equals
data, and that `codesign -v OUT` passes (ld's ad-hoc signature; do not patch the file afterwards).
assemble.sh ends with `bash "$here/backend-a64/container/link.sh" executable "$output"` instead of
`mv` when BACKEND=backend-a64.

## 8. Runtime entry contract (P1.9: start.c and Runtime.antt)

### 8.1 start.c `main(argc, argv, envp, apple)`, in order
1. Find base = `segment$start$__RATTLE_TEXT`. Check the magic, `base % 16384 = 0`,
   `segment$start$__RATTLE_DATA - base = data` and `segment$end$__RATTLE_DATA - base ≥ end`. On a
   failed check, write a message to fd 2 and `exit(99)`.
2. Pointers: for each entry e in [base+pointers, base+pointers_end), step 24, set
   `*(uint64_t *)(base+e[0]) = base+e[2]`. Check that e[1] = 8 and that e[0] lies in [data, bss).
3. `signal(SIGPIPE, SIG_IGN)`.
4. Inputs: copy the strings into one fresh mmap region: the list `argv… NULL envp… NULL`, then
   the argument strings and then the environment strings, each NUL-terminated and contiguous. Then
   build `uint64_t in[6]`: [0] the first byte of the argument strings, [1] the first byte of the
   environment strings (the end of the argument strings), [2] the end of all strings, [3] &list[0]
   (argv), [4] [3] + 8·(argc+1) (envp), [5] [4] + 8·(envc+1). This is
   `logic/descriptions/src/Io/Inputs.antt` `input_bounds`, the layout that x86 Start stores in static
   2001.
5. Stack: S = `RATTLE_STACK_BYTES` (if set), else 64 MiB, rounded up to 16384. mmap S + 16384,
   with the lowest 16384 bytes PROT_NONE. stack_low = map + 16384 and stack_top = stack_low + S.
6. `static void *table[2] = { rattle_linux_call, rattle_linux_syscall };` (from shim.h; new slots
   may only be appended). Then `exit(((int (*)(const uint64_t *, void *const *, char *, char *))
   (base + entry))(in, table, stack_top, stack_low));`.

### 8.2 Runtime Start (A64, an AAPCS64 function: x0 = in, x1 = table, x2 = stack_top, x3 = stack_low)
Start saves x19, x20, x27, x28, x29 and x30 on the C stack (`stp …,[sp,#-48]!`), `mov x29, sp` and
`mov x19, sp`. It writes Settings[0] = &Settings + 128, [8] = table_space, [16] = x2 - x3 and
[64] = x1, and copies in[0..5] into static 2001 (`bounds_symbol`, Zeroed 48 8). Then it sets
`sp = x2`, `x27 = x3 + reserve`, `x28 = 0` and `x29 = 0`, and calls main with `blr` through a
literal. After main it does `and w0, w6, #0xff`, `mov sp, x19`, restores and returns. main's u8
is in x6. A program that calls exit_group leaves through the shim's `_exit`.

**Settings** (Runtime Settings, Zeroed (128 + table_space) 8, in bss): 0 tables ptr, 8 tables
size, 16 stack size, 24 vDSO clock (stays 0), **64 the shim table pointer**, 112/120 cached
stacks. The x86 runtime leaves 32-104 unused.

### 8.3 Routines: exports `reserve = 65536`, `table_space = 4096`, `runtime_definitions` (type unchanged)
Called by `call_code`: arguments in x0-x5, result in x6. A routine may clobber x0-x18, x30 (after
saving it), NZCV and v0-v7/v16-v31. It must keep x19-x29 and sp. C code runs on the Rattle stack
below sp, and `reserve` guarantees it room. sp is 16-aligned at the call. A SystemCall routine for
`(number, narrow)` (from `routine_for`, Linux x86-64 numbers):
```
mov w_i, w_i  for each i with bit i of narrow set   -- the x86 ClearsIfOdd
stp x29,x30,[sp,#-16]! ; mov x29,sp ; movz x6,#number
adr x16,L ; ldrsw x17,[x16] ; add x16,x16,x17      -- &Settings, through the literal L
ldr x16,[x16,#64] ; ldr x16,[x16,#0] ; blr x16      -- table[0] = rattle_linux_call
mov x6,x0 ; ldp x29,x30,[sp],#16 ; ret
L: .word 0    -- relocation { offset = L; field = WordLow; target = Symbol.Runtime Settings }
```
- Panic = `udf #0`, Overflow = `brk #0`, IgnoreAction = 32 zero bytes (unused).
- MapPages(x0 size) gives x6 = the address or 0. It calls mmap through linux number 9 with
  0x22, -1, 0, and the size rounded up to 16384.
- UnmapPages(x0, x1) calls munmap (11) with the size rounded up to 16384. RemapPages gives
  x6 = 0. Spawn fails as the x86 SpawnCode does when clone fails.
- Wait(x0 addr, x1 expected, x2 has_timeout, x3 ns) and Wake(x0 addr, x1 count) use futex 202, as
  the x86 WaitCode/WakeCode do, and sched_yield 24 for a zero timeout. report(x0, x1) is pwritev2
  (328) of one iovec on fd 2. report's iovec and Wait's timespec live in the routine's own 32-byte
frame at [x29+16], not below sp, because the shim is C and runs below sp.

### 8.4 Literals (the only relocation)
To get the address of symbol S: `adr x16, L; ldrsw x17, [x16]; add x16, x16, x17`. L is a 4-byte
word of the same routine, with relocation `record { offset = L; field = WordLow; target = S }`. The
linker writes S - L there, and the targets reach ±2 GiB. Pools go after the routine's last
`ret`/`br`. Start uses this for Settings, Static 2001 and `main` (`Symbol.Function offset`). The
sizes do not depend on `main` (the survey passes `Symbol.Function 0`). Definitions keep passing
`is_linkable`: align 1, size > 0, no pointers, and relocations inside the code.

## 9. Packages: files and exports

| Pkg | Owns (only these) | Must provide | Light tests to run |
|---|---|---|---|
| P1.4 | src/Code.antt; additive edits to src/A64/{Instructions,Encoding,Golden}.antt | section 3 exactly | `antt nf` of `jump`/`jump_if` (short, and over 2 MiB), `branch_if_at`, `load_from`/`store_into` at offsets -256, 255, 32760, 2^20, -2^20, and `add_offset` with SP; words → `.inst` → `clang -c` → `otool -tv` |
| P1.5 | src/A64.antt, delete src/X64.antt, src/Lib.antt (X64 line), src/Control.antt (the import line), tools/a64-harness/ | section 4 | harness: one case per Word constructor (number, each load width, each Unary and Binary, choose, long_quotient/remainder, compare_bytes, item_address) |
| P1.6 | src/Commands.antt, src/Streams.antt, tools/a64-harness/commands/ | section 5 | harness: overlapping move_bytes both ways and fill/spread of 0-33 bytes, against memmove/memset; copy ≤ 64 and > 64 |
| P1.7 | src/Statements/{Calls,Floats,Atomics}.antt, src/Frames.antt | section 6 | `antt nf` of the prologue (plan.size 64 and 2^25), call_code with 8 arguments, leave and stub → otool; `stub anywhere 0` is 4 bytes |
| P1.8 | src/Linker.antt, src/Linker/{Directory,Header}.antt, bootstrap/assemble.sh, container/{image.h,zero.s,link.sh} | section 7 | link.sh on a hand-made FLAT whose entry is `mov w0,#42; ret` (link.sh takes `START_C=` to use P1.1's b/stub.c until start.c lands) → exit 42, codesign -v, otool distance; `start_of` of a sample Sizes % 16384 = 0; the x86 awk output unchanged |
| P1.9 | src/Runtime.antt, delete src/Runtime/Drafts.antt (and its `pub mod`), src/Program.antt (only if needed), container/start.c | section 8 | start.c with a hand-made image (checks, pointer fill, inputs record dumped by a test Start, exit code); `antt nf` of `runtime_definitions` sizes with main at 0 and at 2^20 (equal); write(99) → -9 via the shim in C |

Paths under `container/` are relative to `bootstrap/backend-a64/`. Survey.antt, Linker/Slots.antt,
Linker/Quick.antt, Source.antt, Data, Objects, Operands, Simple, Arithmetic and the other modules
have no owner and must not change. If one of them must change, write that down in your result for
P1.10 instead.

## 10. Working in parallel

- Before your dependencies land, check against a scratch copy:
  `cp -cR bootstrap/backend-a64 /Volumes/StorSSD/rattle/scratch/w2-<id>/backend-a64`. Rewrite its
  mounts to absolute paths: `sed -i 's|"\.\./\.\./|"/Volumes/StorSSD/rattle/rattle/|'
  antt-project.json`. Paste the signatures of sections 3-6 as placeholder bodies (`invalid`,
  `none`, `nothing`), and use a private `ANTT_CACHE_DIR` there. Write your real file first as the
  exported names with placeholder bodies, then fill them in.
- The whole tree checks only after all six land: `antt check -j 4 bootstrap/backend-a64/src`
  (P1.10). Any stage0 run (T1-T3, P1.10) is HEAVY and takes the `.buildlock`, JOBS=4.
- Report exactly which tests ran and what they printed; write "not run" with the reason otherwise.
