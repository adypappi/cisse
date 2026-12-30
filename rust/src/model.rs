//! Domain AST and zero-dependency JSON projection model.

use std::collections::BTreeMap;
use std::fmt;

/// Canonical CISSE primitive type tags in specification taxonomy order.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum CisseType {
    Dgt,
    Chr,
    Bln,
    Int,
    Rl,
    Dt,
    Tst,
    Wd,
    Str,
    Nul,
}

impl CisseType {
    /// All supported primitive types in canonical specification order.
    pub const ALL: [Self; 10] = [
        Self::Dgt,
        Self::Chr,
        Self::Bln,
        Self::Int,
        Self::Rl,
        Self::Dt,
        Self::Tst,
        Self::Wd,
        Self::Str,
        Self::Nul,
    ];

    /// Return the uppercase CISSE type tag string (e.g., `"INT"`).
    pub fn tag(self) -> &'static str {
        match self {
            Self::Dgt => "DGT",
            Self::Chr => "CHR",
            Self::Bln => "BLN",
            Self::Int => "INT",
            Self::Rl => "RL",
            Self::Dt => "DT",
            Self::Tst => "TST",
            Self::Wd => "WD",
            Self::Str => "STR",
            Self::Nul => "NUL",
        }
    }

    /// Look up a `CisseType` from its uppercase tag string.
    pub fn from_tag(tag: &str) -> Option<Self> {
        match tag {
            "DGT" => Some(Self::Dgt),
            "CHR" => Some(Self::Chr),
            "BLN" => Some(Self::Bln),
            "INT" => Some(Self::Int),
            "RL" => Some(Self::Rl),
            "DT" => Some(Self::Dt),
            "TST" => Some(Self::Tst),
            "WD" => Some(Self::Wd),
            "STR" => Some(Self::Str),
            "NUL" => Some(Self::Nul),
            _ => None,
        }
    }
}

/// Parsed scalar runtime value.
#[derive(Debug, Clone, PartialEq)]
pub enum ScalarValue {
    Null,
    Bool(bool),
    Int(i64),
    Real(f64),
    Text(String),
}

#[derive(Debug, Clone, PartialEq)]
pub struct CisseScalar {
    pub value_type: CisseType,
    pub raw: String,
    pub value: ScalarValue,
}

#[derive(Debug, Clone, PartialEq)]
pub struct CisseArray {
    pub name: Option<String>,
    pub element_type: Option<CisseType>,
    pub items: Vec<CisseNode>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct CisseEntity {
    pub name: Option<String>,
    pub properties: BTreeMap<String, CisseNode>,
    pub children: Vec<CisseNode>,
}

#[derive(Debug, Clone, PartialEq)]
pub enum CisseNode {
    Scalar(CisseScalar),
    Reference(String),
    AnonymousRef(Box<CisseEntity>),
    Array(CisseArray),
    Entity(CisseEntity),
}

#[derive(Debug, Clone, PartialEq)]
pub enum DefinitionTarget {
    Entity(CisseEntity),
    Array(CisseArray),
}

impl From<DefinitionTarget> for CisseNode {
    fn from(target: DefinitionTarget) -> Self {
        match target {
            DefinitionTarget::Entity(e) => CisseNode::Entity(e),
            DefinitionTarget::Array(a) => CisseNode::Array(a),
        }
    }
}

/// Top-level parsed CISSE document holding root nodes and `#@id` definitions.
#[derive(Debug, Clone, PartialEq)]
pub struct CisseDocument {
    pub nodes: Vec<CisseNode>,
    pub definitions: BTreeMap<String, DefinitionTarget>,
}

/// Zero-dependency JSON value representation for projection and OpenAPI responses.
#[derive(Debug, Clone, PartialEq)]
pub enum JsonValue {
    Null,
    Bool(bool),
    Int(i64),
    Real(f64),
    Str(String),
    Array(Vec<JsonValue>),
    Object(BTreeMap<String, JsonValue>),
}

impl JsonValue {
    /// Render this `JsonValue` into a compact RFC 8259 JSON string.
    pub fn to_json_string(&self) -> String {
        let mut out = String::new();
        self.write_json(&mut out);
        out
    }

    /// Render this `JsonValue` into a clean HOCON (Human-Optimized Config Object Notation) string.
    pub fn to_hocon_string(&self, indent: usize) -> String {
        let mut out = String::new();
        self.write_hocon(&mut out, indent, 0);
        if !out.ends_with('\n') {
            out.push('\n');
        }
        out
    }

    fn write_hocon(&self, out: &mut String, indent: usize, depth: usize) {
        let ind = " ".repeat(indent * depth);
        let child_ind = " ".repeat(indent * (depth + 1));
        match self {
            Self::Null => out.push_str("null"),
            Self::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            Self::Int(n) => out.push_str(&n.to_string()),
            Self::Real(r) => {
                let s = r.to_string();
                out.push_str(&s);
                if !s.contains('.') && !s.contains('e') && !s.contains('E') {
                    out.push_str(".0");
                }
            }
            Self::Str(s) => write_escaped_json_str(s, out),
            Self::Array(items) => {
                if items.is_empty() {
                    out.push_str("[]");
                } else {
                    let all_scalars = items
                        .iter()
                        .all(|it| !matches!(it, Self::Array(_) | Self::Object(_)));
                    if all_scalars && items.len() <= 4 {
                        out.push('[');
                        for (i, item) in items.iter().enumerate() {
                            if i > 0 {
                                out.push_str(", ");
                            }
                            item.write_hocon(out, indent, depth + 1);
                        }
                        out.push(']');
                    } else {
                        out.push_str("[\n");
                        for (i, item) in items.iter().enumerate() {
                            out.push_str(&child_ind);
                            item.write_hocon(out, indent, depth + 1);
                            if i + 1 < items.len() {
                                out.push(',');
                            }
                            out.push('\n');
                        }
                        out.push_str(&ind);
                        out.push(']');
                    }
                }
            }
            Self::Object(map) => {
                if map.is_empty() {
                    out.push_str("{}");
                } else {
                    out.push_str("{\n");
                    for (k, v) in map.iter() {
                        let is_ident = !k.is_empty()
                            && k.chars().all(|c| c.is_alphanumeric() || c == '_' || c == '-');
                        out.push_str(&child_ind);
                        if is_ident {
                            out.push_str(k);
                        } else {
                            write_escaped_json_str(k, out);
                        }
                        if let Self::Object(submap) = v {
                            if !submap.is_empty() {
                                out.push(' ');
                                v.write_hocon(out, indent, depth + 1);
                                out.push('\n');
                                continue;
                            }
                        }
                        out.push_str(" = ");
                        v.write_hocon(out, indent, depth + 1);
                        out.push('\n');
                    }
                    out.push_str(&ind);
                    out.push('}');
                }
            }
        }
    }

    fn write_json(&self, out: &mut String) {
        match self {
            Self::Null => out.push_str("null"),
            Self::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
            Self::Int(n) => out.push_str(&n.to_string()),
            Self::Real(r) => {
                let s = r.to_string();
                out.push_str(&s);
                if !s.contains('.') && !s.contains('e') && !s.contains('E') {
                    out.push_str(".0");
                }
            }
            Self::Str(s) => write_escaped_json_str(s, out),
            Self::Array(items) => {
                out.push('[');
                for (i, item) in items.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    item.write_json(out);
                }
                out.push(']');
            }
            Self::Object(map) => {
                out.push('{');
                for (i, (k, v)) in map.iter().enumerate() {
                    if i > 0 {
                        out.push(',');
                    }
                    write_escaped_json_str(k, out);
                    out.push(':');
                    v.write_json(out);
                }
                out.push('}');
            }
        }
    }
}

impl fmt::Display for JsonValue {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.to_json_string())
    }
}

pub fn write_escaped_json_str(s: &str, out: &mut String) {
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
}
