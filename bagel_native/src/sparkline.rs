//! Braille-dot sparkline renderer for time-series data visualization.
//! Used for token usage history, cost trends, entropy curves.

use crate::animation::sparkline;
use pyo3::prelude::*;

/// Python-accessible sparkline generator.
#[pyclass]
pub struct SparklineRenderer;

#[pymethods]
impl SparklineRenderer {
    #[new]
    fn new() -> Self { Self }

    /// Render a sparkline from a list of f64 values.
    fn render(&self, values: Vec<f64>, width: Option<usize>) -> String {
        let w = width.unwrap_or(20);
        sparkline(&values, w)
    }

    /// Render a horizontal bar chart using block elements.
    fn bar_chart(&self, values: Vec<f64>, max_width: usize) -> String {
        if values.is_empty() {
            return String::new();
        }
        let max = values.iter().cloned().fold(f64::NEG_INFINITY, f64::max).max(0.001);
        values
            .iter()
            .map(|v| {
                let filled = ((v / max) * max_width as f64).clamp(0.0, max_width as f64) as usize;
                "█".repeat(filled)
            })
            .collect::<Vec<_>>()
            .join("\n")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_sparkline_renderer() {
        let r = SparklineRenderer::new();
        let values = vec![0.0, 0.25, 0.5, 0.75, 1.0];
        let result = r.render(values, Some(10));
        assert!(!result.is_empty());
    }

    #[test]
    fn test_bar_chart() {
        let r = SparklineRenderer::new();
        let values = vec![1.0, 2.0, 3.0];
        let result = r.bar_chart(values, 10);
        assert!(result.contains('█'));
    }
}
