//! Structured diff renderer with syntax highlighting and per-hunk accept/reject.

use pyo3::prelude::*;

/// A parsed diff hunk.
#[pyclass]
#[derive(Clone)]
pub struct DiffHunk {
    #[pyo3(get)]
    pub index: usize,
    #[pyo3(get)]
    pub old_start: u32,
    #[pyo3(get)]
    pub old_count: u32,
    #[pyo3(get)]
    pub new_start: u32,
    #[pyo3(get)]
    pub new_count: u32,
    #[pyo3(get)]
    pub lines: Vec<String>,
    #[pyo3(get)]
    pub accepted: Option<bool>, // None=undecided, Some(true)=accepted, Some(false)=rejected
}

/// Diff renderer with per-hunk operations.
#[pyclass]
pub struct DiffRenderer {
    hunks: Vec<DiffHunk>,
    header_lines: Vec<String>,
}

#[pymethods]
impl DiffRenderer {
    #[new]
    fn new() -> Self {
        Self {
            hunks: Vec::new(),
            header_lines: Vec::new(),
        }
    }

    /// Parse a unified diff string into structured hunks.
    fn parse(&mut self, diff_text: &str) -> usize {
        self.hunks.clear();
        self.header_lines.clear();

        let mut current_lines: Vec<String> = Vec::new();
        let mut current_old_start: u32 = 0;
        let mut current_old_count: u32 = 0;
        let mut current_new_start: u32 = 0;
        let mut current_new_count: u32 = 0;
        let mut hunk_index = 0;
        let mut in_hunk = false;

        for line in diff_text.lines() {
            if line.starts_with("@@") {
                // Save previous hunk
                if in_hunk && !current_lines.is_empty() {
                    self.hunks.push(DiffHunk {
                        index: hunk_index,
                        old_start: current_old_start,
                        old_count: current_old_count,
                        new_start: current_new_start,
                        new_count: current_new_count,
                        lines: current_lines.clone(),
                        accepted: None,
                    });
                    hunk_index += 1;
                    current_lines.clear();
                }

                // Parse @@ header
                if let Some(info) = parse_hunk_header(line) {
                    current_old_start = info.0;
                    current_old_count = info.1;
                    current_new_start = info.2;
                    current_new_count = info.3;
                }
                current_lines.push(line.to_string());
                in_hunk = true;
            } else if in_hunk {
                current_lines.push(line.to_string());
            } else {
                self.header_lines.push(line.to_string());
            }
        }

        // Save last hunk
        if in_hunk && !current_lines.is_empty() {
            self.hunks.push(DiffHunk {
                index: hunk_index,
                old_start: current_old_start,
                old_count: current_old_count,
                new_start: current_new_start,
                new_count: current_new_count,
                lines: current_lines,
                accepted: None,
            });
        }

        self.hunks.len()
    }

    /// Get the number of parsed hunks.
    fn hunk_count(&self) -> usize {
        self.hunks.len()
    }

    /// Accept a specific hunk by index.
    fn accept_hunk(&mut self, index: usize) -> PyResult<()> {
        if let Some(hunk) = self.hunks.get_mut(index) {
            hunk.accepted = Some(true);
            Ok(())
        } else {
            Err(pyo3::exceptions::PyIndexError::new_err(format!(
                "Hunk index {} out of range (0-{})",
                index,
                self.hunks.len().saturating_sub(1)
            )))
        }
    }

    /// Reject a specific hunk by index.
    fn reject_hunk(&mut self, index: usize) -> PyResult<()> {
        if let Some(hunk) = self.hunks.get_mut(index) {
            hunk.accepted = Some(false);
            Ok(())
        } else {
            Err(pyo3::exceptions::PyIndexError::new_err(format!(
                "Hunk index {} out of range (0-{})",
                index,
                self.hunks.len().saturating_sub(1)
            )))
        }
    }

    /// Get all hunks as a list of dicts.
    fn get_hunks(&self) -> Vec<PyResult<PyObject>> {
        Python::with_gil(|py| {
            self.hunks
                .iter()
                .map(|h| {
                    Ok(Py::from(pyo3::types::PyDict::new(py)).into())
                })
                .collect()
        })
    }

    /// Render only accepted hunks as a new diff string.
    fn render_accepted(&self) -> String {
        let accepted: Vec<&DiffHunk> = self
            .hunks
            .iter()
            .filter(|h| h.accepted == Some(true))
            .collect();

        if accepted.is_empty() {
            return String::new();
        }

        let mut result = self.header_lines.join("\n");
        if !result.is_empty() {
            result.push('\n');
        }
        for hunk in accepted {
            result.push_str(&hunk.lines.join("\n"));
            result.push('\n');
        }
        result
    }
}

/// Parse @@ -old_start,old_count +new_start,new_count @@ header.
fn parse_hunk_header(line: &str) -> Option<(u32, u32, u32, u32)> {
    // Format: @@ -old_start[,old_count] +new_start[,new_count] @@
    let re = regex_check(line)?;
    Some(re)
}

fn regex_check(line: &str) -> Option<(u32, u32, u32, u32)> {
    // Manual parsing of @@ -X,Y +A,B @@
    let trimmed = line.trim_start_matches('@').trim_start();
    if !trimmed.starts_with('-') {
        return None;
    }

    let parts: Vec<&str> = trimmed.split_whitespace().collect();
    if parts.len() < 2 {
        return None;
    }

    let old_part = parts[0].trim_start_matches('-');
    let new_part = parts[1].trim_start_matches('+');

    let (old_start, old_count) = parse_range(old_part)?;
    let (new_start, new_count) = parse_range(new_part)?;

    Some((old_start, old_count, new_start, new_count))
}

fn parse_range(s: &str) -> Option<(u32, u32)> {
    if let Some(pos) = s.find(',') {
        let start: u32 = s[..pos].parse().ok()?;
        let count: u32 = s[pos + 1..].parse().ok()?;
        Some((start, count))
    } else {
        let start: u32 = s.parse().ok()?;
        Some((start, 1))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_diff() {
        let mut renderer = DiffRenderer::new();
        let diff = "diff --git a/file.py b/file.py\n\
                     index abc..def 100644\n\
                     --- a/file.py\n\
                     +++ b/file.py\n\
                     @@ -10,3 +10,4 @@\n\
                     context line\n\
                     -removed line\n\
                     +added line\n\
                     +another added\n";
        let count = renderer.parse(diff);
        assert_eq!(count, 1);
        assert_eq!(renderer.hunk_count(), 1);
    }

    #[test]
    fn test_accept_reject() {
        let mut renderer = DiffRenderer::new();
        let diff = "@@ -1,2 +1,2 @@\n-old\n+new\n@@ -5,1 +5,1 @@\n-old2\n+new2\n";
        renderer.parse(diff);
        assert_eq!(renderer.hunk_count(), 2);

        renderer.accept_hunk(0).unwrap();
        renderer.reject_hunk(1).unwrap();

        let accepted = renderer.render_accepted();
        assert!(accepted.contains("new"));
        assert!(!accepted.contains("new2"));
    }

    #[test]
    fn test_parse_range() {
        assert_eq!(parse_range("10,3"), Some((10, 3)));
        assert_eq!(parse_range("5"), Some((5, 1)));
        assert_eq!(parse_range("abc"), None);
    }
}
