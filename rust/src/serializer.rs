//! Safe CISSE document serializer with depth and byte-budget enforcement.

use crate::error::{CisseError, CisseResult};
use crate::model::{
    CisseArray, CisseDocument, CisseEntity, CisseNode, CisseScalar, ScalarValue,
};
use crate::security::SecurityPolicy;
use crate::types::{is_valid_id, is_word_token};

/// Formatting options controlling indentation, entry separator (`|` or `,`), and explicit type tags.
#[derive(Debug, Clone, Copy)]
pub struct FormatOptions {
    pub indent: usize,
    pub separator: char,
    pub explicit_types: bool,
}

impl Default for FormatOptions {
    fn default() -> Self {
        Self {
            indent: 2,
            separator: '|',
            explicit_types: false,
        }
    }
}

/// Serialize a `CisseDocument` AST into a formatted CISSE string under `policy` bounds.
pub fn serialize_document(
    doc: &CisseDocument,
    options: FormatOptions,
    policy: SecurityPolicy,
) -> CisseResult<String> {
    policy.validate()?;
    if options.separator != ',' && options.separator != '|' {
        return Err(CisseError::BadRequest {
            message: "separator must be ',' or '|'".to_string(),
        });
    }
    let mut parts = Vec::with_capacity(doc.nodes.len());
    for node in &doc.nodes {
        parts.push(serialize_node(node, 1, 0, options, policy)?);
    }
    let out = parts.join("\n");
    if out.len() > policy.max_bytes {
        return Err(CisseError::security(format!(
            "Serialized output {} exceeds max_bytes ({})",
            out.len(),
            policy.max_bytes
        )));
    }
    Ok(out)
}

fn serialize_node(
    node: &CisseNode,
    depth: usize,
    level: usize,
    options: FormatOptions,
    policy: SecurityPolicy,
) -> CisseResult<String> {
    if depth > policy.max_depth {
        return Err(CisseError::security(format!(
            "Serialization depth {depth} exceeds max_depth ({})",
            policy.max_depth
        )));
    }

    match node {
        CisseNode::Scalar(s) => Ok(format_scalar(s, options.explicit_types)),
        CisseNode::Reference(id) => Ok(format!("#@{id}")),
        CisseNode::AnonymousRef(ent) => {
            Ok(format!("@{}", serialize_entity(ent, depth, level, options, policy)?))
        }
        CisseNode::Array(arr) => serialize_array(arr, depth, level, options, policy),
        CisseNode::Entity(ent) => serialize_entity(ent, depth, level, options, policy),
    }
}

fn serialize_entity(
    ent: &CisseEntity,
    depth: usize,
    level: usize,
    options: FormatOptions,
    policy: SecurityPolicy,
) -> CisseResult<String> {
    let mut entries = Vec::with_capacity(ent.properties.len() + ent.children.len());
    for (k, v) in &ent.properties {
        if !is_valid_id(k) {
            return Err(CisseError::syntax(
                format!("Invalid CISSE property identifier '{k}'"),
                0,
            ));
        }
        let val = serialize_node(v, depth + 1, level + 1, options, policy)?;
        entries.push(format!("{k}: {val}"));
    }
    for child in &ent.children {
        entries.push(serialize_node(child, depth + 1, level + 1, options, policy)?);
    }

    let header = match &ent.name {
        Some(name) => {
            if !is_valid_id(name) {
                return Err(CisseError::syntax(
                    format!("Invalid CISSE entity name '{name}'"),
                    0,
                ));
            }
            format!("{name}:")
        }
        None => String::new(),
    };

    if entries.is_empty() {
        return Ok(format!("[{header}]"));
    }

    if options.indent > 0 {
        let pad = " ".repeat(options.indent * (level + 1));
        let close_pad = " ".repeat(options.indent * level);
        let joiner = format!("{}\n{pad}", options.separator);
        let prefix = if header.is_empty() {
            "[\n".to_string()
        } else {
            format!("[{header}\n")
        };
        Ok(format!("{prefix}{pad}{}\n{close_pad}]", entries.join(&joiner)))
    } else {
        let joiner = format!(" {} ", options.separator);
        let prefix = if header.is_empty() {
            "[".to_string()
        } else {
            format!("[{header} ")
        };
        Ok(format!("{prefix}{}]", entries.join(&joiner)))
    }
}

fn serialize_array(
    arr: &CisseArray,
    depth: usize,
    level: usize,
    options: FormatOptions,
    policy: SecurityPolicy,
) -> CisseResult<String> {
    let type_prefix = arr
        .element_type
        .map(|t| t.tag())
        .unwrap_or("");
    let name_prefix = match &arr.name {
        Some(name) => format!("{name}: "),
        None => String::new(),
    };
    if arr.items.is_empty() {
        return Ok(format!("{type_prefix}{{{name_prefix}}}"));
    }

    let mut items = Vec::with_capacity(arr.items.len());
    for item in &arr.items {
        items.push(serialize_node(item, depth + 1, level + 1, options, policy)?);
    }

    if options.indent > 0 {
        let pad = " ".repeat(options.indent * (level + 1));
        let close_pad = " ".repeat(options.indent * level);
        let joiner = format!(",\n{pad}");
        Ok(format!(
            "{type_prefix}{{{name_prefix}\n{pad}{}\n{close_pad}}}",
            items.join(&joiner)
        ))
    } else {
        Ok(format!("{type_prefix}{{{name_prefix}{}}}", items.join(", ")))
    }
}

fn format_scalar(scalar: &CisseScalar, explicit_types: bool) -> String {
    let body = match &scalar.value {
        ScalarValue::Null => "null".to_string(),
        ScalarValue::Bool(b) => {
            if *b { "true".to_string() } else { "false".to_string() }
        }
        ScalarValue::Int(i) => i.to_string(),
        ScalarValue::Real(r) => {
            let mut s = r.to_string();
            if !s.contains('.') && !s.contains('e') && !s.contains('E') {
                s.push_str(".0");
            }
            s
        }
        ScalarValue::Text(t) => {
            if !explicit_types
                && (matches!(
                    scalar.value_type,
                    crate::model::CisseType::Dt
                        | crate::model::CisseType::Tst
                        | crate::model::CisseType::Dgt
                        | crate::model::CisseType::Wd
                ) || (is_word_token(t) && t != "true" && t != "false" && t != "null"))
            {
                t.clone()
            } else {
                quote_cisse_string(t)
            }
        }
    };

    if explicit_types {
        format!("{}: {body}", scalar.value_type.tag())
    } else {
        body
    }
}

fn quote_cisse_string(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\x08' => out.push_str("\\b"),
            '\x0c' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) <= 0x1F || (c as u32) == 0x7F => {
                out.push_str(&format!("\\u{:04x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}
