//! The Rattle parser against a Rust model of it, and (d) 8 threads calling it at once.

use cli_parser::{ParseError, parse_numbers};

/// What the Rattle parser should do, in plain Rust.
fn model(text: &str, max: usize) -> Result<Vec<u32>, ParseError> {
    let bytes = text.as_bytes();
    let (mut out, mut value, mut has_digit) = (Vec::new(), 0u64, false);
    for (i, &b) in bytes.iter().enumerate() {
        match b {
            b',' => {
                if !has_digit {
                    return Err(ParseError::Empty { position: i });
                }
                if out.len() == max {
                    return Err(ParseError::TooMany { position: i, max });
                }
                out.push(value as u32);
                value = 0;
                has_digit = false;
            }
            b'0'..=b'9' => {
                value = value * 10 + (b - b'0') as u64;
                if value > u32::MAX as u64 {
                    return Err(ParseError::TooLarge { position: i });
                }
                has_digit = true;
            }
            _ => return Err(ParseError::NotADigit { position: i }),
        }
    }
    if !has_digit {
        return Err(ParseError::Empty { position: bytes.len() });
    }
    if out.len() == max {
        return Err(ParseError::TooMany { position: bytes.len(), max });
    }
    out.push(value as u32);
    Ok(out)
}

/// A small deterministic generator of texts, most of them near-valid.
fn texts(seed: u64, count: usize) -> Vec<String> {
    let mut x = seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1;
    let mut next = move || {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        x
    };
    let alphabet = b"0123456789012345678901234567,,,,x ";
    (0..count)
        .map(|_| {
            let len = (next() % 40) as usize;
            let mut s: String = (0..len).map(|_| alphabet[(next() % alphabet.len() as u64) as usize] as char).collect();
            if next() % 7 == 0 {
                s.push_str("4294967295");
            }
            if next() % 11 == 0 {
                s.push_str("4294967296");
            }
            s
        })
        .collect()
}

#[test]
fn edges() {
    assert_eq!(parse_numbers("0", 1), Ok(vec![0]));
    assert_eq!(parse_numbers("4294967295", 1), Ok(vec![u32::MAX]));
    assert_eq!(parse_numbers("4294967296", 1), Err(ParseError::TooLarge { position: 9 }));
    assert_eq!(parse_numbers("", 4), Err(ParseError::Empty { position: 0 }));
    assert_eq!(parse_numbers("1,", 4), Err(ParseError::Empty { position: 2 }));
    assert_eq!(parse_numbers(",1", 4), Err(ParseError::Empty { position: 0 }));
    assert_eq!(parse_numbers("1", 0), Err(ParseError::TooMany { position: 1, max: 0 }));
    assert_eq!(parse_numbers("7,8,9", 3), Ok(vec![7, 8, 9]));
    assert_eq!(parse_numbers("ø", 3), Err(ParseError::NotADigit { position: 0 }));
}

#[test]
fn same_as_the_model() {
    for (k, text) in texts(1, 20_000).iter().enumerate() {
        let max = k % 9;
        assert_eq!(parse_numbers(text, max), model(text, max), "{text:?} max {max}");
    }
}

#[test]
fn eight_threads_at_once() {
    let threads: Vec<_> = (0..8u64)
        .map(|t| {
            std::thread::spawn(move || {
                let mut checked = 0;
                for round in 0..5 {
                    for (k, text) in texts(100 + t * 10 + round, 4_000).iter().enumerate() {
                        let max = (k + t as usize) % 9;
                        assert_eq!(parse_numbers(text, max), model(text, max), "thread {t}: {text:?}");
                        checked += 1;
                    }
                }
                checked
            })
        })
        .collect();
    let total: usize = threads.into_iter().map(|t| t.join().unwrap()).sum();
    assert_eq!(total, 8 * 5 * 4_000);
}
