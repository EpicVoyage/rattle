# SPDX-License-Identifier: Apache-2.0
"""Add the optional native strength reduction to an already staged Quick build."""
from pathlib import Path
import sys

tree = Path(sys.argv[1]).resolve() / "tree"
if (tree / ".git").exists() or not (tree / "rattle/tools/release/build-native.sh").is_file():
    raise SystemExit("expected a native build archive")
backend = tree / "rattle/compiler/backend"
encoder = backend / "codegen/quick/src/encode.rt"
source = encoder.read_text()
needle = """            self.copy_word(width, to, from);
            self.native.emit(Instruction::Imul(rd, Source::Imm(value as i32)));"""
if source.count(needle) != 1:
    raise SystemExit("review Quick product_by")
encoder.write_text(source.replace(needle, """            if from.scale == DIRECT
                && let Some(rs) = leaf_register(from.base)
                && self.native.scaled_product(width, rd, rs, value)
            {
                return;
            }
""" + needle))
with (backend / "arm64/assembler/src/assembler.rt").open("a") as out:
    out.write(Path(__file__).with_name("product.rt").read_text())
