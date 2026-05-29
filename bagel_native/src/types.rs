//! Shared PyO3-compatible types for cross-module data passing.

use pyo3::prelude::*;

/// A single belief data point for dashboard rendering.
#[pyclass]
#[derive(Clone)]
pub struct PyBeliefData {
    #[pyo3(get)]
    pub belief_id: String,
    #[pyo3(get)]
    pub lifecycle_state: String,
    #[pyo3(get)]
    pub claim: String,
    #[pyo3(get)]
    pub belief_type: String,
    #[pyo3(get)]
    pub risk_level: String,
}

/// A single evidence matrix cell.
#[pyclass]
#[derive(Clone)]
pub struct PyEvidenceCell {
    #[pyo3(get)]
    pub belief_id: String,
    #[pyo3(get)]
    pub contradiction: f64,
    #[pyo3(get)]
    pub survival: f64,
    #[pyo3(get)]
    pub net: f64,
    #[pyo3(get)]
    pub status: String,
}

/// Terminal event from user input.
#[pyclass]
#[derive(Clone)]
pub struct PyEvent {
    #[pyo3(get)]
    pub event_type: String, // "key", "resize", "mouse"
    #[pyo3(get)]
    pub data: String,       // key name, dimensions, etc.
}

/// Context budget snapshot.
#[pyclass]
#[derive(Clone)]
pub struct PyContextSnapshot {
    #[pyo3(get)]
    pub total_budget: u64,
    #[pyo3(get)]
    pub l1_used: u64,
    #[pyo3(get)]
    pub l2_used: u64,
    #[pyo3(get)]
    pub l3_used: u64,
    #[pyo3(get)]
    pub remaining: u64,
}
