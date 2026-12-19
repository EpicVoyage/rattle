#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
"""listings.py LIB_RT: parses the generated table_listings crate (the text that Print.antt writes) into
Python values, for the checks in check-listings.py. A value is a tuple (name, args...) or, for
`Address { base, offset }`, ('Address', base, offset); bare names are strings, numbers ints."""
import re, sys

TOKEN = re.compile(r"\s*(0x[0-9A-Fa-f]+|-?\d+|[A-Za-z_][A-Za-z_0-9]*|&\[|[()\[\]{},:;=&])")

def tokens(text):
    pos = 0
    out = []
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            if text[pos:].strip() == "":
                break
            raise ValueError("bad text at %d: %r" % (pos, text[pos:pos + 40]))
        out.append(m.group(1))
        pos = m.end()
    return out

class Parser:
    def __init__(self, toks):
        self.t = toks
        self.i = 0
    def peek(self):
        return self.t[self.i]
    def take(self, want=None):
        tok = self.t[self.i]
        if want is not None and tok != want:
            raise ValueError("wanted %r, got %r at %d" % (want, tok, self.i))
        self.i += 1
        return tok
    def value(self):
        tok = self.take()
        if tok == "&[":
            items = []
            while self.peek() != "]":
                items.append(self.value())
                if self.peek() == ",":
                    self.take()
            self.take("]")
            return items
        if re.fullmatch(r"0x[0-9A-Fa-f]+|-?\d+", tok):
            return int(tok, 0)
        name = tok
        if self.peek() == "(":
            self.take("(")
            args = []
            while self.peek() != ")":
                args.append(self.value())
                if self.peek() == ",":
                    self.take()
            self.take(")")
            return (name,) + tuple(args)
        if self.peek() == "{":
            self.take("{")
            fields = {}
            while self.peek() != "}":
                key = self.take()
                self.take(":")
                fields[key] = self.value()
                if self.peek() == ",":
                    self.take()
            self.take("}")
            return (name, fields["base"], fields["offset"])
        return name

def load(path):
    text = open(path).read()
    groups = {}
    for m in re.finditer(r"pub const GROUP_(\d): &\[&\[Line\]\] = ", text):
        p = Parser(tokens(text[m.end():]))
        groups[int(m.group(1))] = p.value()
    count = int(re.search(r"pub const COUNT: u8 = (\d+);", text).group(1))
    listings = []
    for g in sorted(groups):
        listings.extend(groups[g])
    assert len(listings) == count, (len(listings), count)
    return listings

if __name__ == "__main__":
    ls = load(sys.argv[1])
    print(len(ls), "listings")
    for i, l in enumerate(ls[:6]):
        print(i, l[:4])
