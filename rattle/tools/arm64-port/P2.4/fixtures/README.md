# Output of the native stage-1 compiler, run where it can run

`app-exit42.x86_64.elf` is what the stage-1 compiler, built natively on the Mac by stage0
(P2.4, an arm64 Mach-O), wrote for `fn main() -> u8 { 42 }` on library/core: `interface`,
`codegen-interface` and `object` of core and of the app, then `link --unproved`. This stage 1
still emits x86-64 Linux (P3.10 swaps in the A64 assembler), and the Mac may not run x86 code
(no emulation), so `.github/workflows/stage1-x86.yml` runs it on GitHub's x86-64 Linux runner:
it must exit 42. Two independent runs on the Mac (P2.4's and a second one) wrote the same bytes.
