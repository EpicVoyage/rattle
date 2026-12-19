# Rattle crib: what differs from Rust

Plain Rattle is mostly Rust: ownership, `&`/`&mut`, structs, enums, `match`, `if let`, `while`,
`for`, `?`, generics, traits, closures, and largely the same std names (`Vec`, `String`, `Option`,
`Result`, `&str`, `&[T]`). Write a body as you would in Rust. These are the differences.

## 1. Operators are not checked at run time

`a + b`, `a - b`, `a * b`, `-a`, `a / b`, `a % b`, `a << n`, `a[i]`, `&a[i..j]` and `n as T` leave
proof obligations instead of run-time checks, and this build proves nothing. So an overflow, an
underflow, a bad index or a lossy cast is a SILENT bug: no panic, just a wrong value or a crash.

- Use `checked_add`, `checked_sub`, `checked_mul` (give `Option`), `saturating_add`,
  `saturating_sub`, `wrapping_sub` where a value could leave its range.
- Use `.get(i)` / `.get_mut(i)` (give `Option<&T>` / `Option<&mut T>`) instead of `a[i]`, unless
  the index is in bounds by construction.
- `lo + (hi - lo) / 2` with `lo <= hi` cannot overflow; `x + 1` at `u64::MAX` does.

```rattle
let d: u64 = (b as u64).wrapping_sub(b'0' as u64); // a byte below `0` wraps to a large number
let next = acc.checked_mul(10)?.checked_add(d)?;     // `None` on overflow
match v.get(i) { Some(x) => *x, None => 0 }
```

## 2. Panics abort

There is no unwinding: `panic!`, `todo!`, `unreachable!`, `assert!`, `unwrap()`/`expect()` on
`None`/`Err`, `Vec::insert(i, _)` with `i > len`, `Vec::remove(i)` with `i >= len`, and slicing out
of range kill the whole process with `SIGILL`. A body must not panic on any input.

## 3. Types are linear unless they implement `Drop`

A value of a linear type must be consumed exactly once; letting it go out of scope is an error.
`#[derive(Drop)]` makes a type affine like in Rust (`KvMap` derives it). `Copy` types (integers,
`bool`, `char`, `&T`, `Option<u64>`, `Tie`, `ParseError`) need nothing. `Vec<u64>` and `String`
have `Drop`. Generic code that drops a `T` needs `T: Drop`. Closures passed to library methods
have a `+ Drop` bound, which ordinary closures meet.

## 4. Unsized types are library structs

`str`, `[T]` and `dyn Trait` are not types. `&str`, `&[T]`, `&mut [T]` are two-word library
structs, used exactly as in Rust: `text.as_bytes()` gives `&[u8]`, `for b in bytes { .. }` gives
`&u8` items, `bytes.len()`, `bytes.get(i)`. There is no `&mut str`.

## 5. Contracts

`#[total]` (does not panic and ends), `requires { .. }`, `ensures { .. }` go between the signature
and the body. The text inside their braces is AnTT (a logic), never run, and in this build not
even checked. The concept already has them: you write only the body block `{ .. }` below them.

## 6. The library

Methods confirmed in `library/` (same meaning as Rust's):

- integers (`u8`, `u64`, `usize`): `checked_add`, `checked_sub`, `checked_mul`, `saturating_add`,
  `saturating_sub`, `saturating_mul`, `wrapping_add`, `wrapping_sub`, `min`, `max`, `u64::MAX`;
  `b'0'` is a `u8` literal; `x as u64` widens, `d as char` for a `u8` `d`.
- `Vec<T>`: `Vec::new()`, `with_capacity`, `len`, `is_empty`, `push`, `pop`, `insert(index,
  value)`, `remove(index) -> T`, `truncate`, `get`, `get_mut`, `iter`, `as_slice`, `binary_search`.
- `String`: `String::new()`, `with_capacity`, `push(char)`, `push_str(&str)`, `len`, `is_empty`,
  `as_str`, `as_bytes`.
- `&str`: `len`, `is_empty`, `as_bytes`, `bytes`, `chars`, `split_once(',')` (splits at the FIRST
  match, `Option<(&str, &str)>`), `split`, `find`, `starts_with`, `strip_prefix`, `trim`.
  `str::parse::<u64>()` exists but accepts a leading `+`, so it is NOT a strict digits-only parser.
- `&[T]`: `len`, `is_empty`, `get`, `get_mut`, `iter`, `split_at`, `for x in slice`.
- `Option`: `is_some`, `is_none`, `copied`, `map`, `and_then`, `unwrap_or`, `ok_or`, `?`.
  `Result`: `is_ok`, `is_err`, `ok`, `map`, `map_err`, `?`.
- Ranges `0..n` iterate; arrays `[0u8; 20]` with `.get_mut(i)` work.

A library example in plain Rattle (`library/core/src/str/parse.rt`, cut down):

```rattle
fn parse_digits(digits: &[u8], most: u64) -> Result<u64, ParseIntError> {
    let (mut index, mut value) = (0, 0u64);
    if digits.len() == 0 {
        return Err(ParseIntError { kind: IntErrorKind::InvalidDigit });
    }
    while index < digits.len() {
        // A byte below `0` wraps around to a large number.
        let digit = wrapping_sub(digits[index] as u64, b'0' as u64);
        if digit > 9 {
            return Err(ParseIntError { kind: IntErrorKind::InvalidDigit });
        }
        // ... overflow check before `value * 10 + digit` ...
        value = value * 10 + digit;
        index += 1;
    }
    Ok(value)
}
```

and from `library/std/src/fmt/integer/exponent.rt`:

```rattle
let mut text = String::with_capacity(ROOM);
text.push_str(marker);
if exponent >= 10 {
    text.push((b'0' + exponent / 10) as char);
}
text.push((b'0' + exponent % 10) as char);
```
