#![forbid(unsafe_code)]
//! Zero-dependency, modular, security-hardened CISSE library and OpenAPI v3 management service.

pub mod error;
pub mod http_server;
pub mod model;
pub mod parser;
pub mod resolver;
pub mod scanner;
pub mod security;
pub mod serializer;
pub mod service;
pub mod types;

pub use error::{CisseError, CisseResult};
pub use model::{
    CisseArray, CisseDocument, CisseEntity, CisseNode, CisseScalar, CisseType, JsonValue,
    ScalarValue,
};
pub use security::SecurityPolicy;
pub use serializer::FormatOptions;
pub use service::{CisseManagementApi, CisseManagementService, ValidationReport, OPENAPI_V3_SPEC};

/// Parse a UTF-8 CISSE document string, resolve acyclic references, and project to JSON values
/// under the bounds enforced by `policy`.
pub fn loads(source: &str, policy: SecurityPolicy) -> CisseResult<Vec<JsonValue>> {
    let doc = parser::parse_document(source, policy)?;
    let resolved = resolver::resolve_references(&doc, policy)?;
    resolver::project_document(&resolved, policy)
}

/// Validate raw byte length against `policy.max_bytes`, decode strict UTF-8, and parse the CISSE document.
pub fn loads_bytes(data: &[u8], policy: SecurityPolicy) -> CisseResult<Vec<JsonValue>> {
    policy.validate()?;
    if data.len() > policy.max_bytes {
        return Err(CisseError::security(format!(
            "Payload size {} exceeds max_bytes ({})",
            data.len(),
            policy.max_bytes
        )));
    }
    let source = std::str::from_utf8(data).map_err(|e| {
        CisseError::syntax(format!("Invalid UTF-8 byte sequence: {e}"), e.valid_up_to())
    })?;
    loads(source, policy)
}

/// Serialize a `CisseDocument` into a CISSE string while enforcing depth and byte-size limits.
pub fn dumps(
    doc: &CisseDocument,
    options: FormatOptions,
    policy: SecurityPolicy,
) -> CisseResult<String> {
    serializer::serialize_document(doc, options, policy)
}
