# Task: the `kvmap` library crate

Write `kvmap`, a small Rattle library crate: an ordered map from `u64` keys to `u64` values, stored in a
`Vec` kept sorted by key. Start from a copy of `skeleton/`; you write only its `src/`. When you are done,
`check.sh` passes on your folder, and your crate behaves exactly as this file says. Hidden tests, which
you cannot see, check every rule below, and nothing that this file leaves open.

## Dialect and build

- **Plain Rattle**, the dialect of `library/core/src` and `library/std/src`: `.rt` files with no
  `#![dialect(..)]` line. See `rattle/docs/GUIDE.md` and `rattle/docs/REFERENCE.md` (the repository is
  `/Volumes/StorSSD/rattle/rattle`); `library/std/src` shows the library's style.
- **Unproved.** The crate is built with the native stage-1 compiler, which has no prover and no
  `contracts` step. You may write contracts (`requires`, `ensures`, `#[total]` and so on), but nothing
  here checks them: not their proofs, not their types, not even their syntax. Write them as you would
  for the prover, as documentation that callers rely on.
- **Nothing checks operators at run time.** In plain Rattle, `a + b`, `a - b`, `a * b`, `a[i]` and
  `n as T` leave proof obligations instead of run-time checks (GUIDE.md, "Operators need proofs"), and
  this build proves nothing. So an overflow or an index out of bounds is a silent bug that can give a
  wrong answer or crash. Use `checked_add`, `checked_mul`, `saturating_add`, `.get(i)` and so on where a
  value could leave its range.
- **Panics abort.** `panic!`, `todo!`, `unimplemented!`, `unwrap()` of `None` and the like kill the
  whole program with `SIGILL`, so no function may panic on any input, including every malformed text
  below.
- Types are linear unless they implement `Drop` (GUIDE.md, "Types are linear unless they implement
  `Drop`"): `KvMap` has to derive `Drop`, as the API below says.

## The API

Exactly these public items, with exactly these names, types and receivers. `check.sh`'s API probe
(`check/api/src/lib.rt`) names each of them and fails if one differs. Add as many private items
(fields, helper functions, modules under `src/`) as you like, but no other public items.

```rattle
/// What `merge` does with a key that is in both maps.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Tie {
    KeepSelf,
    TakeOther,
    Sum,
}

/// Why `parse_pairs` refused its text. `pair` is the 0-based index of the pair that is wrong.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum ParseError {
    MissingEquals { pair: usize },
    BadKey { pair: usize },
    BadValue { pair: usize },
    DuplicateKey { pair: usize },
}

/// Its fields are private, and of your choosing, but its entries are kept in a `Vec` (or several)
/// sorted by key, with no key twice.
#[derive(Drop)]
pub struct KvMap { /* private */ }

impl KvMap {
    pub fn new() -> KvMap;
    pub fn insert(&mut self, key: u64, value: u64) -> Option<u64>;
    pub fn get(&self, key: u64) -> Option<u64>;
    pub fn remove(&mut self, key: u64) -> Option<u64>;
    pub fn len(&self) -> usize;
    pub fn range_count(&self, lo: u64, hi: u64) -> usize;
    pub fn merge(&mut self, other: &KvMap, tie: Tie) -> usize;
    pub fn parse_pairs(text: &str) -> Result<KvMap, ParseError>;
    pub fn format_pairs(&self) -> String;
}
```

`parse_pairs` is an associated function (`KvMap::parse_pairs(text)`); the others are methods. The map
holds at most one value per key. Every `u64` is a valid key and a valid value, including `0` and
`u64::MAX` (18446744073709551615).

## Behaviour

### `new`

An empty map: `len()` is 0, `get` of any key is `None`, `range_count` of any range is 0, `remove` of
any key is `None`, and `format_pairs()` is the empty string.

### `insert(key, value) -> Option<u64>`

- If `key` is not in the map, adds it with `value` and returns `None`; `len()` grows by 1.
- If `key` is in the map, replaces its value with `value` and returns `Some(old value)`; `len()` stays
  the same. This holds even if the new value equals the old.

### `get(key) -> Option<u64>`

`Some(value)` if `key` is in the map, else `None`. The map is unchanged.

### `remove(key) -> Option<u64>`

If `key` is in the map, removes it and returns `Some(its value)`; `len()` shrinks by 1. Otherwise
returns `None` and the map is unchanged. A removed key can be inserted again, as a new key.

### `len() -> usize`

The number of keys in the map.

### `range_count(lo, hi) -> usize`

The number of keys `k` in the map with `lo <= k && k <= hi`: both ends are **inclusive**.

- `lo == hi` counts that one key, so the result is 0 or 1.
- `lo > hi` gives 0 (never an error, never a panic).
- `range_count(0, u64::MAX)` is `len()`.

### `merge(&mut self, other: &KvMap, tie: Tie) -> usize`

Adds every entry of `other` to `self`; `other` is not changed.

- A key only in `self` keeps its value. A key only in `other` is added with `other`'s value.
- A key in both gets, by `tie`:
  - `Tie::KeepSelf`: `self`'s value (unchanged);
  - `Tie::TakeOther`: `other`'s value;
  - `Tie::Sum`: the sum of the two values, **saturating** at `u64::MAX`: if the true sum is more than
    `u64::MAX`, the value is `u64::MAX`.
- Returns the number of keys that were in both maps (0 if none).
- Afterwards `self.len()` is the number of distinct keys of the two maps. Merging an empty `other`
  changes nothing and returns 0; merging into an empty `self` copies `other` and returns 0.

### `parse_pairs(text: &str) -> Result<KvMap, ParseError>`

Reads text such as `1=2,3=4`.

- **The empty string** gives `Ok` of an empty map.
- Otherwise, the text is split at **every** `,` into pairs, numbered from 0. So `"1=2,3=4"` has pairs
  0 and 1, `","` has two empty pairs, and `"1=2,"` has pair 1 empty.
- **A pair** is `KEY=VALUE`, split at its **first** `=`. `KEY` and `VALUE` are numbers.
- **A number** is one or more ASCII digits `0`-`9` and nothing else: no sign (`+` or `-`), no spaces or
  other whitespace anywhere, no `_`, no `0x`, no non-ASCII digits (such as `²`, `١` or the full-width
  `０`). Leading zeros are allowed and mean nothing (`007` is 7, `000` is 0). Its value has to fit in a
  `u64`: `18446744073709551615` is valid, `18446744073709551616` is not, and neither is any longer
  number unless leading zeros make up the difference (`0018446744073709551615` is valid).
- **Order:** the pairs may come in any order of keys; the map is sorted regardless.
- **Errors.** The pairs are examined from first to last, and the first pair that is wrong decides the
  error; its index is `pair`. Within one pair the checks are made in this order, and the first that
  fails is the error:
  1. the pair has no `=` (this includes an empty pair): `MissingEquals { pair }`;
  2. the text before the first `=` is not a number: `BadKey { pair }` (also if it is empty, as in `=5`
     or `=`);
  3. the text after the first `=` is not a number: `BadValue { pair }` (also if it is empty, as in
     `5=`, or holds another `=`, as in `1=2=3` or `1==3`);
  4. the key's value equals the key of an earlier pair: `DuplicateKey { pair }` (by value, so `7=1,007=2`
     is a duplicate at pair 1, and so is `1=2,1=2`).

  Examples: `"12"` is `MissingEquals { pair: 0 }`; `"1=2,,3=4"` is `MissingEquals { pair: 1 }`;
  `" 1=2"` and `"a=b"` are `BadKey { pair: 0 }`; `"1=2 "` is `BadValue { pair: 0 }`;
  `"1=2,x=3,4"` is `BadKey { pair: 1 }` (pair 1 comes before pair 2's missing `=`);
  `"1=2,1=3,="` is `DuplicateKey { pair: 1 }`.

### `format_pairs() -> String`

The entries in ascending order of key, each as `KEY=VALUE` in decimal with no leading zeros (zero is
`0`), joined by `,`, with no spaces and no trailing `,`. The empty map gives the empty string. For
example, after inserting `(100, 7)`, `(20, 3000)` and `(3, 10)` it is `3=10,20=3000,100=7`. For any
map `m`, `KvMap::parse_pairs(&m.format_pairs())` succeeds and gives a map with the same entries.

### Size

The tests use maps of up to a few thousand entries; any approach in O(n) per operation or better is
fast enough. Binary search is a good fit but not required.

## Constraints

- **Edit only `src/` of your crate folder.** Nothing outside it: not `TASK.md`, `check.sh`, `check/`,
  `lib/`, `stage1/`, the skeleton's `BUILD.bazel`, nor anything in the repository.
- **Only `.rt` files in `src/`;** the root is `src/lib.rt`, and other modules go beside it
  (`mod name;` finds `src/name.rt`). No `.rs` files.
- **No `#![dialect(..)]` and no `#![targets(..)]`** (the crate is built for x86_64-linux and for
  aarch64-macos), **no `unsafe`, no `extern`, no I/O** (`println!` and the like).
- **The only dependency is `std`**, which also has `core`'s and `alloc`'s modules under the same names:
  `Vec`, `String`, `Option`, `Result`, `&str`'s and the integer types' methods (`as_bytes`, `get`,
  `split_once`, `checked_mul`, `saturating_add`, ...), and anything else in `std` that compiles under
  `check.sh`.
- `check.sh` must pass (exit 0) on your folder.

## Checking your work

```sh
/Volumes/StorSSD/rattle/scratch/exp1/check.sh YOUR_CRATE_FOLDER
```

It runs the native compiler's `object`, `interface` and `codegen-interface` steps on your crate, then
compiles the API probe against it, and prints the compiler's messages (type errors, borrow errors,
unknown names, signatures that differ from this file). It takes about 6 s on an idle machine, needs no
build slot, and many copies may run at once. It does not run your code and does not test behaviour:
that is the hidden tests' job. `NO_API=1 check.sh DIR` skips the API probe, for a crate whose public
items are not all written yet. `FAST=1 check.sh DIR` runs only the `object` step (under a second): it
type and borrow checks the bodies but not the API, so run the full check before you call the crate
done. Stub bodies such as `todo!()` pass `check.sh`, but panic when the hidden tests run them.
