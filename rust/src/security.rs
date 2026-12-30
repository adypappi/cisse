//! Security policy and runtime resource budgets for bounded parsing and projection.

use crate::error::{CisseError, CisseResult};

/// Configurable resource limits and parser invariants for untrusted CISSE payloads.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SecurityPolicy {
    pub max_bytes: usize,
    pub max_depth: usize,
    pub max_items: usize,
    pub max_string_bytes: usize,
    pub max_expanded_nodes: usize,
    pub allow_duplicate_keys: bool,
    pub allow_forward_refs: bool,
}

impl Default for SecurityPolicy {
    fn default() -> Self {
        Self {
            max_bytes: 10 * 1024 * 1024,
            max_depth: 64,
            max_items: 100_000,
            max_string_bytes: 1024 * 1024,
            max_expanded_nodes: 250_000,
            allow_duplicate_keys: false,
            allow_forward_refs: false,
        }
    }
}

impl SecurityPolicy {
    /// Ensure all numeric resource limits are strictly positive (>= 1).
    pub fn validate(&self) -> CisseResult<()> {
        if self.max_bytes == 0
            || self.max_depth == 0
            || self.max_items == 0
            || self.max_string_bytes == 0
            || self.max_expanded_nodes == 0
        {
            return Err(CisseError::security(
                "All SecurityPolicy numeric limits must be >= 1",
            ));
        }
        Ok(())
    }
}

/// Tracks materialized node count and depth during DAG expansion/projection.
#[derive(Debug)]
pub struct ProjectionBudget {
    policy: SecurityPolicy,
    expanded_nodes: usize,
}

impl ProjectionBudget {
    /// Create a fresh materialization budget bound to `policy`.
    pub fn new(policy: SecurityPolicy) -> Self {
        Self {
            policy,
            expanded_nodes: 0,
        }
    }

    /// Charge one materialized node at `depth` and reject if depth or node limits are exceeded.
    pub fn enter(&mut self, depth: usize) -> CisseResult<()> {
        if depth > self.policy.max_depth {
            return Err(CisseError::security(format!(
                "Expanded nesting depth {depth} exceeds max_depth ({})",
                self.policy.max_depth
            )));
        }
        self.expanded_nodes = self.expanded_nodes.saturating_add(1);
        if self.expanded_nodes > self.policy.max_expanded_nodes {
            return Err(CisseError::security(format!(
                "Materialized expansion exceeded max_expanded_nodes ({})",
                self.policy.max_expanded_nodes
            )));
        }
        Ok(())
    }
}
