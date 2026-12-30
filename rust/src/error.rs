//! Error hierarchy for CISSE parsing, type validation, security limits, and HTTP/OpenAPI faults.

use std::fmt;

/// Unified error type returned by the CISSE scanner, parser, resolver, serializer, and HTTP API.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CisseError {
    /// Lexical or grammatical syntax violation at a byte offset.
    Syntax { message: String, offset: usize },
    /// Explicit type validation failure or 64-bit integer overflow.
    Type { message: String, offset: usize },
    /// Security policy breach (depth, items, bytes, cycles, duplicate keys, or expansion cap).
    Security { message: String },
    /// Malformed HTTP/API request or unsupported formatting option.
    BadRequest { message: String },
    /// Request payload exceeds the configured `max_bytes` limit (HTTP 413).
    PayloadTooLarge { message: String },
}

impl CisseError {
    /// Construct a syntax error at the given byte offset.
    pub fn syntax(message: impl Into<String>, offset: usize) -> Self {
        Self::Syntax {
            message: message.into(),
            offset,
        }
    }

    /// Construct a type error at the given byte offset.
    pub fn type_err(message: impl Into<String>, offset: usize) -> Self {
        Self::Type {
            message: message.into(),
            offset,
        }
    }

    /// Construct a security policy violation error.
    pub fn security(message: impl Into<String>) -> Self {
        Self::Security {
            message: message.into(),
        }
    }

    /// Machine-readable error category matching the OpenAPI `ErrorResponse.kind` schema.
    pub fn kind_name(&self) -> &'static str {
        match self {
            Self::Syntax { .. } => "SyntaxError",
            Self::Type { .. } => "TypeError",
            Self::Security { .. } => "SecurityError",
            Self::BadRequest { .. } => "BadRequest",
            Self::PayloadTooLarge { .. } => "PayloadTooLarge",
        }
    }

    /// Map the error variant to its corresponding HTTP status code.
    pub fn http_status(&self) -> u16 {
        match self {
            Self::PayloadTooLarge { .. } => 413,
            Self::Syntax { .. }
            | Self::Type { .. }
            | Self::Security { .. }
            | Self::BadRequest { .. } => 400,
        }
    }
}

impl fmt::Display for CisseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Syntax { message, offset } => write!(f, "{message} at offset {offset}"),
            Self::Type { message, offset } => write!(f, "{message} at offset {offset}"),
            Self::Security { message }
            | Self::BadRequest { message }
            | Self::PayloadTooLarge { message } => write!(f, "{message}"),
        }
    }
}

impl std::error::Error for CisseError {}

pub type CisseResult<T> = Result<T, CisseError>;
