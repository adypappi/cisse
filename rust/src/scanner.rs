//! Lexical scanner for CISSE UTF-8 streams.

use crate::error::{CisseError, CisseResult};
use crate::security::SecurityPolicy;
use crate::types::is_valid_iso8601_timestamp;

/// Zero-copy lexical scanner borrowing `&'a str` and enforcing byte and string budgets.
#[derive(Debug, Clone)]
pub struct CisseScanner<'a> {
    src: &'a str,
    bytes: &'a [u8],
    pos: usize,
    policy: SecurityPolicy,
}

impl<'a> CisseScanner<'a> {
    /// Construct a scanner after validating `policy` and checking `source.len() <= max_bytes`.
    pub fn from_str(source: &'a str, policy: SecurityPolicy) -> CisseResult<Self> {
        policy.validate()?;
        if source.len() > policy.max_bytes {
            return Err(CisseError::security(format!(
                "Payload size {} exceeds max_bytes ({})",
                source.len(),
                policy.max_bytes
            )));
        }
        Ok(Self {
            src: source,
            bytes: source.as_bytes(),
            pos: 0,
            policy,
        })
    }

    pub fn pos(&self) -> usize {
        self.pos
    }

    pub fn set_pos(&mut self, pos: usize) {
        self.pos = pos;
    }

    pub fn eof(&self) -> bool {
        self.pos >= self.bytes.len()
    }

    pub fn peek_byte(&self, offset: usize) -> Option<u8> {
        self.bytes.get(self.pos + offset).copied()
    }

    pub fn peek_char(&self) -> Option<char> {
        self.src[self.pos..].chars().next()
    }

    pub fn starts_with(&self, prefix: &str) -> bool {
        self.src[self.pos..].starts_with(prefix)
    }

    pub fn rest(&self) -> &'a str {
        &self.src[self.pos..]
    }

    /// Advance past ASCII whitespace and `#` (non-`#@`) or `//` single-line comments.
    pub fn skip_trivia(&mut self) {
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            if matches!(b, b' ' | b'\t' | b'\n' | b'\r') {
                self.pos += 1;
            } else if (b == b'#' && self.peek_byte(1) != Some(b'@'))
                || (b == b'/' && self.peek_byte(1) == Some(b'/'))
            {
                while self.pos < self.bytes.len()
                    && !matches!(self.bytes[self.pos], b'\n' | b'\r')
                {
                    self.pos += 1;
                }
            } else {
                break;
            }
        }
    }

    pub fn expect_byte(&mut self, expected: u8) -> CisseResult<()> {
        match self.peek_byte(0) {
            Some(b) if b == expected => {
                self.pos += 1;
                Ok(())
            }
            other => Err(CisseError::syntax(
                format!(
                    "Expected '{}', found '{}'",
                    expected as char,
                    other
                        .map(|c| (c as char).to_string())
                        .unwrap_or_else(|| "EOF".to_string())
                ),
                self.pos,
            )),
        }
    }

    /// Scan a CISSE identifier matching `[a-zA-Z_$][a-zA-Z0-9_$]*`.
    pub fn scan_identifier(&mut self) -> CisseResult<String> {
        self.skip_trivia();
        let start = self.pos;
        let Some(first) = self.peek_byte(0) else {
            return Err(CisseError::syntax("Expected valid identifier", self.pos));
        };
        if !(first.is_ascii_alphabetic() || first == b'_' || first == b'$') {
            return Err(CisseError::syntax("Expected valid identifier", self.pos));
        }
        self.pos += 1;
        while let Some(b) = self.peek_byte(0) {
            if b.is_ascii_alphanumeric() || b == b'_' || b == b'$' {
                self.pos += 1;
            } else {
                break;
            }
        }
        Ok(self.src[start..self.pos].to_string())
    }

    /// Scan either a double-quoted or unquoted scalar token, returning `(value, is_quoted)`.
    pub fn scan_string(&mut self) -> CisseResult<(String, bool)> {
        self.skip_trivia();
        if self.peek_byte(0) == Some(b'"') {
            Ok((self.scan_quoted_string()?, true))
        } else {
            Ok((self.scan_unquoted_string()?, false))
        }
    }

    fn assert_string_budget(&self, byte_count: usize) -> CisseResult<()> {
        if byte_count > self.policy.max_string_bytes {
            return Err(CisseError::security(format!(
                "String exceeds max_string_bytes ({})",
                self.policy.max_string_bytes
            )));
        }
        Ok(())
    }

    fn decode_escape(&mut self) -> CisseResult<char> {
        let Some(esc) = self.peek_byte(0) else {
            return Err(CisseError::syntax("Unterminated escape sequence", self.pos));
        };
        self.pos += 1;
        match esc {
            b'"' => Ok('"'),
            b'\\' => Ok('\\'),
            b'/' => Ok('/'),
            b'b' => Ok('\x08'),
            b'f' => Ok('\x0c'),
            b'n' => Ok('\n'),
            b'r' => Ok('\r'),
            b't' => Ok('\t'),
            b'u' => {
                if self.pos + 4 > self.bytes.len() {
                    return Err(CisseError::syntax("Invalid \\uXXXX Unicode escape", self.pos));
                }
                let hex = &self.src[self.pos..self.pos + 4];
                if !hex.bytes().all(|c| c.is_ascii_hexdigit()) {
                    return Err(CisseError::syntax("Invalid \\uXXXX Unicode escape", self.pos));
                }
                let code = u32::from_str_radix(hex, 16).map_err(|_| {
                    CisseError::syntax("Invalid \\uXXXX Unicode escape", self.pos)
                })?;
                if (0xD800..=0xDFFF).contains(&code) {
                    return Err(CisseError::syntax(
                        "Unpaired UTF-16 surrogate in \\uXXXX",
                        self.pos,
                    ));
                }
                self.pos += 4;
                char::from_u32(code)
                    .ok_or_else(|| CisseError::syntax("Invalid Unicode scalar", self.pos))
            }
            _ => Err(CisseError::syntax(
                format!("Illegal escape sequence '\\{}'", esc as char),
                self.pos - 1,
            )),
        }
    }

    fn scan_quoted_string(&mut self) -> CisseResult<String> {
        let start_offset = self.pos;
        self.expect_byte(b'"')?;
        let mut out = String::new();

        while let Some(ch) = self.peek_char() {
            let char_pos = self.pos;
            self.pos += ch.len_utf8();
            if ch == '"' {
                return Ok(out);
            }
            let code = ch as u32;
            if code <= 0x1F || code == 0x7F {
                return Err(CisseError::syntax(
                    format!("Unescaped control character 0x{code:02x}"),
                    char_pos,
                ));
            }
            let decoded = if ch == '\\' {
                self.decode_escape()?
            } else {
                ch
            };
            self.assert_string_budget(out.len() + decoded.len_utf8())?;
            out.push(decoded);
        }

        Err(CisseError::syntax(
            "Unterminated quoted string",
            start_offset,
        ))
    }

    fn try_scan_timestamp_token(&mut self) -> Option<String> {
        // Scan up to a non-colon structural delimiter or // comment.
        let rest = &self.bytes[self.pos..];
        let mut end = 0;
        while end < rest.len() {
            let b = rest[end];
            if is_structural_delim(b) && b != b':' {
                break;
            }
            if b == b'/' && rest.get(end + 1) == Some(&b'/') {
                break;
            }
            end += 1;
        }
        if end < 17 || end > 25 {
            return None;
        }
        let candidate = &self.src[self.pos..self.pos + end];
        if is_valid_iso8601_timestamp(candidate) {
            self.pos += end;
            Some(candidate.to_string())
        } else {
            None
        }
    }

    fn scan_unquoted_string(&mut self) -> CisseResult<String> {
        if let Some(tst) = self.try_scan_timestamp_token() {
            return Ok(tst);
        }

        let start = self.pos;
        while let Some(ch) = self.peek_char() {
            let b = ch as u32;
            if ch.is_ascii() && is_structural_delim(ch as u8) {
                break;
            }
            if ch == '/' && self.peek_byte(1) == Some(b'/') {
                break;
            }
            if b <= 0x1F || b == 0x7F {
                return Err(CisseError::syntax(
                    format!("Control character 0x{b:02x} in token"),
                    self.pos,
                ));
            }
            self.pos += ch.len_utf8();
        }

        if self.pos == start {
            let found = self
                .peek_char()
                .map(|c| c.to_string())
                .unwrap_or_else(|| "EOF".to_string());
            return Err(CisseError::syntax(
                format!("Unexpected token '{found}'"),
                self.pos,
            ));
        }

        let token = &self.src[start..self.pos];
        self.assert_string_budget(token.len())?;
        Ok(token.to_string())
    }
}

pub fn is_structural_delim(b: u8) -> bool {
    matches!(
        b,
        b'[' | b']'
            | b'{'
            | b'}'
            | b':'
            | b'#'
            | b'@'
            | b','
            | b'|'
            | b'"'
            | b'\\'
            | b'\n'
            | b'\r'
            | b'\t'
            | b' '
    )
}
