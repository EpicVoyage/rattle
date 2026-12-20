// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! The two things rattle-build does to the Mach-O object that `rattle link --target aarch64-macos`
//! writes: list its defined external symbols (to check the bindings against), and rename `_main`, the
//! runtime's start, so that Rust's own `main` stays the program's.
//!
//! Renaming changes names only. The new names are appended to a copy of the string table at the end of
//! the file and the symbols' `n_strx` point at them; code, sections, relocations (which name symbols by
//! index) and every offset before the string table stay as they are.

const MH_MAGIC_64: u32 = 0xFEED_FACF;
const CPU_TYPE_ARM64: u32 = 0x0100_000C;
const MH_OBJECT: u32 = 1;
const LC_SYMTAB: u32 = 0x2;
const N_EXT: u8 = 0x01;
const N_TYPE: u8 = 0x0E;
const N_SECT: u8 = 0x0E;
const N_STAB: u8 = 0xE0;

pub struct Symbol {
    pub name: String,
    /// Defined in a section of this object (not undefined, absolute or a debug entry).
    pub defined: bool,
    pub external: bool,
}

struct Table {
    symoff: usize,
    nsyms: usize,
    stroff: usize,
    strsize: usize,
    /// Where LC_SYMTAB's command starts.
    command: usize,
}

fn u32_at(data: &[u8], at: usize) -> Result<u32, String> {
    data.get(at..at + 4)
        .map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
        .ok_or_else(|| "the object is truncated".to_string())
}

fn table(data: &[u8]) -> Result<Table, String> {
    if u32_at(data, 0)? != MH_MAGIC_64 || u32_at(data, 4)? != CPU_TYPE_ARM64 || u32_at(data, 12)? != MH_OBJECT {
        return Err("not a relocatable arm64 Mach-O object".into());
    }
    let ncmds = u32_at(data, 16)? as usize;
    let mut offset = 32;
    for _ in 0..ncmds {
        let (cmd, size) = (u32_at(data, offset)?, u32_at(data, offset + 4)? as usize);
        if cmd == LC_SYMTAB {
            return Ok(Table {
                symoff: u32_at(data, offset + 8)? as usize,
                nsyms: u32_at(data, offset + 12)? as usize,
                stroff: u32_at(data, offset + 16)? as usize,
                strsize: u32_at(data, offset + 20)? as usize,
                command: offset,
            });
        }
        offset += size;
    }
    Err("the object has no LC_SYMTAB".into())
}

fn name_at(strings: &[u8], strx: usize) -> Result<String, String> {
    let rest = strings.get(strx..).ok_or("a symbol's name is out of the string table")?;
    let end = rest.iter().position(|&b| b == 0).ok_or("a symbol's name has no end")?;
    Ok(String::from_utf8_lossy(&rest[..end]).into_owned())
}

pub fn symbols(data: &[u8]) -> Result<Vec<Symbol>, String> {
    let t = table(data)?;
    let strings = data.get(t.stroff..t.stroff + t.strsize).ok_or("the string table is truncated")?;
    let mut out = Vec::with_capacity(t.nsyms);
    for index in 0..t.nsyms {
        let at = t.symoff + 16 * index;
        let strx = u32_at(data, at)? as usize;
        let n_type = *data.get(at + 4).ok_or("the symbol table is truncated")?;
        out.push(Symbol {
            name: name_at(strings, strx)?,
            defined: n_type & N_STAB == 0 && n_type & N_TYPE == N_SECT,
            external: n_type & N_EXT != 0,
        });
    }
    Ok(out)
}

/// The object with each symbol named `from` renamed `to`. Every `from` has to be there.
pub fn rename(data: &[u8], renames: &[(&str, &str)]) -> Result<Vec<u8>, String> {
    let t = table(data)?;
    let mut strings = data.get(t.stroff..t.stroff + t.strsize).ok_or("the string table is truncated")?.to_vec();
    let mut out = data.to_vec();
    let mut found = vec![false; renames.len()];
    for index in 0..t.nsyms {
        let at = t.symoff + 16 * index;
        let name = name_at(&strings, u32_at(data, at)? as usize)?;
        if let Some(k) = renames.iter().position(|(from, _)| *from == name) {
            let strx = u32::try_from(strings.len()).map_err(|_| "the string table is too large")?;
            out[at..at + 4].copy_from_slice(&strx.to_le_bytes());
            strings.extend_from_slice(renames[k].1.as_bytes());
            strings.push(0);
            found[k] = true;
        }
    }
    if let Some(k) = found.iter().position(|f| !f) {
        return Err(format!("the object has no symbol {}", renames[k].0));
    }
    while out.len() % 8 != 0 {
        out.push(0);
    }
    while strings.len() % 8 != 0 {
        strings.push(0);
    }
    let stroff = u32::try_from(out.len()).map_err(|_| "the object is too large")?;
    let strsize = strings.len() as u32;
    out.extend_from_slice(&strings);
    out[t.command + 16..t.command + 20].copy_from_slice(&stroff.to_le_bytes());
    out[t.command + 20..t.command + 24].copy_from_slice(&strsize.to_le_bytes());
    Ok(out)
}
