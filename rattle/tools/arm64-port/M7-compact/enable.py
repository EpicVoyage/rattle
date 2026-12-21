# SPDX-License-Identifier: Apache-2.0
"""Opt in inside build-native's fresh archive, before generating the compiler source hash."""
from pathlib import Path
import sys


def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"unexpected baseline source around {old!r}")
    return source.replace(old, new)


def enable(backend):
    # The shared backend also builds for x86. Keep its sources and the x86 proof
    # names intact there. Rattle feature switches only apply to .rs inputs.
    function = backend / "codegen/baseline/src/function.rt"
    text = function.read_text()
    begin = text.index("fn compile_with<'a>(")
    end = text.index("    let always_starts =", begin)
    signature = text[begin:end]
    attempt = once(signature, "fn compile_with", "fn compile_attempt")
    attempt = once(attempt, "    scratch: &mut Scratch,", "    scratch: &mut Scratch,\n    compact: bool,")
    wrapper = """    match compile_attempt(id, function, layouts, signatures, proved_only, way, scratch, true) {
        Err(Refusal::LargeCode) => {
            compile_attempt(id, function, layouts, signatures, proved_only, way, scratch, false)
        }
        other => other,
    }
}

"""
    text = once(text, signature, signature + wrapper + attempt)
    text = once(text, "} = scratch.take();", "} = scratch.take_mode(compact);")

    scratch = backend / "codegen/baseline/src/scratch.rt"
    buffers = once(scratch.read_text(), "        let Some(mut buffers) = self.buffers.take() else {",
        """        self.take_mode(false)
    }

    pub(crate) fn take_mode(&mut self, compact: bool) -> Buffers {
        let Some(mut buffers) = self.buffers.take() else {""")
    buffers = once(buffers, "body: Assembler::new(),",
                   "body: if compact { Assembler::new_compact() } else { Assembler::new() },")
    buffers = once(buffers, "buffers.body.clear();", "buffers.body.reset_mode(compact);")

    # Recycled bodies must not carry the previous function's policy into thunks.
    assembler = backend / "arm64/assembler/src/assembler.rt"
    asm = once(assembler.read_text(), "    pub fn clear(&mut self) {", """    pub fn reset_mode(&mut self, compact: bool) {
        self.clear();
        self.compact = compact;
    }

    pub fn clear(&mut self) {""")
    function.write_text(text)
    scratch.write_text(buffers)
    assembler.write_text(asm)


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve()
    if not (work / "tree.crates").is_file() or (work / "tree/.git").exists():
        raise SystemExit("expected a fresh build-native archive")
    enable(work / "tree/rattle/compiler/backend")
