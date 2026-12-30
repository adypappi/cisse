//! Acyclic DAG reference resolution and bounded JSON projection.

use std::collections::{BTreeMap, BTreeSet};

use crate::error::{CisseError, CisseResult};
use crate::model::{
    CisseArray, CisseDocument, CisseEntity, CisseNode, DefinitionTarget, JsonValue, ScalarValue,
};
use crate::security::{ProjectionBudget, SecurityPolicy};

/// Resolve all `#@id` references in `doc` while rejecting cycles and enforcing `max_expanded_nodes`.
pub fn resolve_references(
    doc: &CisseDocument,
    policy: SecurityPolicy,
) -> CisseResult<CisseDocument> {
    let mut visiting = BTreeSet::new();
    let mut resolved_defs = BTreeMap::new();
    let mut expanded_count: usize = 0;

    for def_id in doc.definitions.keys() {
        resolve_def_target(
            def_id,
            doc,
            policy,
            &mut visiting,
            &mut resolved_defs,
            &mut expanded_count,
        )?;
    }

    let mut resolved_nodes = Vec::with_capacity(doc.nodes.len());
    for node in &doc.nodes {
        resolved_nodes.push(resolve_node(
            node,
            doc,
            policy,
            &mut visiting,
            &mut resolved_defs,
            &mut expanded_count,
        )?);
    }

    Ok(CisseDocument {
        nodes: resolved_nodes,
        definitions: resolved_defs,
    })
}

fn resolve_def_target(
    target_id: &str,
    doc: &CisseDocument,
    policy: SecurityPolicy,
    visiting: &mut BTreeSet<String>,
    resolved_defs: &mut BTreeMap<String, DefinitionTarget>,
    expanded_count: &mut usize,
) -> CisseResult<DefinitionTarget> {
    if visiting.contains(target_id) {
        return Err(CisseError::security(format!(
            "Cyclic reference detected involving '#@{target_id}'"
        )));
    }
    if let Some(cached) = resolved_defs.get(target_id) {
        return Ok(cached.clone());
    }
    let raw_target = doc.definitions.get(target_id).ok_or_else(|| {
        CisseError::syntax(format!("Undefined reference '#@{target_id}'"), 0)
    })?;

    visiting.insert(target_id.to_string());
    let resolved = match raw_target {
        DefinitionTarget::Entity(ent) => DefinitionTarget::Entity(resolve_entity(
            ent,
            doc,
            policy,
            visiting,
            resolved_defs,
            expanded_count,
        )?),
        DefinitionTarget::Array(arr) => DefinitionTarget::Array(resolve_array(
            arr,
            doc,
            policy,
            visiting,
            resolved_defs,
            expanded_count,
        )?),
    };
    visiting.remove(target_id);
    resolved_defs.insert(target_id.to_string(), resolved.clone());
    Ok(resolved)
}

fn resolve_node(
    node: &CisseNode,
    doc: &CisseDocument,
    policy: SecurityPolicy,
    visiting: &mut BTreeSet<String>,
    resolved_defs: &mut BTreeMap<String, DefinitionTarget>,
    expanded_count: &mut usize,
) -> CisseResult<CisseNode> {
    *expanded_count = expanded_count.saturating_add(1);
    if *expanded_count > policy.max_expanded_nodes {
        return Err(CisseError::security(format!(
            "Reference expansion exceeded max_expanded_nodes ({})",
            policy.max_expanded_nodes
        )));
    }
    match node {
        CisseNode::Reference(target_id) => {
            let target = resolve_def_target(
                target_id,
                doc,
                policy,
                visiting,
                resolved_defs,
                expanded_count,
            )?;
            Ok(CisseNode::from(target))
        }
        CisseNode::AnonymousRef(ent) => {
            let resolved_ent =
                resolve_entity(ent, doc, policy, visiting, resolved_defs, expanded_count)?;
            Ok(CisseNode::AnonymousRef(Box::new(resolved_ent)))
        }
        CisseNode::Array(arr) => Ok(CisseNode::Array(resolve_array(
            arr,
            doc,
            policy,
            visiting,
            resolved_defs,
            expanded_count,
        )?)),
        CisseNode::Entity(ent) => Ok(CisseNode::Entity(resolve_entity(
            ent,
            doc,
            policy,
            visiting,
            resolved_defs,
            expanded_count,
        )?)),
        CisseNode::Scalar(s) => Ok(CisseNode::Scalar(s.clone())),
    }
}

fn resolve_entity(
    ent: &CisseEntity,
    doc: &CisseDocument,
    policy: SecurityPolicy,
    visiting: &mut BTreeSet<String>,
    resolved_defs: &mut BTreeMap<String, DefinitionTarget>,
    expanded_count: &mut usize,
) -> CisseResult<CisseEntity> {
    let mut properties = BTreeMap::new();
    for (k, v) in &ent.properties {
        properties.insert(
            k.clone(),
            resolve_node(v, doc, policy, visiting, resolved_defs, expanded_count)?,
        );
    }
    let mut children = Vec::with_capacity(ent.children.len());
    for c in &ent.children {
        children.push(resolve_node(
            c,
            doc,
            policy,
            visiting,
            resolved_defs,
            expanded_count,
        )?);
    }
    Ok(CisseEntity {
        name: ent.name.clone(),
        properties,
        children,
    })
}

fn resolve_array(
    arr: &CisseArray,
    doc: &CisseDocument,
    policy: SecurityPolicy,
    visiting: &mut BTreeSet<String>,
    resolved_defs: &mut BTreeMap<String, DefinitionTarget>,
    expanded_count: &mut usize,
) -> CisseResult<CisseArray> {
    let mut items = Vec::with_capacity(arr.items.len());
    for item in &arr.items {
        items.push(resolve_node(
            item,
            doc,
            policy,
            visiting,
            resolved_defs,
            expanded_count,
        )?);
    }
    Ok(CisseArray {
        name: arr.name.clone(),
        element_type: arr.element_type,
        items,
    })
}

/// Project a resolved `CisseDocument` into JSON values while charging `ProjectionBudget`.
pub fn project_document(doc: &CisseDocument, policy: SecurityPolicy) -> CisseResult<Vec<JsonValue>> {
    let mut budget = ProjectionBudget::new(policy);
    let mut out = Vec::with_capacity(doc.nodes.len());
    for node in &doc.nodes {
        out.push(project_node(node, &mut budget, 1)?);
    }
    Ok(out)
}

fn project_node(
    node: &CisseNode,
    budget: &mut ProjectionBudget,
    depth: usize,
) -> CisseResult<JsonValue> {
    budget.enter(depth)?;
    match node {
        CisseNode::Scalar(s) => Ok(match &s.value {
            ScalarValue::Null => JsonValue::Null,
            ScalarValue::Bool(b) => JsonValue::Bool(*b),
            ScalarValue::Int(i) => JsonValue::Int(*i),
            ScalarValue::Real(r) => JsonValue::Real(*r),
            ScalarValue::Text(t) => JsonValue::Str(t.clone()),
        }),
        CisseNode::Reference(id) => Ok(JsonValue::Str(format!("#@{id}"))),
        CisseNode::AnonymousRef(ent) => project_entity(ent, budget, depth),
        CisseNode::Array(arr) => {
            let mut items = Vec::with_capacity(arr.items.len());
            for item in &arr.items {
                items.push(project_node(item, budget, depth + 1)?);
            }
            let val = JsonValue::Array(items);
            if let Some(name) = &arr.name {
                let mut map = BTreeMap::new();
                map.insert(name.clone(), val);
                Ok(JsonValue::Object(map))
            } else {
                Ok(val)
            }
        }
        CisseNode::Entity(ent) => project_entity(ent, budget, depth),
    }
}

fn project_entity(
    ent: &CisseEntity,
    budget: &mut ProjectionBudget,
    depth: usize,
) -> CisseResult<JsonValue> {
    let mut out = BTreeMap::new();
    for (k, v) in &ent.properties {
        out.insert(k.clone(), project_node(v, budget, depth + 1)?);
    }

    let mut unnamed = Vec::new();
    for child in &ent.children {
        if let CisseNode::Entity(child_ent) = child {
            if let Some(child_name) = &child_ent.name {
                if let JsonValue::Object(mut wrapper) = project_entity(child_ent, budget, depth + 1)?
                {
                    if let Some(body) = wrapper.remove(child_name) {
                        match out.get_mut(child_name) {
                            Some(JsonValue::Array(existing)) => existing.push(body),
                            Some(existing) => {
                                let prev = existing.clone();
                                *existing = JsonValue::Array(vec![prev, body]);
                            }
                            None => {
                                out.insert(child_name.clone(), body);
                            }
                        }
                        continue;
                    }
                }
            }
        }
        unnamed.push(project_node(child, budget, depth + 1)?);
    }

    if !unnamed.is_empty() {
        out.insert("_children".to_string(), JsonValue::Array(unnamed));
    }

    if let Some(name) = &ent.name {
        let mut wrapper = BTreeMap::new();
        wrapper.insert(name.clone(), JsonValue::Object(out));
        Ok(JsonValue::Object(wrapper))
    } else {
        Ok(JsonValue::Object(out))
    }
}
