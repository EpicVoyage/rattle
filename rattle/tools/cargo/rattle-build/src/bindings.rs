// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! Rust bindings from a Rattle crate's exports.
//!
//! The source of truth for the types is the export's own header in the `.rt` source: an
//! `extern "C" fn` with `#[unsafe(no_mangle)]` or `#[unsafe(export_name = "..")]`, and the
//! `#[repr(C)]` structs and integer constants of the same crate. The names are then checked against the
//! linked object's symbols (`check_symbols`), so a binding that the object lacks, or an export that no
//! binding covers, fails the build. Only the forms that Rattle's C boundary takes are bound (see
//! `compiler/backend/abi/ffi/README.md`); anything else is an error that names the item.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;

// ------------------------------------------------------------------------------------------- lexing

#[derive(Clone, Debug, PartialEq)]
enum Tok {
    Ident(String),
    Lifetime,
    /// A string, char or number literal, as written.
    Lit(String),
    Punct(char),
    /// A `///` comment's text.
    Doc(String),
}

#[derive(Clone, Debug)]
struct Token {
    tok: Tok,
    start: usize,
    end: usize,
}

fn lex(text: &str) -> Vec<Token> {
    let chars: Vec<(usize, char)> = text.char_indices().collect();
    let at = |i: usize| chars.get(i).map(|c| c.1);
    let offset = |i: usize| chars.get(i).map(|c| c.0).unwrap_or(text.len());
    let mut out = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i].1;
        let start = offset(i);
        if c.is_whitespace() {
            i += 1;
        } else if c == '/' && at(i + 1) == Some('/') {
            let doc = at(i + 2) == Some('/') && at(i + 3) != Some('/');
            let mut j = i;
            while j < chars.len() && chars[j].1 != '\n' {
                j += 1;
            }
            if doc {
                let body = &text[offset(i + 3)..offset(j)];
                out.push(Token { tok: Tok::Doc(body.strip_prefix(' ').unwrap_or(body).to_string()), start, end: offset(j) });
            }
            i = j;
        } else if c == '/' && at(i + 1) == Some('*') {
            let (mut depth, mut j) = (1, i + 2);
            while j < chars.len() && depth > 0 {
                if chars[j].1 == '/' && at(j + 1) == Some('*') {
                    depth += 1;
                    j += 2;
                } else if chars[j].1 == '*' && at(j + 1) == Some('/') {
                    depth -= 1;
                    j += 2;
                } else {
                    j += 1;
                }
            }
            i = j;
        } else if c == '"' || ((c == 'b' || c == 'r') && matches!(at(i + 1), Some('"') | Some('#') | Some('r'))
            && raw_or_byte_string(&chars, i).is_some())
        {
            let j = if c == '"' { quoted(&chars, i, '"') } else { raw_or_byte_string(&chars, i).unwrap() };
            out.push(Token { tok: Tok::Lit(text[start..offset(j)].to_string()), start, end: offset(j) });
            i = j;
        } else if c == 'b' && at(i + 1) == Some('\'') {
            let j = quoted(&chars, i + 1, '\'');
            out.push(Token { tok: Tok::Lit(text[start..offset(j)].to_string()), start, end: offset(j) });
            i = j;
        } else if c == '\'' {
            // 'x' and '\n' are chars; anything else is a lifetime (or AnTT's prime, which no item here needs).
            if at(i + 1) == Some('\\') || (at(i + 1).is_some() && at(i + 2) == Some('\'')) {
                let j = quoted(&chars, i, '\'');
                out.push(Token { tok: Tok::Lit(text[start..offset(j)].to_string()), start, end: offset(j) });
                i = j;
            } else {
                let mut j = i + 1;
                while at(j).is_some_and(|c| c.is_alphanumeric() || c == '_') {
                    j += 1;
                }
                out.push(Token { tok: Tok::Lifetime, start, end: offset(j) });
                i = j;
            }
        } else if c.is_ascii_digit() {
            let mut j = i;
            while at(j).is_some_and(|c| c.is_ascii_alphanumeric() || c == '_') {
                j += 1;
            }
            out.push(Token { tok: Tok::Lit(text[start..offset(j)].to_string()), start, end: offset(j) });
            i = j;
        } else if c.is_alphabetic() || c == '_' {
            let mut j = i;
            while at(j).is_some_and(|c| c.is_alphanumeric() || c == '_') {
                j += 1;
            }
            let mut word = text[start..offset(j)].to_string();
            if word == "r" && at(j) == Some('#') {
                // r#ident
                let mut k = j + 1;
                while at(k).is_some_and(|c| c.is_alphanumeric() || c == '_') {
                    k += 1;
                }
                word = text[offset(j + 1)..offset(k)].to_string();
                j = k;
            }
            out.push(Token { tok: Tok::Ident(word), start, end: offset(j) });
            i = j;
        } else {
            out.push(Token { tok: Tok::Punct(c), start, end: offset(i + 1) });
            i += 1;
        }
    }
    out
}

/// The index after a literal that starts with `quote` at `i`.
fn quoted(chars: &[(usize, char)], i: usize, quote: char) -> usize {
    let mut j = i + 1;
    while j < chars.len() {
        match chars[j].1 {
            '\\' => j += 2,
            c if c == quote => return j + 1,
            _ => j += 1,
        }
    }
    j
}

/// b"..", r"..", r#".."#, br#".."#: the index after it, if `i` starts one.
fn raw_or_byte_string(chars: &[(usize, char)], i: usize) -> Option<usize> {
    let at = |k: usize| chars.get(k).map(|c| c.1);
    let mut j = i;
    let byte = at(j) == Some('b');
    if byte {
        j += 1;
    }
    let raw = at(j) == Some('r');
    if raw {
        j += 1;
    }
    if !raw {
        return (byte && at(j) == Some('"')).then(|| quoted(chars, j, '"'));
    }
    let mut hashes = 0;
    while at(j) == Some('#') {
        hashes += 1;
        j += 1;
    }
    if at(j) != Some('"') {
        return None;
    }
    j += 1;
    while j < chars.len() {
        if chars[j].1 == '"' && (1..=hashes).all(|h| at(j + h) == Some('#')) {
            return Some(j + 1 + hashes);
        }
        j += 1;
    }
    Some(j)
}

// ------------------------------------------------------------------------------------------- types

#[derive(Clone, Debug, PartialEq)]
pub enum Ty {
    Unit,
    Scalar(&'static str),
    /// A struct of the crate, by name.
    Named(String),
    Ref { mutable: bool, inner: Box<Ty> },
    Ptr { mutable: bool, inner: Box<Ty> },
    Slice(Box<Ty>),
    Option(Box<Ty>),
    /// `c_void`, only behind a pointer.
    Void,
}

const SCALARS: [&str; 14] =
    ["u8", "u16", "u32", "u64", "usize", "i8", "i16", "i32", "i64", "isize", "f32", "f64", "bool", "char"];

/// `core::ffi`'s aliases, as on arm64 macOS.
fn c_alias(name: &str) -> Option<&'static str> {
    Some(match name {
        "c_char" | "c_schar" => "i8",
        "c_uchar" => "u8",
        "c_short" => "i16",
        "c_ushort" => "u16",
        "c_int" => "i32",
        "c_uint" => "u32",
        "c_long" | "c_longlong" => "i64",
        "c_ulong" | "c_ulonglong" => "u64",
        "c_float" => "f32",
        "c_double" => "f64",
        _ => return None,
    })
}

struct Parser<'a> {
    toks: &'a [Token],
    pos: usize,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> Option<&'a Tok> {
        self.toks.get(self.pos).map(|t| &t.tok)
    }
    fn peek_at(&self, k: usize) -> Option<&'a Tok> {
        self.toks.get(self.pos + k).map(|t| &t.tok)
    }
    fn is_punct(&self, c: char) -> bool {
        self.peek() == Some(&Tok::Punct(c))
    }
    fn is_ident(&self, word: &str) -> bool {
        matches!(self.peek(), Some(Tok::Ident(w)) if w == word)
    }
    fn bump(&mut self) -> Option<&'a Tok> {
        let t = self.peek();
        self.pos += 1;
        t
    }
    /// Skips a balanced group that starts here with `(`, `[` or `{`.
    fn skip_group(&mut self) {
        let mut depth = 0i32;
        while let Some(t) = self.bump() {
            match t {
                Tok::Punct('(' | '[' | '{') => depth += 1,
                Tok::Punct(')' | ']' | '}') => {
                    depth -= 1;
                    if depth <= 0 {
                        return;
                    }
                }
                _ => {}
            }
        }
    }
    fn ident(&mut self) -> Result<String, String> {
        match self.bump() {
            Some(Tok::Ident(w)) => Ok(w.clone()),
            other => Err(format!("expected a name, found {other:?}")),
        }
    }

    /// A type, up to the first token that can't continue one.
    fn ty(&mut self) -> Result<Ty, String> {
        if self.is_punct('&') {
            self.bump();
            if self.peek() == Some(&Tok::Lifetime) {
                self.bump();
            }
            let mutable = self.is_ident("mut");
            if mutable {
                self.bump();
            }
            if self.is_punct('[') {
                self.bump();
                let inner = self.ty()?;
                if !self.is_punct(']') {
                    return Err("an array type isn't bound; use a slice".into());
                }
                self.bump();
                return Ok(Ty::Ref { mutable, inner: Box::new(Ty::Slice(Box::new(inner))) });
            }
            return Ok(Ty::Ref { mutable, inner: Box::new(self.ty()?) });
        }
        if self.is_punct('*') {
            self.bump();
            let mutable = match self.ident()?.as_str() {
                "mut" => true,
                "const" => false,
                other => return Err(format!("`*{other}` is not a pointer type")),
            };
            return Ok(Ty::Ptr { mutable, inner: Box::new(self.ty()?) });
        }
        if self.is_punct('(') && self.peek_at(1) == Some(&Tok::Punct(')')) {
            self.pos += 2;
            return Ok(Ty::Unit);
        }
        // A path: the last segment names it.
        let mut name = self.ident()?;
        while self.is_punct(':') && self.peek_at(1) == Some(&Tok::Punct(':')) {
            self.pos += 2;
            name = self.ident()?;
        }
        if name == "Option" && self.is_punct('<') {
            self.bump();
            let inner = self.ty()?;
            if !self.is_punct('>') {
                return Err("Option<..> is not closed".into());
            }
            self.bump();
            return Ok(Ty::Option(Box::new(inner)));
        }
        if self.is_punct('<') {
            return Err(format!("the generic type `{name}<..>` isn't bound"));
        }
        if let Some(s) = SCALARS.iter().find(|s| **s == name) {
            return Ok(Ty::Scalar(s));
        }
        if let Some(s) = c_alias(&name) {
            return Ok(Ty::Scalar(s));
        }
        if name == "c_void" {
            return Ok(Ty::Void);
        }
        Ok(Ty::Named(name))
    }
}

// ------------------------------------------------------------------------------------------- items

#[derive(Debug)]
pub struct Param {
    pub name: String,
    pub ty: Ty,
}

#[derive(Debug)]
pub struct Export {
    /// The C name.
    pub symbol: String,
    /// The Rattle function's name.
    pub name: String,
    pub params: Vec<Param>,
    pub ret: Ty,
    pub is_unsafe: bool,
    pub has_requires: bool,
    /// Each clause as written.
    pub clauses: Vec<String>,
    pub docs: Vec<String>,
    pub header: String,
    pub file: String,
}

#[derive(Debug)]
pub struct Struct {
    pub name: String,
    pub repr_c: bool,
    pub copy: bool,
    pub fields: Vec<Param>,
    pub docs: Vec<String>,
    pub field_docs: Vec<Vec<String>>,
}

#[derive(Debug)]
pub struct Const {
    pub name: String,
    pub ty: &'static str,
    pub value: String,
    pub docs: Vec<String>,
}

#[derive(Default, Debug)]
pub struct Crate {
    pub exports: Vec<Export>,
    pub structs: BTreeMap<String, Struct>,
    pub consts: Vec<Const>,
}

const CLAUSE_WORDS: [&str; 9] =
    ["requires", "ensures", "total_if", "panics_only_if", "ghost", "spec", "io", "decreases", "invariant"];

/// Reads one `.rt` file's exports, structs and constants into `out`.
pub fn scan(text: &str, file: &str, out: &mut Crate) -> Result<(), String> {
    let toks = lex(text);
    let mut p = Parser { toks: &toks, pos: 0 };
    let mut attrs: Vec<String> = Vec::new();
    let mut docs: Vec<String> = Vec::new();
    let mut is_pub = false;
    while let Some(t) = p.peek() {
        match t {
            Tok::Doc(d) => {
                docs.push(d.clone());
                p.bump();
            }
            Tok::Punct('#') if p.peek_at(1) == Some(&Tok::Punct('[')) => {
                let from = p.toks[p.pos].start;
                p.bump();
                p.skip_group();
                attrs.push(text[from..p.toks[p.pos - 1].end].to_string());
            }
            Tok::Ident(w) if w == "extern" && matches!(p.peek_at(1), Some(Tok::Lit(l)) if l == "\"C\"")
                && matches!(p.peek_at(2), Some(Tok::Ident(f)) if f == "fn") =>
            {
                let is_unsafe = p.pos > 0 && p.toks[p.pos - 1].tok == Tok::Ident("unsafe".into());
                let header_start = header_start(&p);
                p.pos += 3;
                let resume = p.pos;
                match (export_symbol(&attrs), export(&mut p, text, file, is_unsafe, header_start)) {
                    (Some(symbol), Ok(Some(mut e))) => {
                        e.symbol = if symbol.is_empty() { e.name.clone() } else { symbol };
                        e.docs = std::mem::take(&mut docs);
                        out.exports.push(e);
                    }
                    (Some(_), Err(e)) => return Err(format!("{file}: an exported extern \"C\" fn: {e}")),
                    // A callback that isn't exported, or a declaration: nothing to bind.
                    (None, Err(_)) => p.pos = resume,
                    _ => {}
                }
                attrs.clear();
                docs.clear();
                is_pub = false;
            }
            Tok::Ident(w) if w == "struct" => {
                p.bump();
                let name = p.ident()?;
                let repr_c = attrs.iter().any(|a| a.replace(' ', "").contains("repr(C)"));
                let copy = attrs.iter().any(|a| a.starts_with("#[derive") && a.contains("Copy"));
                let mut s = Struct { name: name.clone(), repr_c, copy, fields: Vec::new(), docs: std::mem::take(&mut docs), field_docs: Vec::new() };
                if p.is_punct('{') {
                    if repr_c {
                        struct_fields(&mut p, &mut s).map_err(|e| format!("{file}: struct {name}: {e}"))?;
                    } else {
                        p.skip_group();
                    }
                }
                out.structs.entry(name).or_insert(s);
                attrs.clear();
                is_pub = false;
            }
            Tok::Ident(w) if w == "const" && matches!(p.peek_at(1), Some(Tok::Ident(_)))
                && p.peek_at(2) == Some(&Tok::Punct(':')) =>
            {
                p.bump();
                let name = p.ident()?;
                p.bump();
                let ty = p.ty();
                if let (Ok(Ty::Scalar(ty)), true) = (ty, p.is_punct('=')) {
                    p.bump();
                    if let (Some(Tok::Lit(value)), Some(Tok::Punct(';'))) = (p.peek(), p.peek_at(1)) {
                        if let (Some(value), true) = (integer_value(value, ty), is_pub) {
                            out.consts.push(Const { name, ty, value, docs: std::mem::take(&mut docs) });
                        }
                    }
                }
                attrs.clear();
                docs.clear();
                is_pub = false;
            }
            Tok::Ident(w) if w == "pub" => {
                p.bump();
                is_pub = true;
                if p.is_punct('(') {
                    p.skip_group();
                }
            }
            Tok::Ident(w) if matches!(w.as_str(), "unsafe" | "default") => {
                p.bump();
            }
            _ => {
                p.bump();
                attrs.clear();
                docs.clear();
                is_pub = false;
            }
        }
    }
    Ok(())
}

/// Where the header of the function at `p` (at `extern`) starts: its `pub` or `unsafe`.
fn header_start(p: &Parser) -> usize {
    let mut k = p.pos;
    while k > 0 && matches!(&p.toks[k - 1].tok, Tok::Ident(w) if w == "pub" || w == "unsafe") {
        k -= 1;
    }
    p.toks[k].start
}

/// `Some("")` for `no_mangle` (the function's own name), `Some(name)` for `export_name`, else `None`.
fn export_symbol(attrs: &[String]) -> Option<String> {
    for a in attrs {
        let squeezed: String = a.chars().filter(|c| !c.is_whitespace()).collect();
        if squeezed.contains("no_mangle") {
            return Some(String::new());
        }
        if let Some(at) = squeezed.find("export_name=\"") {
            let rest = &squeezed[at + 13..];
            return rest.find('"').map(|end| rest[..end].to_string());
        }
    }
    None
}

fn export(p: &mut Parser, text: &str, file: &str, is_unsafe: bool, header_start: usize) -> Result<Option<Export>, String> {
    let name = p.ident()?;
    if p.is_punct('<') {
        // Lifetimes only, which C doesn't see.
        while !p.is_punct('>') {
            p.bump().ok_or("the generics have no end")?;
        }
        p.bump();
    }
    if !p.is_punct('(') {
        return Err(format!("`{name}` has no parameter list"));
    }
    p.bump();
    let mut params = Vec::new();
    while !p.is_punct(')') {
        if p.is_ident("mut") {
            p.bump();
        }
        let pname = match p.bump() {
            Some(Tok::Ident(w)) => w.clone(),
            other => return Err(format!("`{name}`: a parameter's pattern {other:?} isn't a name")),
        };
        if !p.is_punct(':') {
            return Err(format!("`{name}`: `{pname}` has no type"));
        }
        p.bump();
        let ty = p.ty().map_err(|e| format!("`{name}`, parameter `{pname}`: {e}"))?;
        params.push(Param { name: if pname == "_" { format!("arg{}", params.len()) } else { pname }, ty });
        if p.is_punct(',') {
            p.bump();
        } else if !p.is_punct(')') {
            return Err(format!("`{name}`: can't read the parameters after `{}`", params.last().unwrap().name));
        }
    }
    p.bump();
    let mut ret = Ty::Unit;
    if p.is_punct('-') && p.peek_at(1) == Some(&Tok::Punct('>')) {
        p.pos += 2;
        if p.is_punct('!') {
            return Err(format!("`{name}` returns `!`, which isn't bound"));
        }
        ret = p.ty().map_err(|e| format!("`{name}`, its result: {e}"))?;
    }
    let header = text[header_start..p.toks[p.pos - 1].end].split_whitespace().collect::<Vec<_>>().join(" ");
    // The clauses, then the body: a `{` that no clause word comes before.
    let (mut clauses, mut has_requires) = (Vec::new(), false);
    loop {
        match p.peek() {
            Some(Tok::Punct('{')) => {
                p.skip_group();
                break;
            }
            Some(Tok::Punct(';')) => return Ok(None),
            Some(Tok::Ident(w)) if w == "where" => {
                return Err(format!("`{name}` has a where clause, which an export can't use"));
            }
            Some(Tok::Ident(w)) if CLAUSE_WORDS.contains(&w.as_str()) => {
                has_requires |= w == "requires";
                let from = p.toks[p.pos].start;
                while !p.is_punct('{') {
                    p.bump().ok_or_else(|| format!("`{name}`: a clause has no body"))?;
                }
                p.skip_group();
                let clause = text[from..p.toks[p.pos - 1].end].lines().map(str::trim_end).collect::<Vec<_>>().join("\n");
                clauses.push(clause);
            }
            None => return Err(format!("`{name}` has no body")),
            other => return Err(format!("`{name}`: unexpected {other:?} before its body")),
        }
    }
    Ok(Some(Export { symbol: String::new(), name, params, ret, is_unsafe, has_requires, clauses, docs: Vec::new(), header, file: file.to_string() }))
}

fn struct_fields(p: &mut Parser, s: &mut Struct) -> Result<(), String> {
    p.bump();
    let mut docs = Vec::new();
    while !p.is_punct('}') {
        match p.peek() {
            Some(Tok::Doc(d)) => {
                docs.push(d.clone());
                p.bump();
            }
            Some(Tok::Punct('#')) => {
                p.bump();
                p.skip_group();
            }
            Some(Tok::Ident(w)) if w == "pub" => {
                p.bump();
                if p.is_punct('(') {
                    p.skip_group();
                }
            }
            Some(Tok::Ident(w)) if w == "ghost" => return Err("a ghost field isn't bound".into()),
            Some(Tok::Ident(w)) if w == "mut" => return Err("unexpected `mut`".into()),
            Some(Tok::Ident(_)) => {
                let name = p.ident()?;
                if !p.is_punct(':') {
                    return Err(format!("field `{name}` has no type"));
                }
                p.bump();
                let ty = p.ty().map_err(|e| format!("field `{name}`: {e}"))?;
                s.fields.push(Param { name, ty });
                s.field_docs.push(std::mem::take(&mut docs));
                if p.is_punct(',') {
                    p.bump();
                }
            }
            None => return Err("no end".into()),
            other => return Err(format!("unexpected {other:?}")),
        }
    }
    p.bump();
    Ok(())
}

/// A decimal, hex or binary literal, or a byte char, as a Rust literal of `ty`.
fn integer_value(lit: &str, ty: &str) -> Option<String> {
    if ty == "bool" || ty == "char" || ty.starts_with('f') {
        return None;
    }
    if let Some(inner) = lit.strip_prefix("b'").and_then(|l| l.strip_suffix('\'')) {
        let byte = match inner {
            "\\n" => b'\n',
            "\\t" => b'\t',
            "\\r" => b'\r',
            "\\0" => 0,
            "\\\\" => b'\\',
            "\\'" => b'\'',
            s if s.len() == 1 => s.as_bytes()[0],
            _ => return None,
        };
        return Some(byte.to_string());
    }
    let digits: String = lit.chars().filter(|c| *c != '_').collect();
    let digits = SCALARS.iter().fold(digits, |d, s| d.strip_suffix(s).map(str::to_string).unwrap_or(d));
    let ok = if let Some(h) = digits.strip_prefix("0x") {
        !h.is_empty() && h.chars().all(|c| c.is_ascii_hexdigit())
    } else if let Some(b) = digits.strip_prefix("0b") {
        !b.is_empty() && b.chars().all(|c| c == '0' || c == '1')
    } else {
        !digits.is_empty() && digits.chars().all(|c| c.is_ascii_digit())
    };
    ok.then_some(digits)
}

// ------------------------------------------------------------------------------------------- checks

/// The exports' C names against the object's defined external symbols (less `ignore`).
pub fn check_symbols(crates: &[(String, Crate)], symbols: &[crate::macho::Symbol], ignore: &[&str]) -> Result<(), String> {
    let defined: BTreeSet<String> = symbols
        .iter()
        .filter(|s| s.defined && s.external)
        .map(|s| s.name.trim_start_matches('_').to_string())
        .filter(|n| !ignore.contains(&n.as_str()))
        .collect();
    let mut bound = BTreeSet::new();
    let mut problems = Vec::new();
    for (krate, c) in crates {
        for e in &c.exports {
            if !bound.insert(e.symbol.clone()) {
                problems.push(format!("`{}` is exported twice", e.symbol));
            }
            if !defined.contains(&e.symbol) {
                problems.push(format!(
                    "`{}` ({krate}, {}) is not in the linked object (BUGS1's `early`: an export that only C calls \
                     is dropped when the program imports nothing; rattle-build's host crate imports one function so \
                     that this can't happen, so this is a new case)",
                    e.symbol, e.file
                ));
            }
        }
    }
    for name in defined.difference(&bound) {
        problems.push(format!("the linked object exports `{name}`, which no binding covers"));
    }
    if problems.is_empty() {
        Ok(())
    } else {
        Err(problems.join("\n"))
    }
}

// ------------------------------------------------------------------------------------------- Rust

struct Gen<'a> {
    krate: &'a Crate,
    /// Structs that are only seen behind pointers: opaque handles.
    opaque: BTreeSet<String>,
}

impl Gen<'_> {
    /// The type in an `extern "C"` block or a struct field.
    fn c_ty(&self, ty: &Ty, behind_pointer: bool) -> Result<String, String> {
        Ok(match ty {
            Ty::Unit => "()".into(),
            Ty::Scalar(s) => s.to_string(),
            Ty::Void if behind_pointer => "::core::ffi::c_void".into(),
            Ty::Void => return Err("c_void is only bound behind a pointer".into()),
            Ty::Named(n) => match self.krate.structs.get(n) {
                Some(s) if s.repr_c => n.clone(),
                Some(_) if behind_pointer => n.clone(),
                Some(_) => return Err(format!("`{n}` has no #[repr(C)], so it can only cross behind a pointer")),
                None => return Err(format!("`{n}` isn't a struct of this crate")),
            },
            Ty::Ref { mutable, inner } => match &**inner {
                Ty::Slice(_) => return Err("a slice here isn't bound".into()),
                inner => format!("&{}{}", if *mutable { "mut " } else { "" }, self.c_ty(inner, true)?),
            },
            Ty::Ptr { mutable, inner } => format!("*{} {}", if *mutable { "mut" } else { "const" }, self.c_ty(inner, true)?),
            Ty::Option(inner) => match &**inner {
                Ty::Ref { .. } => format!("Option<{}>", self.c_ty(inner, true)?),
                _ => return Err("only an Option of a reference is bound".into()),
            },
            Ty::Slice(_) => return Err("a bare slice isn't bound".into()),
        })
    }

    fn mark_opaque(&mut self, ty: &Ty) {
        match ty {
            Ty::Named(n) => {
                if self.krate.structs.get(n).is_some_and(|s| !s.repr_c) {
                    self.opaque.insert(n.clone());
                }
            }
            Ty::Ref { inner, .. } | Ty::Ptr { inner, .. } | Ty::Slice(inner) | Ty::Option(inner) => self.mark_opaque(inner),
            _ => {}
        }
    }
}

fn has_pointer(ty: &Ty) -> bool {
    match ty {
        Ty::Ptr { .. } => true,
        Ty::Ref { inner, .. } | Ty::Slice(inner) | Ty::Option(inner) => has_pointer(inner),
        _ => false,
    }
}

fn has_float(ty: &Ty) -> bool {
    matches!(ty, Ty::Scalar("f32" | "f64"))
}

fn doc_lines(out: &mut String, indent: &str, lines: &[String]) {
    for l in lines {
        let _ = writeln!(out, "{indent}///{}{l}", if l.is_empty() { "" } else { " " });
    }
}

/// The module of one crate. `proved` says whether rattle-prove checked it in this build.
pub fn generate(name: &str, krate: &Crate, proved: bool) -> Result<String, String> {
    let mut g = Gen { krate, opaque: BTreeSet::new() };
    for e in &krate.exports {
        for p in &e.params {
            g.mark_opaque(&p.ty);
        }
        g.mark_opaque(&e.ret);
    }
    let mut out = String::new();
    let _ = writeln!(
        out,
        "/// The exports of the Rattle crate `{name}` ({}).\n#[allow(dead_code, non_camel_case_types, non_snake_case, clippy::all)]\npub mod {name} {{",
        if proved { "proved by rattle-prove in this build" } else { "not proved: its safe-looking calls are `unsafe fn`" }
    );
    for s in krate.structs.values().filter(|s| s.repr_c) {
        let floats = s.fields.iter().any(|f| has_float(&f.ty));
        let pointers = s.fields.iter().any(|f| has_pointer(&f.ty) || matches!(f.ty, Ty::Ref { .. } | Ty::Option(_)));
        doc_lines(&mut out, "    ", &s.docs);
        let mut derives = vec!["Debug"];
        if s.copy {
            derives.extend(["Clone", "Copy"]);
        }
        derives.push("PartialEq");
        if !floats {
            derives.push("Eq");
        }
        if !pointers {
            derives.push("Default");
        }
        let _ = writeln!(out, "    #[repr(C)]\n    #[derive({})]\n    pub struct {} {{", derives.join(", "), s.name);
        for (f, d) in s.fields.iter().zip(&s.field_docs) {
            doc_lines(&mut out, "        ", d);
            if matches!(f.ty, Ty::Ref { .. } | Ty::Option(_)) {
                return Err(format!("struct {}, field {}: a reference in a field isn't bound; use a pointer", s.name, f.name));
            }
            let ty = g.c_ty(&f.ty, false).map_err(|e| format!("struct {}, field {}: {e}", s.name, f.name))?;
            let _ = writeln!(out, "        pub {}: {ty},", f.name);
        }
        let _ = writeln!(out, "    }}\n");
    }
    for o in &g.opaque {
        let _ = writeln!(
            out,
            "    /// A Rattle value that Rust only holds behind a pointer (an opaque handle).\n    #[repr(C)]\n    pub struct {o} {{\n        _opaque: [u8; 0],\n        _marker: ::core::marker::PhantomData<(*mut u8, ::core::marker::PhantomPinned)>,\n    }}\n"
        );
    }
    for c in &krate.consts {
        doc_lines(&mut out, "    ", &c.docs);
        let _ = writeln!(out, "    pub const {}: {} = {};", c.name, c.ty, c.value);
    }
    if !krate.consts.is_empty() {
        out.push('\n');
    }
    // The raw declarations.
    let _ = writeln!(out, "    /// The exports as C declares them: a slice is its address and its length.\n    pub mod ffi {{\n        #[allow(unused_imports)]\n        use super::*;\n        #[allow(improper_ctypes)]\n        unsafe extern \"C\" {{");
    let mut wrappers = String::new();
    for e in &krate.exports {
        let mut raw = Vec::new();
        let (mut safe_params, mut args) = (Vec::new(), Vec::new());
        for p in &e.params {
            match &p.ty {
                Ty::Ref { mutable, inner } if matches!(**inner, Ty::Slice(_)) => {
                    let Ty::Slice(elem) = &**inner else { unreachable!() };
                    let elem = g.c_ty(elem, false).map_err(|err| format!("{}, `{}`: {err}", e.name, p.name))?;
                    let (ptr, m) = if *mutable { ("*mut", "mut ") } else { ("*const", "") };
                    raw.push(format!("{}_ptr: {ptr} {elem}", p.name));
                    raw.push(format!("{}_len: usize", p.name));
                    safe_params.push(format!("{}: &{m}[{elem}]", p.name));
                    args.push(format!("{}.as{}_ptr()", p.name, if *mutable { "_mut" } else { "" }));
                    args.push(format!("{}.len()", p.name));
                }
                ty => {
                    let t = g.c_ty(ty, false).map_err(|err| format!("{}, `{}`: {err}", e.name, p.name))?;
                    raw.push(format!("{}: {t}", p.name));
                    safe_params.push(format!("{}: {t}", p.name));
                    args.push(p.name.clone());
                }
            }
        }
        let ret = match &e.ret {
            Ty::Unit => String::new(),
            Ty::Ref { .. } | Ty::Option(_) => return Err(format!("{}: a reference as a result isn't bound; return a pointer", e.name)),
            ty => format!(" -> {}", g.c_ty(ty, false).map_err(|err| format!("{}, its result: {err}", e.name))?),
        };
        let link = if e.symbol == e.name { String::new() } else { format!("            #[link_name = \"{}\"]\n", e.symbol) };
        let _ = writeln!(out, "{link}            pub fn {}({}){ret};", e.name, raw.join(", "));

        let safe = proved && !e.is_unsafe && !e.has_requires && !e.params.iter().any(|p| has_pointer(&p.ty));
        doc_lines(&mut wrappers, "    ", &e.docs);
        if !e.docs.is_empty() {
            wrappers.push_str("    ///\n");
        }
        let _ = writeln!(wrappers, "    /// Rattle (`{}`):\n    ///\n    /// ```text\n    /// {}", e.file, e.header);
        for c in &e.clauses {
            for l in c.lines() {
                let _ = writeln!(wrappers, "    ///     {}", l.trim_start());
            }
        }
        wrappers.push_str("    /// ```\n");
        if !safe {
            let why = if !proved {
                "its crate wasn't proved in this build, and unproved Rattle code checks no index or overflow at run time"
            } else if e.is_unsafe {
                "it is an `unsafe extern \"C\" fn`"
            } else if e.has_requires {
                "it has a `requires`, which the caller has to meet: the proof assumes it"
            } else {
                "it takes a raw pointer"
            };
            let _ = writeln!(wrappers, "    ///\n    /// # Safety\n    ///\n    /// Not a safe fn because {why}.");
        }
        let _ = writeln!(
            wrappers,
            "    #[inline]\n    pub {}fn {}({}){ret} {{\n        super::rattle_runtime::init();\n        unsafe {{ ffi::{}({}) }}\n    }}\n",
            if safe { "" } else { "unsafe " },
            e.name,
            safe_params.join(", "),
            e.name,
            args.join(", ")
        );
    }
    let _ = writeln!(out, "        }}\n    }}\n");
    out.push_str(&wrappers);
    out.push_str("}\n");
    Ok(out)
}
