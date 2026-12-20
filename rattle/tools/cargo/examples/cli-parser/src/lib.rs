//! The Rust side of `cli-parser`: a safe API over the proved Rattle parser.

include!(concat!(env!("OUT_DIR"), "/rattle_bindings.rs"));

/// Why a list of numbers was refused, with the byte offset where parsing stopped.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ParseError {
    NotADigit { position: usize },
    TooLarge { position: usize },
    TooMany { position: usize, max: usize },
    Empty { position: usize },
}

impl ParseError {
    pub fn position(&self) -> usize {
        match *self {
            ParseError::NotADigit { position }
            | ParseError::TooLarge { position }
            | ParseError::TooMany { position, .. }
            | ParseError::Empty { position } => position,
        }
    }
}

impl std::fmt::Display for ParseError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match *self {
            ParseError::NotADigit { position } => write!(f, "byte {position} is neither a digit nor a comma"),
            ParseError::TooLarge { position } => write!(f, "the number before byte {position} is above {}", u32::MAX),
            ParseError::TooMany { position, max } => write!(f, "more than {max} numbers (at byte {position})"),
            ParseError::Empty { position } => write!(f, "an empty number at byte {position}"),
        }
    }
}

impl std::error::Error for ParseError {}

/// Parses `3,10,250` into at most `max` numbers. All the parsing is the Rattle crate's.
pub fn parse_numbers(text: &str, max: usize) -> Result<Vec<u32>, ParseError> {
    let mut out = vec![0u32; max];
    let found = parser::parse_numbers(text.as_bytes(), &mut out);
    // The proved contract: count ≤ out.len(), position ≤ text.len(), status ≤ 4, and OK means the
    // whole text was read and at least one number was found.
    let position = found.position;
    match found.status {
        parser::OK => {
            out.truncate(found.count);
            Ok(out)
        }
        parser::NOT_A_DIGIT => Err(ParseError::NotADigit { position }),
        parser::TOO_LARGE => Err(ParseError::TooLarge { position }),
        parser::TOO_MANY => Err(ParseError::TooMany { position, max }),
        parser::EMPTY => Err(ParseError::Empty { position }),
        other => unreachable!("the parser's proved contract has status <= 4, not {other}"),
    }
}
