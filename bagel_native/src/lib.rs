//! BAGEL-Coder native rendering core.
//!
//! Lightweight Rust extension for terminal rendering, animation, and pattern matching.
//! Inspired by ratty's animation math but without Bevy/wgpu dependencies.
//! Target binary size: 2-5MB.

use pyo3::prelude::*;

mod animation;
mod diff_view;
mod pattern;
mod sparkline;
mod types;

use animation::{ease_in_out, pulse_alpha, progress_bar, spinner_frame, sparkline as calc_sparkline};
use diff_view::DiffRenderer;
use pattern::{PatternMatcher, PermissionRule};
use sparkline::SparklineRenderer;

/// Pure-computation animation engine (no terminal I/O).
#[pyclass]
pub struct AnimationEngine;

#[pymethods]
impl AnimationEngine {
    #[new]
    fn new() -> Self { Self }

    fn ease_in_out(&self, t: f32) -> f32 {
        ease_in_out(t)
    }

    fn spinner_frame(&self, elapsed_ms: u64, variant: &str) -> String {
        spinner_frame(elapsed_ms, variant)
    }

    fn progress_bar(&self, fraction: f32, width: u32, style: &str) -> String {
        progress_bar(fraction, width, style)
    }

    fn pulse_alpha(&self, elapsed_ms: u64, period_ms: u64) -> f32 {
        pulse_alpha(elapsed_ms, period_ms)
    }

    fn sparkline(&self, values: Vec<f64>, width: usize) -> String {
        calc_sparkline(&values, width)
    }
}

/// BAGEL native module entry point.
#[pymodule]
fn bagel_native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<AnimationEngine>()?;
    m.add_class::<DiffRenderer>()?;
    m.add_class::<PatternMatcher>()?;
    m.add_class::<PermissionRule>()?;
    m.add_class::<SparklineRenderer>()?;
    m.add_class::<types::PyBeliefData>()?;
    m.add_class::<types::PyEvidenceCell>()?;
    m.add_class::<types::PyEvent>()?;
    m.add_class::<types::PyContextSnapshot>()?;
    Ok(())
}
