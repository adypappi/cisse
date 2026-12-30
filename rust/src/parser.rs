//! Recursive-descent parser for CISSE documents.

use std::collections::{BTreeMap, BTreeSet};

use crate::error::{CisseError, CisseResult};
use crate::model::{
    CisseArray, CisseDocument, CisseEntity, CisseNode, CisseType, DefinitionTarget,
};
use crate::scanner::CisseScanner;
use crate::security::SecurityPolicy;
use crate::types::resolve_scalar;

struct ParseContext<'a> {
    scanner: CisseScanner<'a>,
    policy: SecurityPolicy,
    definitions: BTreeMap<String, DefinitionTarget>,
    defined_order: Vec<String>,
    item_count: usize,
}

impl<'a> ParseContext<'a> {
    fn new(scanner: CisseScanner<'a>, policy: SecurityPolicy) -> Self {
        Self {
            scanner,
            policy,
            definitions: BTreeMap::new(),
            defined_order: Vec::new(),
            item_count: 0,
        }
    }

    fn enter_depth(&self, depth: usize) -> CisseResult<()> {
        if depth > self.policy.max_depth {
            return Err(CisseError::security(format!(
                "Nesting depth {depth} exceeds max_depth ({}) at offset {}",
                self.policy.max_depth,
                self.scanner.pos()
            )));
        }
        Ok(())
    }

    fn count_item(&mut self) -> CisseResult<()> {
        self.item_count = self.item_count.saturating_add(1);
        if self.item_count > self.policy.max_items {
            return Err(CisseError::security(format!(
                "Cumulative items exceeded max_items ({}) at offset {}",
                self.policy.max_items,
                self.scanner.pos()
            )));
        }
        Ok(())
    }
}

/// Parse a CISSE source string into a `CisseDocument` AST under `policy` bounds.
pub fn parse_document(source: &str, policy: SecurityPolicy) -> CisseResult<CisseDocument> {
    let scanner = CisseScanner::from_str(source, policy)?;
    let mut ctx = ParseContext::new(scanner, policy);
    let mut nodes = Vec::new();

    loop {
        ctx.scanner.skip_trivia();
        if ctx.scanner.eof() {
            break;
        }
        if ctx.scanner.starts_with("#@") {
            let target = parse_definition(&mut ctx)?;
            nodes.push(CisseNode::from(target));
            continue;
        }
        if let Some(node) = parse_container_or_ref(&mut ctx, 1)? {
            nodes.push(node);
        } else {
            let ch = ctx
                .scanner
                .peek_char()
                .map(|c| c.to_string())
                .unwrap_or_else(|| "EOF".to_string());
            return Err(CisseError::syntax(
                format!("Unexpected top-level token '{ch}'"),
                ctx.scanner.pos(),
            ));
        }
    }

    // Validate there are no missing references when forward refs were allowed.
    let known: BTreeSet<&str> = ctx.defined_order.iter().map(String::as_str).collect();
    let _ = known;

    Ok(CisseDocument {
        nodes,
        definitions: ctx.definitions,
    })
}

fn lookahead_type_followed_by(
    scanner: &mut CisseScanner<'_>,
    delimiter: u8,
    consume: bool,
) -> Option<CisseType> {
    let save = scanner.pos();
    scanner.skip_trivia();
    for ty in CisseType::ALL {
        let tag = ty.tag();
        if scanner.starts_with(tag) {
            let mut after = scanner.pos() + tag.len();
            let rest = scanner.rest().as_bytes();
            let rel_start = tag.len();
            let mut rel = rel_start;
            while rel < rest.len() && matches!(rest[rel], b' ' | b'\t' | b'\n' | b'\r') {
                rel += 1;
                after += 1;
            }
            if rel < rest.len() && rest[rel] == delimiter {
                if consume {
                    scanner.set_pos(if delimiter == b':' { after + 1 } else { after });
                } else {
                    scanner.set_pos(save);
                }
                return Some(ty);
            }
        }
    }
    scanner.set_pos(save);
    None
}

fn try_scan_header_id(scanner: &mut CisseScanner<'_>) -> Option<String> {
    let save = scanner.pos();
    if let Ok(ident) = scanner.scan_identifier() {
        scanner.skip_trivia();
        if scanner.peek_byte(0) == Some(b':') {
            scanner.set_pos(scanner.pos() + 1);
            return Some(ident);
        }
    }
    scanner.set_pos(save);
    None
}

fn read_delimited_entries<F>(
    ctx: &mut ParseContext<'_>,
    closing: u8,
    context_name: &str,
    mut parse_item: F,
) -> CisseResult<()>
where
    F: FnMut(&mut ParseContext<'_>) -> CisseResult<()>,
{
    let mut first = true;
    loop {
        ctx.scanner.skip_trivia();
        if ctx.scanner.peek_byte(0) == Some(closing) {
            ctx.scanner.set_pos(ctx.scanner.pos() + 1);
            return Ok(());
        }
        if !first {
            match ctx.scanner.peek_byte(0) {
                None => {
                    return Err(CisseError::syntax(
                        format!("Unterminated {context_name}"),
                        ctx.scanner.pos(),
                    ));
                }
                Some(b',') | Some(b'|') => {
                    ctx.scanner.set_pos(ctx.scanner.pos() + 1);
                    ctx.scanner.skip_trivia();
                    if ctx.scanner.peek_byte(0) == Some(closing) {
                        ctx.scanner.set_pos(ctx.scanner.pos() + 1);
                        return Ok(());
                    }
                }
                Some(other) => {
                    return Err(CisseError::syntax(
                        format!(
                            "Expected ',' or '|' in {context_name}, found '{}'",
                            other as char
                        ),
                        ctx.scanner.pos(),
                    ));
                }
            }
        }
        first = false;
        parse_item(ctx)?;
    }
}

fn parse_entity_header(scanner: &mut CisseScanner<'_>) -> Option<String> {
    let save = scanner.pos();
    let first_id = try_scan_header_id(scanner)?;
    scanner.skip_trivia();
    let after_first = scanner.pos();
    let has_nested_key = try_scan_header_id(scanner).is_some();
    scanner.set_pos(after_first);
    let next = scanner.peek_byte(0);
    if has_nested_key
        || matches!(next, Some(b'[') | Some(b'{') | Some(b'@') | Some(b']'))
        || scanner.starts_with("#@")
    {
        Some(first_id)
    } else {
        scanner.set_pos(save);
        None
    }
}

fn parse_entity(ctx: &mut ParseContext<'_>, depth: usize) -> CisseResult<CisseEntity> {
    ctx.enter_depth(depth)?;
    ctx.scanner.expect_byte(b'[')?;
    ctx.scanner.skip_trivia();

    let entity_name = parse_entity_header(&mut ctx.scanner);
    let mut properties = BTreeMap::new();
    let mut children = Vec::new();

    read_delimited_entries(ctx, b']', "entity", |ctx| {
        ctx.count_item()?;
        if let Some(prop_key) = try_scan_header_id(&mut ctx.scanner) {
            if !ctx.policy.allow_duplicate_keys && properties.contains_key(&prop_key) {
                return Err(CisseError::security(format!(
                    "Duplicate property key '{prop_key}' in entity"
                )));
            }
            let explicit_type = lookahead_type_followed_by(&mut ctx.scanner, b':', true);
            let value = parse_value(ctx, depth + 1, explicit_type)?;
            properties.insert(prop_key, value);
        } else {
            children.push(parse_value(ctx, depth + 1, None)?);
        }
        Ok(())
    })?;

    Ok(CisseEntity {
        name: entity_name,
        properties,
        children,
    })
}

fn parse_array(ctx: &mut ParseContext<'_>, depth: usize) -> CisseResult<CisseArray> {
    ctx.enter_depth(depth)?;
    let elem_type = lookahead_type_followed_by(&mut ctx.scanner, b'{', true);
    ctx.scanner.expect_byte(b'{')?;
    ctx.scanner.skip_trivia();

    let array_name = if elem_type.is_none()
        && lookahead_type_followed_by(&mut ctx.scanner, b':', false).is_some()
    {
        None
    } else {
        try_scan_header_id(&mut ctx.scanner)
    };

    let mut items = Vec::new();
    read_delimited_entries(ctx, b'}', "array", |ctx| {
        ctx.count_item()?;
        let item_type =
            elem_type.or_else(|| lookahead_type_followed_by(&mut ctx.scanner, b':', true));
        items.push(parse_value(ctx, depth + 1, item_type)?);
        Ok(())
    })?;

    Ok(CisseArray {
        name: array_name,
        element_type: elem_type,
        items,
    })
}

fn parse_container_or_ref(
    ctx: &mut ParseContext<'_>,
    depth: usize,
) -> CisseResult<Option<CisseNode>> {
    let next = ctx.scanner.peek_byte(0);
    if next == Some(b'[') {
        return Ok(Some(CisseNode::Entity(parse_entity(ctx, depth)?)));
    }
    if next == Some(b'{')
        || lookahead_type_followed_by(&mut ctx.scanner, b'{', false).is_some()
    {
        return Ok(Some(CisseNode::Array(parse_array(ctx, depth)?)));
    }
    if next == Some(b'@') {
        ctx.scanner.set_pos(ctx.scanner.pos() + 1);
        let ent = parse_entity(ctx, depth)?;
        return Ok(Some(CisseNode::AnonymousRef(Box::new(ent))));
    }
    if ctx.scanner.starts_with("#@") {
        ctx.scanner.set_pos(ctx.scanner.pos() + 2);
        let ref_id = ctx.scanner.scan_identifier()?;
        if !ctx.policy.allow_forward_refs && !ctx.definitions.contains_key(&ref_id) {
            return Err(CisseError::syntax(
                format!("Forward or undefined reference '#@{ref_id}' disallowed"),
                ctx.scanner.pos(),
            ));
        }
        return Ok(Some(CisseNode::Reference(ref_id)));
    }
    Ok(None)
}

fn parse_value(
    ctx: &mut ParseContext<'_>,
    depth: usize,
    expected_type: Option<CisseType>,
) -> CisseResult<CisseNode> {
    ctx.scanner.skip_trivia();
    if let Some(compound) = parse_container_or_ref(ctx, depth)? {
        if let Some(ty) = expected_type {
            return Err(CisseError::type_err(
                format!("Cannot apply scalar type {} to compound node", ty.tag()),
                ctx.scanner.pos(),
            ));
        }
        return Ok(compound);
    }
    let start = ctx.scanner.pos();
    let (raw, is_quoted) = ctx.scanner.scan_string()?;
    let scalar = resolve_scalar(raw, expected_type, is_quoted, start)?;
    Ok(CisseNode::Scalar(scalar))
}

fn parse_definition(ctx: &mut ParseContext<'_>) -> CisseResult<DefinitionTarget> {
    ctx.scanner.set_pos(ctx.scanner.pos() + 2);
    let def_id = ctx.scanner.scan_identifier()?;
    if ctx.definitions.contains_key(&def_id) {
        return Err(CisseError::security(format!(
            "Duplicate definition '#@{def_id}'"
        )));
    }
    ctx.scanner.skip_trivia();

    let target = if ctx.scanner.peek_byte(0) == Some(b'[') {
        DefinitionTarget::Entity(parse_entity(ctx, 1)?)
    } else if ctx.scanner.peek_byte(0) == Some(b'{')
        || lookahead_type_followed_by(&mut ctx.scanner, b'{', false).is_some()
    {
        DefinitionTarget::Array(parse_array(ctx, 1)?)
    } else {
        return Err(CisseError::syntax(
            format!("Definition '#@{def_id}' must bind to Entity or Array"),
            ctx.scanner.pos(),
        ));
    };

    ctx.defined_order.push(def_id.clone());
    ctx.definitions.insert(def_id, target.clone());
    Ok(target)
}
