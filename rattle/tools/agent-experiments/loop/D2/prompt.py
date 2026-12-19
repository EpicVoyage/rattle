"""D2: the shared prompt prefix, the per-branch suffixes (bodies, repairs, behaviour tests), the
output constraint, and parsing. Generalizes arm D's prompt.py to any Task and two chat formats.

Every branch's text is prefix + suffix, with the prefix byte-identical across branches, so SGLang's
radix cache serves it once. A repair branch's text is its parent's whole text + its answer + a new
user turn, so a branch forked from a branch also shares that branch's tokens.

Formats:
  chatml   Qwen3-Coder (non-thinking): <|im_start|>role ... <|im_end|>
  harmony  gpt-oss: <|start|>role<|message|> ... <|end|>; the model answers in an analysis channel
           and then a final channel; only the final channel is parsed and carried into repairs.
"""

import re

SYSTEM = (
    "You are an expert Rust programmer writing code in Rattle, a Rust-like systems language. "
    "You answer with code only, in the exact format you are asked for."
)

FORMAT = """# How to answer

The concept above is fixed: its types, fields, signatures, doc comments and contracts do not change.
Each of its {n} functions has the stub body `{{ todo!() }}`. I will ask you for the body of one function
at a time, or for test cases of one function.

For a body, answer with exactly ONE fenced code block and nothing else:

```rattle
{{
    ...
}}
```

- The block is ONLY what replaces that function's `{{ todo!() }}`: it starts with `{{` and ends with the
  matching `}}`. Do not repeat the doc comment, attributes, signature or contract. Write no text
  outside the block.
- Do exactly what the function's doc comment says (its "Body:" paragraph is a good plan). Call only
  the crate functions it lists under "Calls:" (or none), and any `std` method that compiles.
- Add no new items outside the body, no `use` lines and no `mod` lines. A body may name std items by
  path, e.g. `core::cmp::Ordering::Less`.
- No `todo!`, `panic!`, `unwrap()`, `expect()`, `unreachable!` or `assert!`, no unchecked overflow and
  no unchecked index: nothing may panic or misbehave on any input.
- The body is spliced into the concept and checked with `check.sh` (the type and borrow checker).
"""

TESTS_ASK = """Write {k} small test cases for `{name}`, from its doc comment and the spec alone (not from any body).

Each test case is ONE fenced ```rattle block holding only the body `{{ ... }}` of a function
`fn() -> bool` that returns `true` exactly when `{name}` behaves as specified on one concrete input.
The tests are compiled inside the crate, so they may call private functions and use private fields.

- Pick inputs whose right answer you can work out by hand with certainty, including edge cases the doc
  comment names (empty, zero, `u64::MAX`, the boundaries, the error cases). Work the expected result
  out exactly; a wrong expected value is worse than no test.
{hint}
- No printing, no `unwrap()` or `expect()` (use `match` / `if let`), no `use` lines.

Answer with the {k} blocks one after another and nothing else."""


KVMAP_HINT = """- Build what you need with the crate's own functions (e.g. `KvMap::new()` and `insert`) or by
  writing the struct's fields directly.
- Compare with `==` only on types that derive `PartialEq` (integers, `bool`, `Option<u64>`,
  `ParseError`, `Tie`, `&str`, `(u64, u64)`); for a `String` compare `s.as_str() == "..."`; for a
  `Result` holding a type without `PartialEq`, use `match`."""

GENERIC_HINT = """- Build what you need with the crate's own functions or by writing a struct's fields directly. The
  test is spliced into the file (module) of `{name}`, so it sees that file's `use` lines and private
  items; name items of other modules by path (`crate::value::Table`).
- Compare with `==` only on types that derive `PartialEq` in the concept (integers, `bool`, `&str`, and
  the concept's types that say `PartialEq`); for a `String` compare `s.as_str() == "..."`; for a value
  without `PartialEq`, use `match` or `if let`."""


class ChatML:
    name = "chatml"

    def prefix(self, user):  # the user turn is left open
        return f"<|im_start|>system\n{SYSTEM}<|im_end|>\n<|im_start|>user\n" + user

    def end_user(self, text):
        return text + "<|im_end|>\n<|im_start|>assistant\n"

    def turn(self, answer, user):
        """After an answer: close it, a new user turn, open the next answer."""
        return answer + "<|im_end|>\n<|im_start|>user\n" + user + "<|im_end|>\n<|im_start|>assistant\n"

    def final(self, text):  # the part of the output that holds the answer
        return text

    def carry(self, text):  # what of an answer goes into the next turn
        return text


class Harmony:
    """gpt-oss's harmony format, written as raw text (special tokens as text: the tokenizer maps them)."""
    name = "harmony"

    def __init__(self, effort="low"):
        self.effort = effort

    def prefix(self, user):
        sys = ("<|start|>system<|message|>You are ChatGPT, a large language model trained by OpenAI.\n"
               "Knowledge cutoff: 2024-06\nCurrent date: 2026-12-19\n\n"
               f"Reasoning: {self.effort}\n\n"
               "# Valid channels: analysis, commentary, final. Channel must be included for every message.<|end|>")
        dev = f"<|start|>developer<|message|># Instructions\n\n{SYSTEM}<|end|>"
        return sys + dev + "<|start|>user<|message|>" + user

    def end_user(self, text):
        return text + "<|end|><|start|>assistant"

    def final(self, text):
        m = text.rsplit("<|channel|>final<|message|>", 1)
        if len(m) == 2:
            t = m[1]
        else:  # no final channel (cut off): no answer
            t = ""
        for stop in ("<|return|>", "<|end|>", "<|call|>"):
            t = t.split(stop)[0]
        return t

    def carry(self, text):
        return self.final(text)

    def turn(self, answer, user):
        # harmony: earlier turns keep only the final message (the analysis is dropped)
        return ("<|channel|>final<|message|>" + self.final(answer) + "<|end|>"
                + "<|start|>user<|message|>" + user + "<|end|><|start|>assistant")


def fmt_for(name):
    return Harmony() if name == "harmony" else ChatML()


def build_user(task):
    spec = task.spec.read_text().strip() if task.spec else ""
    crib = task.crib.read_text().strip() if task.crib else ""
    files = "".join(f"# The concept: `{f}` with stub bodies\n\n```rattle\n{t.strip()}\n```\n\n"
                    for f, t in task.files.items())
    return ("# The spec\n\n" + spec + "\n\n" + crib + "\n\n" + files
            + FORMAT.format(n=len(task.names)).strip() + "\n\n")


class Prompts:
    def __init__(self, task, fmt):
        self.task, self.fmt = task, fmt
        self.prefix = fmt.prefix(build_user(task))

    def body(self, name):
        return self.fmt.end_user(f"Write the body of `{name}`.")

    def tests(self, name, k):
        hint = KVMAP_HINT if self.task.crate == "kvmap" else GENERIC_HINT.format(name=name)
        return self.fmt.end_user(TESTS_ASK.format(name=name, k=k, hint=hint))

    def repair(self, name, answer, errors):
        return self.fmt.turn(answer, f"check.sh failed on this body of `{name}`:\n\n```\n{errors.strip()}\n```\n\n"
                             f"Write the body of `{name}` again, fixed, in the same format (one ```rattle block, "
                             "only the `{ ... }` that replaces `{ todo!() }`).")


# ------------------------------------------------------------------------------------- constraint

BANNED = ["unwrap", "expect", "panic", "todo", "unimplemented", "unreachable", "assert", "assert_eq"]
IDENT_CHARS = [chr(c) for c in range(ord("a"), ord("z") + 1)] + [chr(c) for c in range(ord("A"), ord("Z") + 1)] \
    + [str(d) for d in range(10)] + ["_"]


def _cls(chars):
    return "[" + "".join(chars) + "]"


def ident_except(words):
    """A regex for [A-Za-z0-9_]+ except exactly the given words (a trie, complemented)."""
    trie = {}
    for w in words:
        node = trie
        for ch in w:
            node = node.setdefault(ch, {})
        node["$"] = True
    anyc = _cls(IDENT_CHARS)

    def rx(node, root):
        kids = sorted(k for k in node if k != "$")
        alts = []
        rest = [c for c in IDENT_CHARS if c not in kids]
        if rest:
            alts.append(_cls(rest) + anyc + "*")
        for k in kids:
            alts.append(k + rx(node[k], False))
        body = "(" + "|".join(alts) + ")"
        # the identifier may end here unless this node ends a banned word (or is the root)
        if not root and not node.get("$"):
            body += "?"
        return body

    return rx(trie, True)


def body_regex(words=BANNED):
    """One ```rattle block holding `{ ... }`, in which no identifier is one of `words`. Identifiers
    are maximal runs of [A-Za-z0-9_], each followed by a non-identifier character, so a banned word
    cannot be spelled as two pieces. No backtick inside the block."""
    ident = ident_except(words)
    other = "[^A-Za-z0-9_`]"
    return r"```rattle\n\{(" + other + "|" + ident + other + r")*\}\n```"


# ---------------------------------------------------------------------------------------- parsing

FENCE = re.compile(r"```[a-zA-Z]*[ \t]*\n(.*?)```", re.S)


def parse_block(answer):
    """The body block of one answer, or None (arm D's rules: the first fenced block; a repeated
    signature is cut off before the first line that is just `{`)."""
    m = FENCE.search(answer)
    text = m.group(1) if m else answer
    return _block(text)


def _block(text):
    text = text.strip("\n")
    if not text.strip():
        return None
    lines = text.split("\n")
    s = text.strip()
    if not s.startswith("{"):
        idx = next((i for i, l in enumerate(lines) if l.strip() == "{" or l.rstrip().endswith("{")
                    and re.match(r"\s*(pub )?fn ", l)), None)
        if idx is None:
            return None
        if lines[idx].strip() != "{":  # `fn f() -> bool {` on one line
            lines = ["{"] + lines[idx + 1:]
        else:
            lines = lines[idx:]
        s = "\n".join(lines).strip()
    if not s.endswith("}"):
        return None
    return dedent_block(s)


def parse_blocks(answer):
    """All fenced blocks of an answer, as body blocks (None dropped)."""
    out = []
    for m in FENCE.finditer(answer):
        b = _block(m.group(1))
        if b is not None:
            out.append(b)
    return out


def dedent_block(s):
    lines = s.split("\n")
    if len(lines) == 1:
        return s
    first, last, mid = lines[0].strip(), lines[-1].strip(), lines[1:-1]
    inner = [l for l in mid if l.strip()]
    ind = min((len(l) - len(l.lstrip(" ")) for l in inner), default=0)
    body = [("    " + l[ind:]) if l.strip() else "" for l in mid]
    return "\n".join([first] + body + [last])


def normalize(block):
    """For self-consistency votes: comments dropped, all whitespace runs collapsed."""
    if block is None:
        return None
    t = re.sub(r"//[^\n]*", "", block)
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r" ?([{}()\[\];,.:=<>+\-*/&|!?]) ?", r"\1", t)


if __name__ == "__main__":
    import task as T

    t = T.default_task()
    p = Prompts(t, ChatML())
    print(len(p.prefix), "chars in the prefix")
    rx = body_regex()
    print(len(rx), "chars in the regex")
    cre = re.compile(rx)
    good = "```rattle\n{\n    match self.values.get(i) { Some(v) => *v, None => 0 }.unwrap_or(1)\n}\n```"
    bad = "```rattle\n{\n    self.values.get(i).unwrap()\n}\n```"
    bad2 = "```rattle\n{\n    assert_eq!(1, 1);\n}\n```"
    ok2 = "```rattle\n{\n    let todos = 1; let unwrapped = 2; let x = assert_x;\n}\n```"
    print(bool(cre.fullmatch(good)), bool(cre.fullmatch(bad)), bool(cre.fullmatch(bad2)), bool(cre.fullmatch(ok2)))


def body_ebnf(words=BANNED):
    """The same language as body_regex, as an EBNF grammar (xgrammar): the trie as rules."""
    trie = {}
    for w in words:
        node = trie
        for ch in w:
            node = node.setdefault(ch, {})
        node["$"] = True
    rules = []
    cnt = [0]

    def cls(chars):
        return "[" + "".join(chars) + "]"

    def rule(node, root):
        cnt[0] += 1
        name = f"n{cnt[0]}"
        kids = sorted(k for k in node if k != "$")
        alts = []
        rest = [c for c in IDENT_CHARS if c not in kids]
        if rest:
            alts.append(cls(rest) + " tail")
        for k in kids:
            alts.append(f'"{k}" ' + rule(node[k], False))
        if not root and not node.get("$"):
            alts.append('""')
        rules.append(f"{name} ::= " + " | ".join(alts))
        return name

    top = rule(trie, True)
    head = [
        'root ::= "```rattle\\n{" body "}\\n```"',
        "body ::= (other | ident other)*",
        f"ident ::= {top}",
        "tail ::= [A-Za-z0-9_]*",
        "other ::= [^A-Za-z0-9_`]",
    ]
    return "\n".join(head + rules[::-1])
