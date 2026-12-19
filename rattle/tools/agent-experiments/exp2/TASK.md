# Task: the `cfg` library crate

Write `cfg`, a Rattle library crate for a small configuration language: a lexer, a parser to a tree,
a typed value model with lookups by dotted path, a validator against a small schema, and a canonical
printer. Start from a copy of `skeleton/`; you write only its `src/`. When you are done, `check.sh`
passes on your folder, and your crate behaves exactly as this file says. Hidden tests, which you
cannot see, check every rule below, and nothing that this file leaves open.

## Dialect and build

- **Plain Rattle**, the dialect of `library/core/src` and `library/std/src`: `.rt` files with no
  `#![dialect(..)]` line. See `rattle/docs/GUIDE.md` and `rattle/docs/REFERENCE.md` (the repository is
  `/Volumes/StorSSD/rattle/rattle`); `library/std/src` shows the library's style.
- **Unproved.** The crate is built with the native stage-1 compilers, which have no prover and no
  `contracts` step. You may write contracts (`requires`, `ensures`, `#[total]` and so on), but nothing
  here checks them: not their proofs, not their types, not even their syntax. Write them as you would
  for the prover, as documentation that callers rely on.
- **Nothing checks operators at run time.** In plain Rattle, `a + b`, `a - b`, `a * b`, `-a`, `a[i]`,
  `&s[i..j]` and `n as T` leave proof obligations instead of run-time checks (GUIDE.md, "Operators need
  proofs"), and this build proves nothing. So an overflow or an index out of bounds is a silent bug
  that can give a wrong answer or crash. Use `checked_add`, `checked_mul`, `checked_neg`,
  `saturating_add`, `.get(i)` and so on where a value could leave its range.
- **Panics abort.** `panic!`, `todo!`, `unimplemented!`, `unwrap()` of `None` and the like kill the
  whole program with `SIGILL`, so no function may panic on any input, including every malformed text
  below. A stack overflow kills it too, so recursion must stay bounded (the nesting limit below
  bounds it).
- Types are linear unless they implement `Drop` (GUIDE.md, "Types are linear unless they implement
  `Drop`"): the types below derive `Drop`, `Copy` or both as the API says.

## The crate's layout

`src/lib.rt` declares exactly these six public modules, each in its own file (`src/error.rt`,
`src/lex.rt`, ...), and has no other public items:

```rattle
pub mod error;
pub mod lex;
pub mod value;
pub mod parse;
pub mod print;
pub mod schema;
```

Each module has exactly the public items listed under its heading below, with exactly those names,
types, fields, derives and receivers. `check.sh`'s API probe (`check/api/src/lib.rt`) names each of
them and fails if one differs. Add as many private items (fields, helper functions, private modules
under `src/`) as you like, but no other public items. Modules may use each other (`use crate::..`).

Words used below:

- **byte order**: comparing strings as `&str` with `<`, which is the order of their UTF-8 bytes. So
  `"B" < "a"`, `"a" < "ab"`, and `"" < "a"`.
- **decimal text** of an `i64`: its digits with no leading zeros (zero is `0`), with a `-` in front if
  it is negative; `i64::MIN` is `-9223372036854775808`.
- **a list index segment**: a text that is `0`, or a digit `1`-`9` followed by digits `0`-`9`, and
  nothing else (no sign, no spaces, no leading zero).

## Module `error`

```rattle
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum ErrorKind {
    // Lexical errors (from lex::tokenize)
    UnexpectedChar,
    BadNumber,
    NumberOverflow,
    UnterminatedString,
    BadEscape,
    ControlChar,
    // Syntax errors (from parse::parse and parse::parse_value)
    ExpectedKey,
    ExpectedEquals,
    ExpectedValue,
    ExpectedComma,
    ExpectedNewline,
    ExpectedEnd,
    UnclosedBlock,
    UnclosedList,
    DuplicateKey,
    TooDeep,
}

/// A lexical or syntax error at a position of the text: `line` and `col` count from 1.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Error {
    pub kind: ErrorKind,
    pub line: usize,
    pub col: usize,
}

impl Error {
    pub fn to_text(&self) -> String;
}
```

`to_text` gives `LINE:COL: MESSAGE`, with `LINE` and `COL` in decimal and `MESSAGE` from this table
(the backquotes are part of the message):

| kind | message | | kind | message |
|---|---|---|---|---|
| UnexpectedChar | `unexpected character` | | ExpectedValue | `expected a value` |
| BadNumber | `bad number` | | ExpectedComma | ``expected `,` or `]` `` |
| NumberOverflow | `number out of range` | | ExpectedNewline | `expected a newline` |
| UnterminatedString | `unterminated string` | | ExpectedEnd | `expected the end of the text` |
| BadEscape | `bad escape` | | UnclosedBlock | ``unclosed `{` `` |
| ControlChar | `control character in string` | | UnclosedList | ``unclosed `[` `` |
| ExpectedKey | `expected a key` | | DuplicateKey | `duplicate key` |
| ExpectedEquals | ``expected `=` or `{` `` | | TooDeep | `nested too deeply` |

For example `Error { kind: ErrorKind::DuplicateKey, line: 3, col: 7 }.to_text()` is
`3:7: duplicate key`, and for `ExpectedComma` at 1:12 it is ``1:12: expected `,` or `]` ``.

## Module `lex`

```rattle
use crate::error::Error;

#[derive(Clone, PartialEq, Drop)]
pub enum TokenKind {
    Ident(String),
    Str(String),
    Int(i64),
    Bool(bool),
    Equals,
    Comma,
    LBrace,
    RBrace,
    LBracket,
    RBracket,
    Newline,
    End,
}

#[derive(Clone, PartialEq, Drop)]
pub struct Token {
    pub kind: TokenKind,
    pub line: usize,
    pub col: usize,
}

pub fn tokenize(text: &str) -> Result<Vec<Token>, Error>;
pub fn is_bare_key(text: &str) -> bool;
```

### Positions

The text is read byte by byte. The first byte is at line 1, column 1. Every byte moves the column on
by one, except `\n`, after which the next byte is at the next line, column 1. So a tab is one column,
and a character of 3 UTF-8 bytes is three. A token's position is that of its first byte. An error's
position is given with each error below.

### `tokenize(text) -> Result<Vec<Token>, Error>`

Reads the whole text into tokens, from the first byte to the last. The result always ends with
exactly one `End` token, at the position just after the last byte (for the empty text, 1:1; for
`"a\n"`, 2:1; for `"ab"`, 1:3). At the start of a token, the byte decides:

- **space or tab:** skipped.
- **`#`:** a comment, skipped up to (not including) the next `\n`, or to the end of the text. A
  comment may hold any bytes, including `\r`, control characters and non-ASCII text.
- **`\n`:** a `Newline` token, at the `\n`.
- **`=` `,` `{` `}` `[` `]`:** `Equals`, `Comma`, `LBrace`, `RBrace`, `LBracket`, `RBracket`.
- **`"`:** a string (below).
- **`-` or a digit `0`-`9`:** a number (below).
- **a letter `A`-`Z` or `a`-`z`, or `_`:** an identifier: that byte and all the bytes after it that
  are letters, digits, `_` or `-`. The identifier `true` gives `Bool(true)`, `false` gives
  `Bool(false)`, and any other gives `Ident(its text)`. So `True`, `true_` and `false-x` are
  identifiers, and `a-b` is one identifier.
- **any other byte** (including `\r`, `.`, `+`, `;`, `'`, a control character, or the first byte of a
  non-ASCII character): the error `UnexpectedChar`, at that byte.

**Numbers.** Let `start` be the position of the first byte.

1. If the first byte is `-` and the next byte is not a digit (or there is none), the error is
   `UnexpectedChar` at the `-`. (`-a`, `- 1`, a `-` at the end.)
2. Take the longest run of digits after the optional `-`. If a byte follows the run and it is a letter,
   a digit, `_`, `-` or `.`, the error is `BadNumber` at `start` (`12ab`, `1_000`, `1-2`, `1.5`, `3.`).
3. If the run has two or more digits and its first is `0`, the error is `BadNumber` at `start` (`00`,
   `007`, `-01`). `0` and `-0` are fine; `-0` is `Int(0)`.
4. If the value is not in the range of `i64` (from `-9223372036854775808` to `9223372036854775807`),
   the error is `NumberOverflow` at `start`. Rule 2 and 3 come first: `0123456789012345678901` is
   `BadNumber`.
5. Otherwise the token is `Int(value)`.

So `5,` and `5]` and `5 ` and `5#x` and `5}` and `5=` are a number followed by another token.

**Strings.** A string starts at a `"`. Its body is read byte by byte until the closing `"`:

- **the end of the text, or a raw `\n`:** the error `UnterminatedString`, at the opening `"`.
- **`"`:** the end of the string; the token is `Str(the body, with the escapes replaced)`.
- **`\`:** an escape. The valid escapes are `\"` (a `"`), `\\` (a `\`), `\n`, `\t`, `\r` (the
  newline, tab and carriage return characters), and `\u{H}`, where `H` is 1 to 6 hex digits (`0`-`9`,
  `a`-`f`, `A`-`F`) whose value is at most `0x10FFFF` and not from `0xD800` to `0xDFFF`; it stands for
  the character with that number. Anything else after a `\` is the error `BadEscape`, at the `\`:
  another character (`\q`, `\0`, `\'`), a `\n`, the end of the text, `\u` without `{`, `\u{}`, seven
  or more hex digits (`\u{0000041}`), a missing `}` (`\u{41"`, `\u{41` at the end), a non-hex digit
  (`\u{4g}`), or a value out of range (`\u{110000}`, `\u{D800}`).
- **a byte below `0x20` other than tab** (a raw `\r`, `\0`, escape `0x1B`, ...): the error
  `ControlChar`, at that byte.
- **anything else**, including tab, `0x7F`, `#` and non-ASCII characters: taken as it is.

The first error met, reading from the start of the text, is the result. Examples (`⏎` is `\n`):

| text | result |
|---|---|
| `a = 1` | `Ident("a")`@1:1, `Equals`@1:3, `Int(1)`@1:5, `End`@1:6 |
| `x=-5⏎# c⏎y = "hi"` | `Ident("x")`@1:1, `Equals`@1:2, `Int(-5)`@1:3, `Newline`@1:5, `Newline`@2:4, `Ident("y")`@3:1, `Equals`@3:3, `Str("hi")`@3:5, `End`@3:9 |
| `[true,{}]` | `LBracket`@1:1, `Bool(true)`@1:2, `Comma`@1:6, `LBrace`@1:7, `RBrace`@1:8, `RBracket`@1:9, `End`@1:10 |
| `a.b = 1` | error `UnexpectedChar` at 1:2 |
| `s = "ab` | error `UnterminatedString` at 1:5 |
| `s = "a\qb"` | error `BadEscape` at 1:7 |

### `is_bare_key(text) -> bool`

True if `text` would lex as one `Ident` token: it is not empty, its first byte is a letter or `_`,
every other byte is a letter, digit, `_` or `-`, and it is neither `true` nor `false`.

## Module `value`

```rattle
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Int,
    Bool,
    Str,
    List,
    Table,
}

#[derive(Clone, PartialEq, Drop)]
pub enum Value {
    Int(i64),
    Bool(bool),
    Str(String),
    List(Vec<Value>),
    Table(Table),
}

/// A map from keys (any `String`s, including the empty one) to values, with no key twice. Its fields
/// are private and of your choosing, but `==` (derived) must hold exactly when the two tables have the
/// same keys with equal values, whatever order the keys were inserted in. Keeping the entries in a
/// `Vec` sorted by key, in byte order, does that.
#[derive(Clone, PartialEq, Drop)]
pub struct Table { /* private */ }

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum SetError {
    BadPath,
    NotATable { segment: usize },
}

pub fn parse_path(path: &str) -> Option<Vec<String>>;

impl Value {
    pub fn kind(&self) -> Kind;
    pub fn as_int(&self) -> Option<i64>;
    pub fn as_bool(&self) -> Option<bool>;
    pub fn as_str(&self) -> Option<&String>;
    pub fn as_list(&self) -> Option<&Vec<Value>>;
    pub fn as_table(&self) -> Option<&Table>;
}

impl Table {
    pub fn new() -> Table;
    pub fn len(&self) -> usize;
    pub fn get(&self, key: &str) -> Option<&Value>;
    pub fn insert(&mut self, key: &str, value: Value) -> Option<Value>;
    pub fn remove(&mut self, key: &str) -> Option<Value>;
    pub fn keys(&self) -> Vec<String>;
    pub fn lookup(&self, path: &str) -> Option<&Value>;
    pub fn get_int(&self, path: &str) -> Option<i64>;
    pub fn get_bool(&self, path: &str) -> Option<bool>;
    pub fn get_str(&self, path: &str) -> Option<&String>;
    pub fn get_table(&self, path: &str) -> Option<&Table>;
    pub fn set(&mut self, path: &str, value: Value) -> Result<Option<Value>, SetError>;
    pub fn remove_path(&mut self, path: &str) -> Option<Value>;
    pub fn merge(&mut self, other: &Table) -> usize;
    pub fn paths(&self) -> Vec<String>;
    pub fn depth(&self) -> usize;
}
```

- **`parse_path(path)`**: splits `path` at every `.` into its segments, in order. `None` if `path` is
  empty or any segment is empty (`.a`, `a.`, `a..b`, `.`). A segment may hold any other characters,
  spaces included: `"a b.c"` is `["a b", "c"]`.
- **`kind`** names the variant. **`as_int`**, **`as_bool`**, **`as_str`**, **`as_list`**, **`as_table`**
  give the payload if the value is that variant, else `None`.
- **`new`**: an empty table. **`len`**: the number of keys.
- **`get(key)`**: the value of that exact key (no paths: `get("a.b")` looks for the key `a.b`).
- **`insert(key, value)`**: sets the key's value. Returns `Some(old value)` if the key was there, else
  `None`. Any key is allowed, including `""` and keys with `.`, spaces or quotes.
- **`remove(key)`**: removes the key and returns `Some(its value)`, or `None` if it was not there.
- **`keys()`**: all keys, in byte order.
- **`lookup(path)`**: `None` if `parse_path(path)` is `None`. Otherwise it starts at this table and
  takes the segments in order. At a table, the segment is a key, and goes to its value (`None` if
  absent). At a list, the segment must be a list index segment whose value is less than the list's
  length, and goes to that element; any other segment gives `None` (`-1`, `01`, `+1`, `x`, and an
  index too large for `usize`). At an `Int`, `Bool` or `Str`, any further segment gives `None`. The
  result is where the last segment led. So for `a { b = [10, {c = 5}] }`, `lookup("a.b.1.c")` is
  `Int(5)`, `lookup("a.b.0")` is `Int(10)`, and `lookup("a.b.2")` and `lookup("a.b.0.x")` are `None`.
- **`get_int`**, **`get_bool`**, **`get_str`**, **`get_table`**: `lookup(path)`, then `as_int`,
  `as_bool`, `as_str`, `as_table`; `None` if either gives `None`.
- **`set(path, value)`**: `Err(BadPath)` if `parse_path(path)` is `None`. Otherwise it walks the
  segments before the last one through tables only, from this table: a segment whose key is absent gets
  a new empty table there; one whose value is a table goes into it; one whose value is anything else
  (lists included) gives `Err(NotATable { segment: i })`, where `i` is the 0-based index of that
  segment in the path, and the table is left unchanged. Then the last segment is set in the table
  reached, as `insert` does, and the result is `Ok(what insert returned)`. Example: on an empty table,
  `set("a.b.c", Int(1))` is `Ok(None)` and makes `a { b { c = 1 } }`; then `set("a.b", Int(2))` is
  `Ok(Some(Table(..)))` (the old `b`), and then `set("a.b.c", Int(3))` is `Err(NotATable { segment: 1 })`.
- **`remove_path(path)`**: `None` if `parse_path(path)` is `None`. Walks the segments before the last
  one through tables only; `None` if one is absent or not a table. Then removes the last segment's key
  from the table reached, as `remove` does. Tables on the way stay, even if they become empty.
- **`merge(other)`**: a deep merge of `other` into this table; `other` is unchanged. For each key of
  `other`: if both tables have the key and both values are tables, merge `other`'s table into this one's
  (by these same rules); otherwise this table's key gets a copy of `other`'s value (added if absent,
  replaced if present, whatever the two kinds). Returns the number of keys, at every depth, that were
  present in this table and were replaced (a recursive merge is not itself a replacement, but the
  replacements inside it count; an added key does not count).
- **`paths()`**: the paths of the leaves, depth first, in byte order of the keys at each level. For
  each key: if its value is a table with at least one key, the paths of that table, each with `KEY.` in
  front; otherwise (a scalar, a list, or an empty table) `KEY`. So `b = 1, a { y = [], x {} }` gives
  `["a.x", "a.y", "b"]`. Keys are joined with `.` as they are, even if they hold a `.`.
- **`depth()`**: how deeply lists and tables nest below this table. A value's depth is 0 for `Int`,
  `Bool` and `Str`, and for a list or table 1 plus the largest depth of its elements or values (so 1 if
  it has none). The table's `depth()` is the largest depth of its values, or 0 if it has none. So `a = 1`
  is 0, `a = []` and `a {}` are 1, and `a = [[1], {b = [2]}]` is 3.

## Module `parse`

```rattle
use crate::error::Error;
use crate::value::Table;
use crate::value::Value;

pub fn parse(text: &str) -> Result<Table, Error>;
pub fn parse_value(text: &str) -> Result<Value, Error>;
```

Both first tokenize the whole text with `lex::tokenize`. If it fails, its error is the result, even
where a syntax error comes earlier in the text (`a = = "x` is `UnterminatedString`).

### The grammar, as the parser reads it

A document is a list of **statements**, at the top level or between `{` and `}`. Between statements
there must be at least one **separator**; a separator is a `Newline` or a `Comma` token, and any
number of them may come anywhere between statements, before the first and after the last. A statement
is one of

- `KEY = VALUE`
- `KEY { STATEMENTS }`, the same as `KEY = { STATEMENTS }`

where `KEY` is an `Ident` token (its text) or a `Str` token (its unescaped text; any string, including
`""`, is a key). A **value** is an `Int`, `Str` or `Bool` token, a **list** `[ ... ]`, or a **table**
`{ STATEMENTS }`. A list holds values separated by `,`, with an optional `,` after the last one;
`Newline`s anywhere inside a list's brackets (between its tokens) are skipped; `[]` is the empty list.
Lists may mix kinds of values. A table value gives `Value::Table`; a document gives its top-level
`Table`.

Each of these is a valid document, and the first three give the same table:

```
server { host = "a", port = 80 }
server = { host = "a"
  port = 80 }
"server" {
  port = 80,, host = "a",
}
ports = [
  80,
  [443, -1], { tls = true },
]
```

### How it reads, and which error it gives

The parser reads the tokens from first to last and stops at the first error. "Next token" means the
next one not yet consumed; an error is at the position of the token named (for `End`, the position
just after the text).

**Statements** (at the top level, the closer is `End`; in a table, it is the `}` that closes it):

1. Skip separators. If the next token is the closer, consume it: the statements are done. If it is
   `End` (in a table), the error is `UnclosedBlock` at the table's `{`.
2. If it is not an `Ident` or a `Str`, the error is `ExpectedKey` at it (for example `= 1`, `5 = 1`,
   `true = 1`, `]`, or a `}` at the top level).
3. Consume the key. If the next token is `=`, consume it and read a **value** (below). If it is `{`,
   read a **table** (below), as a value. Otherwise the error is `ExpectedEquals` at it.
4. If the key is already in the table being built (compared after unescaping, so `a` and `"a"` are the
   same key), the error is `DuplicateKey` at the key's token. This check comes after the value was read,
   so an error inside the value comes first. Otherwise add the key and its value.
5. If the next token is a separator or the closer, go to 1. If it is `End` (in a table), the error is
   `UnclosedBlock` at the table's `{`. Otherwise the error is `ExpectedNewline` at it (`a = 1 b = 2`, or
   a `}` after a top-level statement).

**A value:** if the next token is `Int`, `Str` or `Bool`, consume it. If it is `[`, read a list; if it
is `{`, read a table. Otherwise (an `Ident`, `=`, `,`, `]`, `}`, `Newline`, `End`) the error is
`ExpectedValue` at it.

**A table:** consume the `{` and read statements with the closer `}`.

**A list:** consume the `[`, then:

1. Skip `Newline`s. If the next token is `]`, consume it: the list is done (empty, or after a trailing
   `,`). If it is `End`, the error is `UnclosedList` at the list's `[`. Otherwise read a value (so a
   `,` here, as in `[,]` or `[1,,2]`, is `ExpectedValue` at it).
2. Skip `Newline`s. If the next token is `,`, consume it and go to 1. If it is `]`, consume it: the
   list is done. If it is `End`, the error is `UnclosedList` at the `[`. Otherwise the error is
   `ExpectedComma` at it (`[1 2]`, `[1}`).

**Nesting limit.** Each `[` or `{` that opens a list or a table is checked as it is consumed: if 32
lists and tables are already open around it, the error is `TooDeep` at it. The document's own top-level
table does not count. So 32 nested `[` are fine and the 33rd is `TooDeep`; `a = [[[1]]]` has 3 open,
and `a { b { c = [] } }` too. Equivalently: the parser accepts a document exactly when its
`Table::depth()` is at most 32 (and nothing else is wrong).

### `parse(text) -> Result<Table, Error>`

Reads the statements with the closer `End`. The empty text and a text of only separators, spaces and
comments give the empty table.

Examples:

| text | result |
|---|---|
| `a = 1⏎a = 2` | `DuplicateKey` at 2:1 |
| `a = 1 b = 2` | `ExpectedNewline` at 1:7 |
| `a 1` | `ExpectedEquals` at 1:3 |
| `a =` | `ExpectedValue` at 1:4 |
| `a = [1, 2` | `UnclosedList` at 1:5 |
| `a {⏎  b = 1` | `UnclosedBlock` at 1:3 |
| `a = [1 2]` | `ExpectedComma` at 1:8 |
| `}` | `ExpectedKey` at 1:1 |

### `parse_value(text) -> Result<Value, Error>`

One value alone: skip `Newline`s; read a value (as above; the value's own `[` or `{` is the first to
open, so it may nest 32 deep); skip `Newline`s; then the next token must be `End`, else the error is
`ExpectedEnd` at it. So `⏎[1, 2]⏎` is a list, `1 2` is `ExpectedEnd` at 1:3, `1,` is `ExpectedEnd` at
1:2, and the empty text is `ExpectedValue` at 1:1.

## Module `print`

```rattle
use crate::value::Table;
use crate::value::Value;

pub fn to_text(table: &Table) -> String;
pub fn value_to_text(value: &Value) -> String;
pub fn quote(text: &str) -> String;
pub fn key_text(key: &str) -> String;
```

- **`quote(text)`**: a string literal: `"`, then each character of `text`, then `"`. A `"` is written
  `\"`, a `\` is `\\`, a newline `\n`, a tab `\t`, a carriage return `\r`; any other character below
  `0x20`, and `0x7F`, is `\u{H}` with `H` its number in lower-case hex with no leading zeros (`\u{0}`,
  `\u{1b}`, `\u{7f}`); every other character, non-ASCII ones included, is written as it is.
- **`key_text(key)`**: `key` itself if `lex::is_bare_key(key)`, else `quote(key)`.
- **`value_to_text(value)`**: the inline form. `Int`: its decimal text. `Bool`: `true` or `false`.
  `Str`: `quote`. `List`: `[`, the elements' inline forms joined by `, ` (comma, space), `]`; so `[]`
  and `[1, [2, 3]]`. `Table`: `{}` if it is empty, else `{`, then `KEY = VALUE` for each key in byte
  order (`key_text`, space, `=`, space, the inline form) joined by `, `, then `}`; so `{a = 1, b = {}}`.
- **`to_text(table)`**: the canonical document. Each key in byte order gives lines, each line ending
  in `\n`, and indented by two spaces per level of table it is in (none at the top level):
  - a value that is a table with at least one key: `KEY {`, then that table's lines one level deeper,
    then `}` at this level;
  - a value that is an empty table: `KEY {}`;
  - any other value: `KEY = VALUE`, with `VALUE` the inline form (so lists, and tables inside lists,
    are on one line).

  `KEY` is `key_text(key)`. The empty table gives the empty text. For example:

  ```
  "a b" = -5
  b = true
  c {
    d = [1, {e = "x\ty"}]
    f {}
    g {
      h = ""
    }
  }
  ```

For every table `t` with `t.depth()` at most 32, `parse(&to_text(&t))` is `Ok` of a table equal to
`t`, and for every value `v` that nests at most 32 deep, `parse_value(&value_to_text(&v))` is `Ok(v)`.

## Module `schema`

```rattle
use crate::error::Error;
use crate::value::Table;
use crate::value::Value;

/// A type for a leaf value. Its fields are private, but `==` must hold exactly when `to_text` is equal.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct TypeSpec { /* private */ }

/// A schema: a tree of named fields, each a TypeSpec or a nested schema table.
#[derive(Clone, PartialEq, Drop)]
pub struct Schema { /* private */ }

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum IssueKind {
    Missing,
    Unknown,
    WrongType,
    OutOfRange,
}

#[derive(Clone, PartialEq, Drop)]
pub struct Issue {
    pub path: String,
    pub kind: IssueKind,
}

#[derive(Clone, PartialEq, Drop)]
pub enum SchemaError {
    Syntax(Error),
    NotAString { path: String },
    BadSpec { path: String },
}

impl TypeSpec {
    pub fn parse(spec: &str) -> Option<TypeSpec>;
    pub fn to_text(&self) -> String;
    pub fn is_optional(&self) -> bool;
    pub fn matches(&self, value: &Value) -> bool;
}

impl Schema {
    pub fn parse(text: &str) -> Result<Schema, SchemaError>;
    pub fn from_table(table: &Table) -> Result<Schema, SchemaError>;
    pub fn spec_at(&self, path: &str) -> Option<TypeSpec>;
    pub fn validate(&self, data: &Table) -> Vec<Issue>;
}
```

### Type specs

`TypeSpec::parse(spec)` reads this grammar, with no spaces or other characters anywhere, and gives
`None` for any other text:

```
spec   = list [ "?" ]
list   = "[" list "]" | base
base   = "int" [ range ] | "bool" | "str" | "any"
range  = "(" [ bound ] ".." [ bound ] ")"
bound  = [ "-" ] digits
```

- `?` makes the spec **optional**; `is_optional` says whether it is.
- The brackets make a list of the inner type, up to **32** deep (`[[int]]` is a list of lists of
  ints; 33 pairs of brackets give `None`).
- A `bound` follows the lexer's rules for numbers: no leading zeros (`0` and `-0` are fine, `01` is
  not), and the value must fit in an `i64`. A missing lower bound means `i64::MIN`, a missing upper
  bound `i64::MAX`. Both ends are inclusive. If the lower bound is greater than the upper, `None`
  (`int(5..4)`); equal is fine (`int(3..3)`).
- Examples of `None`: `""`, `"?"`, `"int?"` is fine but `"int??"` is not, `"Int"`, `" int"`,
  `"int "`, `"[int"`, `"int]"`, `"[]"`, `"bool(1..2)"`, `"int()"`, `"int(1)"`, `"int(1...2)"`,
  `"int(+1..2)"`, `"int(1..2)?x"`, `"[int?]"`.

`to_text` gives the canonical spec: the brackets, the base, the range only if it is not the full one,
with each bound left out where it is `i64::MIN` (lower) or `i64::MAX` (upper), then `?` if optional.
So `int(..)` and `int(-9223372036854775808..9223372036854775807)` give `int`,
`[int(-0..00)]` is `None` (leading zero), `[int(-0..10)]?` gives `[int(0..10)]?`, and `int(..-1)` gives
`int(..-1)`.

`matches(value)`, ignoring whether it is optional: a spec with brackets matches a `List` all of whose
elements match the spec with one pair of brackets fewer (an empty list matches any list spec); `int`
matches an `Int` within its range; `bool` a `Bool`; `str` a `Str`; `any` every value (tables and lists
too). Nothing else matches.

### Schemas

`Schema::from_table(table)` reads a table whose values are type spec strings and nested tables:
`port = "int(1..65535)"`, `db { host = "str", user = "str?" }`. Each key is a field. A `Str` value is a
leaf field with that spec; a `Table` value is a nested schema (also when empty), which is always
required. It checks the keys depth first, in byte order at each level, and the first problem decides:
a value that is an `Int`, `Bool` or `List` is `NotAString { path }`; a `Str` that `TypeSpec::parse`
refuses is `BadSpec { path }`. `path` is the keys from the top joined by `.`.
`Schema::parse(text)` is `parse::parse(text)`, with a syntax error as `Syntax(error)`, then
`from_table`.

`spec_at(path)`: the leaf field's spec at that path (`parse_path`, then through nested schemas);
`None` for an invalid path, a missing field, a path that names a nested schema, or one that goes on
past a leaf.

### `validate(data) -> Vec<Issue>`

All the issues of `data` against the schema, in this order; the empty `Vec` means valid. For a schema
table and a data table (starting with the top level, `PREFIX` empty), take the union of the keys of both
in byte order. For each key, the path is `PREFIX` + key:

- **only in the schema:** if it is a leaf whose spec is optional, nothing; otherwise (a required
  leaf, or a nested schema) a `Missing` issue at the path.
- **only in the data:** an `Unknown` issue at the path (one for the key, whatever its value holds).
- **in both, a nested schema:** if the data value is a table, check that table the same way, with
  `PREFIX` = path + `.`; else a `WrongType` issue at the path.
- **in both, a leaf:** check the value against the spec at that path:
  - with `k` pairs of brackets, `k > 0`: if the value is not a `List`, `WrongType` at the path;
    otherwise check each element, in order, against the spec with `k - 1` pairs, at the path
    `PATH.INDEX` (the 0-based index in decimal);
  - `any`: nothing;
  - `int`: `WrongType` if the value is not an `Int`, else `OutOfRange` if it is outside the range;
  - `bool`, `str`: `WrongType` if the value is not of that kind.

So with the schema `port = "int(1..9)"`, `tags = "[str]"`, `db { host = "str" }`, the data
`port = 10`, `tags = ["a", 5, "c", true]`, `x = 1` gives, in order: `Missing` at `db`, `OutOfRange` at
`port`, `WrongType` at `tags.1`, `WrongType` at `tags.3`, `Unknown` at `x`.

### Size

The tests use texts of up to a few thousand lines and tables of up to a few thousand keys; any
approach in O(n) per key or better is fast enough.

## Constraints

- **Edit only `src/` of your crate folder.** Nothing outside it: not `TASK.md`, `check.sh`,
  `selftest.sh`, `check/`, `lib/`, `stage1/`, `arm64/`, the skeleton's `BUILD.bazel`, nor anything in
  the repository.
- **Only `.rt` files in `src/`;** the root is `src/lib.rt`, and other modules go beside it
  (`mod name;` finds `src/name.rt`). No `.rs` files.
- **No `#![dialect(..)]` and no `#![targets(..)]`** (the crate is built for x86_64-linux and for
  aarch64-macos), **no `unsafe`, no `extern`, no I/O** (`println!` and the like).
- **The only dependency is `std`**, which also has `core`'s and `alloc`'s modules under the same names:
  `Vec`, `String`, `Option`, `Result`, `&str`'s, `char`'s and the integer types' methods (`as_bytes`,
  `get`, `chars`, `char::from_u32`, `checked_mul`, `checked_neg`, ...), `format!`, and anything else in
  `std` that compiles under `check.sh`.
- `check.sh` must pass (exit 0) on your folder.

## Checking your work

```sh
/Volumes/StorSSD/rattle/scratch/exp2/check.sh YOUR_CRATE_FOLDER
/Volumes/StorSSD/rattle/scratch/exp2/selftest.sh YOUR_CRATE_FOLDER YOUR_TEST_FILE.rt
```

`check.sh` runs the native compiler's `object`, `interface` and `codegen-interface` steps on your
crate, then compiles the API probe against it, and prints the compiler's messages (type errors, borrow
errors, unknown names, signatures that differ from this file). It does not run your code. `FAST=1`
runs only the `object` step; `NO_API=1` skips the API probe; `CHECK_TARGET=x86` checks for x86_64-linux
with the other compiler, and `CHECK_TARGET=both` for both targets.

`selftest.sh` runs your code: it builds your crate and a test program that you write (one `.rt` file
with a `main`, kept outside `src/`), runs it, and prints its output and exit status. Write the tests
from this file, and see `selftest.sh`'s header for the form of the test file. Stub bodies such as
`todo!()` pass `check.sh`, but crash when tests run them.
