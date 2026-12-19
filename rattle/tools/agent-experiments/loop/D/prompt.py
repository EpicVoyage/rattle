"""Arm D: the shared prompt prefix, the per-branch suffixes, splicing and parsing.

The prefix is raw ChatML text (Qwen3-Coder's template), so that every branch's request starts with
exactly the same bytes and therefore the same tokens: SGLang's radix cache then serves the prefix
once, and each branch only prefills its short suffix.

    prefix = <system> + <user: TASK.md + crib + concept + format rules + "\n\n"
    suffix(fn) = "Write the body of `fn`." + <end user> + <assistant start>
"""

import os
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
# EXP1_DIR: exp1's harness (TASK.md, check.sh, eval.sh, skeleton/); KVMAP_CONCEPT: arm C's concept, reused.
# (Originally scratch/exp1 and scratch/exp1/arms/C/concept/kvmap/src/lib.rt.)
EXP = pathlib.Path(os.environ.get("EXP1_DIR", HERE.parent.parent / "exp1"))
CONCEPT = pathlib.Path(os.environ.get("KVMAP_CONCEPT", EXP / "concept-C/kvmap/src/lib.rt"))

# The 16 stubs, in the concept's order: (display name, the `fn NAME(` to look for).
FUNCS = [
    ("resolve_tie", "resolve_tie"),
    ("parse_number", "parse_number"),
    ("parse_pair", "parse_pair"),
    ("push_decimal", "push_decimal"),
    ("KvMap::new", "new"),
    ("KvMap::lower_bound", "lower_bound"),
    ("KvMap::upper_bound", "upper_bound"),
    ("KvMap::find", "find"),
    ("KvMap::insert", "insert"),
    ("KvMap::get", "get"),
    ("KvMap::remove", "remove"),
    ("KvMap::len", "len"),
    ("KvMap::range_count", "range_count"),
    ("KvMap::merge", "merge"),
    ("KvMap::parse_pairs", "parse_pairs"),
    ("KvMap::format_pairs", "format_pairs"),
]
NAMES = [n for n, _ in FUNCS]

SYSTEM = (
    "You are an expert Rust programmer writing code in Rattle, a Rust-like systems language. "
    "You answer with code only, in the exact format you are asked for."
)

FORMAT = """# How to answer

The concept above is fixed: its types, fields, signatures, doc comments and contracts do not change.
Each of its 16 functions has the stub body `{ todo!() }`. I will ask you for the body of one function
at a time.

Answer with exactly ONE fenced code block and nothing else:

```rattle
{
    ...
}
```

- The block is ONLY what replaces that function's `{ todo!() }`: it starts with `{` and ends with the
  matching `}`. Do not repeat the doc comment, attributes, signature or contract. Write no text
  outside the block.
- Do exactly what the function's doc comment says (its "Body:" paragraph is a good plan). Call only
  the crate functions it lists under "Calls:" (or none), and any `std` method that compiles.
- Add no new items outside the body, no `use` lines and no `mod` lines. A body may name std items by
  path, e.g. `core::cmp::Ordering::Less`.
- No `todo!`, `panic!`, `unwrap()`, `expect()`, `unreachable!` or `assert!`, no unchecked overflow and
  no unchecked index: nothing may panic or misbehave on any input.
- The body is spliced into the concept and checked with `check.sh` (the type and borrow checker).
"""

SERIAL_FORMAT = """Write the bodies of ALL 16 functions, one after another, in this order:
{order}.

For each function, write a line `### NAME` (the name exactly as in that list), then exactly one
fenced ```rattle block that holds only what replaces its `{{ todo!() }}`, in the format above. Write
nothing else."""


def chatml(role: str, text: str) -> str:
    return f"<|im_start|>{role}\n{text}<|im_end|>\n"


def build_prefix() -> str:
    task = (EXP / "TASK.md").read_text()
    crib = (HERE / "crib.md").read_text()
    concept = CONCEPT.read_text()
    user = (
        "# TASK.md (the spec)\n\n" + task.strip() + "\n\n"
        + crib.strip() + "\n\n"
        + "# The concept: `src/lib.rt` with stub bodies\n\n```rattle\n" + concept.strip() + "\n```\n\n"
        + FORMAT.strip() + "\n\n"
    )
    # The user turn is left open: each branch's suffix ends it.
    return chatml("system", SYSTEM) + "<|im_start|>user\n" + user


def end_user(text: str) -> str:
    return text + "<|im_end|>\n<|im_start|>assistant\n"


def fork_suffix(name: str) -> str:
    return end_user(f"Write the body of `{name}`.")


def serial_suffix() -> str:
    order = ", ".join(f"`{n}`" for n in NAMES)
    return end_user(SERIAL_FORMAT.format(order=order))


def repair_turn(name: str, answer: str, errors: str) -> str:
    """What a failing branch appends: its own answer, then the checker's message, then a new turn."""
    return (answer + "<|im_end|>\n" + "<|im_start|>user\n"
            + f"check.sh failed on this body of `{name}`:\n\n```\n{errors.strip()}\n```\n\n"
            + f"Write the body of `{name}` again, fixed, in the same format (one ```rattle block, only the "
            + "`{ ... }` that replaces `{ todo!() }`).<|im_end|>\n<|im_start|>assistant\n")


def serial_repair_turn(answer: str, failures: dict) -> str:
    parts = []
    for name, err in failures.items():
        parts.append(f"### {name}\n\n```\n{err.strip()}\n```")
    names = ", ".join(f"`{n}`" for n in failures)
    return (answer + "<|im_end|>\n<|im_start|>user\n"
            + "check.sh failed on these bodies (each was checked alone, spliced into the concept):\n\n"
            + "\n\n".join(parts) + "\n\n"
            + f"Write the bodies of {names} again, fixed, in the same format: for each a line `### NAME` "
            + "and one ```rattle block. Write only those.<|im_end|>\n<|im_start|>assistant\n")


# ---------------------------------------------------------------------------------------------- parsing

FENCE = re.compile(r"```[a-zA-Z]*[ \t]*\n(.*?)```", re.S)


def parse_block(answer: str):
    """The body block of one answer, or None. Takes the first fenced block; strips a repeated
    signature if the model wrote one (everything before the first line that is just `{`)."""
    m = FENCE.search(answer)
    text = m.group(1) if m else answer
    text = text.strip("\n")
    if not text.strip():
        return None
    lines = text.split("\n")
    s = text.strip()
    if not s.startswith("{"):
        # A full function was given: keep from the first line that is only `{`.
        idx = next((i for i, l in enumerate(lines) if l.strip() == "{"), None)
        if idx is None:
            return None
        lines = lines[idx:]
        s = "\n".join(lines).strip()
    if not s.endswith("}"):
        return None
    return dedent_block(s)


def dedent_block(s: str) -> str:
    """`{` and `}` at column 0, the inside re-indented by 4 from its least indent."""
    lines = s.split("\n")
    if len(lines) == 1:
        return s
    first, last, mid = lines[0].strip(), lines[-1].strip(), lines[1:-1]
    inner = [l for l in mid if l.strip()]
    ind = min((len(l) - len(l.lstrip(" ")) for l in inner), default=0)
    body = [("    " + l[ind:]) if l.strip() else "" for l in mid]
    return "\n".join([first] + body + [last])


HEAD = re.compile(r"^###\s*`?([A-Za-z_:]+)`?\s*$", re.M)


def parse_serial(answer: str) -> dict:
    """`### NAME` + block, for each function the answer has."""
    out = {}
    heads = list(HEAD.finditer(answer))
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(answer)
        name = h.group(1)
        if name not in NAMES:
            short = [n for n in NAMES if n.split("::")[-1] == name]
            if len(short) == 1:
                name = short[0]
            else:
                continue
        out[name] = parse_block(answer[h.end():end])
    return out


# --------------------------------------------------------------------------------------------- splicing

def _stub_span(src: str, fn: str):
    """(start, end, indent) of the `{ todo!() }` block of `fn NAME(` in src."""
    m = re.search(r"^( *)(pub )?fn " + re.escape(fn) + r"\(", src, re.M)
    if not m:
        raise KeyError(fn)
    indent = m.group(1)
    stub = re.compile("^" + indent + r"\{\n\s*todo!\(\)\n" + indent + r"\}", re.M)
    s = stub.search(src, m.end())
    if not s:
        raise KeyError(fn + " (no todo stub)")
    return s.start(), s.end(), indent


def splice(src: str, bodies: dict) -> str:
    """Replace the stubs of the functions in `bodies` (display name -> block) in `src`."""
    fns = dict(FUNCS)
    spans = []
    for name, block in bodies.items():
        if block is None:
            continue
        a, b, ind = _stub_span(src, fns[name])
        text = "\n".join((ind + l) if l.strip() else "" for l in block.split("\n"))
        spans.append((a, b, text))
    for a, b, text in sorted(spans, reverse=True):
        src = src[:a] + text + src[b:]
    return src


if __name__ == "__main__":
    p = build_prefix()
    print(len(p), "chars in the prefix")
    src = CONCEPT.read_text()
    for name, fn in FUNCS:
        _stub_span(src, fn)
    print("all 16 stubs found")
