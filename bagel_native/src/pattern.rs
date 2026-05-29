//! High-speed glob/regex pattern matching for permission checks.

use std::path::Path;
use pyo3::prelude::*;

/// A single permission rule: tool name pattern + file path pattern + action.
#[pyclass]
#[derive(Clone)]
pub struct PermissionRule {
    #[pyo3(get, set)]
    pub tool: String,
    #[pyo3(get, set)]
    pub pattern: String,
    #[pyo3(get, set)]
    pub action: String, // "allow", "deny", "ask", "shadow"
}

#[pymethods]
impl PermissionRule {
    #[new]
    #[pyo3(signature = (tool="*".into(), pattern="**".into(), action="ask".into()))]
    fn new(tool: String, pattern: String, action: String) -> Self {
        Self { tool, pattern, action }
    }
}

/// Fast pattern matcher for permission verification.
#[pyclass]
pub struct PatternMatcher {
    rules: Vec<PermissionRule>,
}

#[pymethods]
impl PatternMatcher {
    #[new]
    fn new(rules: Vec<PermissionRule>) -> Self {
        Self { rules }
    }

    /// Check if a tool+path combination is allowed.
    /// Returns "allow", "deny", "ask", or "shadow".
    fn verify(&self, tool: &str, path: &str) -> String {
        for rule in &self.rules {
            if self._tool_matches(&rule.tool, tool) && self._path_matches(&rule.pattern, path) {
                return rule.action.clone();
            }
        }
        "ask".to_string() // default: ask user
    }
}

impl PatternMatcher {
    fn _tool_matches(&self, pattern: &str, tool: &str) -> bool {
        if pattern == "*" || pattern == "**" {
            return true;
        }
        // Simple glob: exact match or wildcard
        if pattern.contains('*') {
            let parts: Vec<&str> = pattern.split('*').collect();
            if parts.len() == 2 {
                let prefix = parts[0];
                let suffix = parts[1];
                return tool.starts_with(prefix) && tool.ends_with(suffix);
            }
        }
        pattern == tool
    }

    fn _path_matches(&self, pattern: &str, path: &str) -> bool {
        if pattern == "**" || pattern == "*" {
            return true;
        }
        // Use Path to normalize, then do simple glob matching
        let path_norm = Path::new(path);
        let path_str = path_norm.to_string_lossy();

        if pattern.starts_with("git_root/") {
            // Strip git_root/ prefix and match relative
            let rel_pattern = &pattern[10..];
            return glob_match(rel_pattern, &path_str);
        }

        glob_match(pattern, &path_str)
    }
}

/// Simple glob matching: supports *, **, and ? wildcards.
fn glob_match(pattern: &str, text: &str) -> bool {
    if pattern == "**" || pattern == "*" {
        return true;
    }
    // Handle ** as "any number of path segments"
    if pattern.contains("**") {
        let segments: Vec<&str> = pattern.split("**").collect();
        let mut text_remaining = text;
        for (i, seg) in segments.iter().enumerate() {
            if seg.is_empty() {
                continue;
            }
            if let Some(pos) = text_remaining.find(seg) {
                text_remaining = &text_remaining[pos + seg.len()..];
            } else if i == 0 && text_remaining.starts_with(seg) {
                text_remaining = &text_remaining[seg.len()..];
            } else {
                return false;
            }
        }
        return true;
    }
    // Handle simple * wildcard (single segment)
    if pattern.contains('*') {
        let parts: Vec<&str> = pattern.split('*').collect();
        if parts.len() == 2 {
            return text.starts_with(parts[0]) && text.ends_with(parts[1]);
        }
    }
    pattern == text
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_exact_match() {
        assert!(glob_match("foo.py", "foo.py"));
        assert!(!glob_match("foo.py", "bar.py"));
    }

    #[test]
    fn test_wildcard_match() {
        assert!(glob_match("*.py", "foo.py"));
        assert!(!glob_match("*.py", "foo.txt"));
        assert!(glob_match("src/*", "src/main.py"));
    }

    #[test]
    fn test_double_star() {
        assert!(glob_match("**", "anything"));
        assert!(glob_match("src/**/*.py", "src/sub/mod.py"));
    }

    #[test]
    fn test_pattern_matcher() {
        let rules = vec![
            PermissionRule { tool: "view".into(), pattern: "**".into(), action: "allow".into() },
            PermissionRule { tool: "str_replace".into(), pattern: "**".into(), action: "shadow".into() },
            PermissionRule { tool: "run_command".into(), pattern: "**".into(), action: "ask".into() },
        ];
        let matcher = PatternMatcher::new(rules);
        assert_eq!(matcher.verify("view", "src/main.py"), "allow");
        assert_eq!(matcher.verify("str_replace", "src/main.py"), "shadow");
        assert_eq!(matcher.verify("run_command", "src/main.py"), "ask");
        assert_eq!(matcher.verify("unknown_tool", "src/main.py"), "ask");
    }
}
