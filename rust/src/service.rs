//! Application service layer coordinating CISSE validation, parsing, and formatting.

use std::collections::BTreeMap;

use crate::error::{CisseError, CisseResult};
use crate::model::{CisseDocument, JsonValue};
use crate::parser::parse_document;
use crate::resolver::{project_document, resolve_references};
use crate::security::SecurityPolicy;
use crate::serializer::{serialize_document, FormatOptions};

/// Embedded OpenAPI v3.0.3 YAML specification served at `GET /openapi.yaml`.
pub const OPENAPI_V3_SPEC: &str = include_str!("../openapi_v3.yaml");

/// Summary returned by `POST /v1/cisse/validate`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ValidationReport {
    pub valid: bool,
    pub node_count: usize,
    pub definition_count: usize,
}

impl ValidationReport {
    /// Serialize the validation summary into a JSON object.
    pub fn to_json(&self) -> JsonValue {
        let mut map = BTreeMap::new();
        map.insert("valid".to_string(), JsonValue::Bool(self.valid));
        map.insert("nodeCount".to_string(), JsonValue::Int(self.node_count as i64));
        map.insert(
            "definitionCount".to_string(),
            JsonValue::Int(self.definition_count as i64),
        );
        JsonValue::Object(map)
    }
}

/// Interface for CISSE format management operations.
pub trait CisseManagementApi {
    /// Return service health and version metadata as JSON.
    fn health_json(&self) -> JsonValue;
    /// Return the embedded OpenAPI v3.0.3 specification YAML.
    fn openapi_yaml(&self) -> &'static str;
    /// Validate raw CISSE bytes against syntax, type, and security invariants.
    fn validate_bytes(&self, payload: &[u8]) -> CisseResult<ValidationReport>;
    /// Parse raw CISSE bytes and project the resolved AST to JSON values.
    fn parse_bytes_to_json(&self, payload: &[u8]) -> CisseResult<Vec<JsonValue>>;
    /// Parse raw CISSE bytes and project the resolved AST to a formatted HOCON string.
    fn parse_bytes_to_hocon(&self, payload: &[u8]) -> CisseResult<String>;
    /// Canonicalize and re-serialize raw CISSE bytes using `options`.
    fn format_bytes(&self, payload: &[u8], options: FormatOptions) -> CisseResult<String>;
}

/// Default `CisseManagementApi` implementation backed by a `SecurityPolicy`.
#[derive(Debug, Clone)]
pub struct CisseManagementService {
    policy: SecurityPolicy,
}

impl Default for CisseManagementService {
    fn default() -> Self {
        Self::new(SecurityPolicy::default())
    }
}

impl CisseManagementService {
    /// Construct a management service enforcing `policy`.
    pub fn new(policy: SecurityPolicy) -> Self {
        Self { policy }
    }

    /// Return the active `SecurityPolicy`.
    pub fn policy(&self) -> SecurityPolicy {
        self.policy
    }

    /// Enforce `max_bytes` before decoding strict UTF-8.
    fn decode_checked<'a>(&self, payload: &'a [u8]) -> CisseResult<&'a str> {
        self.policy.validate()?;
        if payload.len() > self.policy.max_bytes {
            return Err(CisseError::PayloadTooLarge {
                message: format!(
                    "Payload size {} exceeds max_bytes ({})",
                    payload.len(),
                    self.policy.max_bytes
                ),
            });
        }
        std::str::from_utf8(payload).map_err(|e| {
            CisseError::syntax(format!("Invalid UTF-8 byte sequence: {e}"), e.valid_up_to())
        })
    }

    fn parse_and_resolve(&self, payload: &[u8]) -> CisseResult<CisseDocument> {
        let source = self.decode_checked(payload)?;
        let doc = parse_document(source, self.policy)?;
        resolve_references(&doc, self.policy)
    }
}

impl CisseManagementApi for CisseManagementService {
    fn health_json(&self) -> JsonValue {
        let mut map = BTreeMap::new();
        map.insert("status".to_string(), JsonValue::Str("ok".to_string()));
        map.insert("version".to_string(), JsonValue::Str("1.1.0".to_string()));
        JsonValue::Object(map)
    }

    fn openapi_yaml(&self) -> &'static str {
        OPENAPI_V3_SPEC
    }

    fn validate_bytes(&self, payload: &[u8]) -> CisseResult<ValidationReport> {
        let resolved = self.parse_and_resolve(payload)?;
        let _projected = project_document(&resolved, self.policy)?;
        Ok(ValidationReport {
            valid: true,
            node_count: resolved.nodes.len(),
            definition_count: resolved.definitions.len(),
        })
    }

    fn parse_bytes_to_json(&self, payload: &[u8]) -> CisseResult<Vec<JsonValue>> {
        let resolved = self.parse_and_resolve(payload)?;
        project_document(&resolved, self.policy)
    }

    fn parse_bytes_to_hocon(&self, payload: &[u8]) -> CisseResult<String> {
        let items = self.parse_bytes_to_json(payload)?;
        if items.len() == 1 {
            Ok(items[0].to_hocon_string(2))
        } else {
            let arr = JsonValue::Array(items);
            Ok(arr.to_hocon_string(2))
        }
    }

    fn format_bytes(&self, payload: &[u8], options: FormatOptions) -> CisseResult<String> {
        let resolved = self.parse_and_resolve(payload)?;
        let _ = project_document(&resolved, self.policy)?;
        serialize_document(&resolved, options, self.policy)
    }
}
