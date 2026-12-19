#!/opt/homebrew/bin/bash
# for-musl-mac.sh: bootstrap/for-musl.sh for a cross build on the Mac. Two changes:
# - Build scripts (rustc runs without --target) stay programs of the Mac, linked by its own cc: for-musl.sh
#   makes them musl programs, which an x86-64 Linux machine runs and this one can't (no emulation).
# - The pinned nightly's rust-lld for aarch64-apple-darwin looks for libLLVM.dylib in rustlib/.../lib, where
#   rustup doesn't put it (it is in the toolchain's lib/). DYLD_FALLBACK_LIBRARY_PATH names that folder.
#   Homebrew's bash, not /bin/bash: macOS drops DYLD_* variables when it starts a protected binary.
export DYLD_FALLBACK_LIBRARY_PATH=$HOME/.rustup/toolchains/nightly-2026-08-15-aarch64-apple-darwin/lib
[[ " $* " == *" --target"* ]] || exec "$@"
# antt words its linker option for a C compiler.
exec "${@/#link-arg=-Wl,/link-arg=}" -Clinker=rust-lld
