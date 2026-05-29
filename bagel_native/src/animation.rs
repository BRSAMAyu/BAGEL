//! Animation math extracted from ratty (pure functions, zero GPU dependencies).
//!
//! Source: /Users/a/code/ratty/src/scene/mobius.rs + systems.rs
//! All functions are pure computation with no terminal I/O.

use std::f32::consts::TAU;

/// Smooth hermite interpolation (ratty mobius.rs).
pub fn ease_in_out(t: f32) -> f32 {
    t * t * (3.0 - 2.0 * t)
}

/// Sinusoidal pulse for status indicators.
pub fn pulse_alpha(elapsed_ms: u64, period_ms: u64) -> f32 {
    let period = period_ms.max(1) as f32;
    let t = (elapsed_ms as f32 % period) / period;
    0.5 + 0.5 * (t * TAU).sin()
}

/// Braille-dot spinner frames. Returns the character for the given elapsed time.
pub fn spinner_frame(elapsed_ms: u64, variant: &str) -> String {
    match variant {
        "dots" => {
            let frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
            let idx = ((elapsed_ms / 80) as usize) % frames.len();
            frames[idx].to_string()
        }
        "line" => {
            let frames = ["-", "\\", "|", "/"];
            let idx = ((elapsed_ms / 120) as usize) % frames.len();
            frames[idx].to_string()
        }
        "arc" => {
            let frames = ["◜", "◠", "◝", "◞", "◡", "◟"];
            let idx = ((elapsed_ms / 100) as usize) % frames.len();
            frames[idx].to_string()
        }
        "pulse" => {
            let alpha = pulse_alpha(elapsed_ms, 1000);
            let size = (alpha * 3.0) as usize;
            let chars = ["○", "◐", "◑", "●"];
            chars[size.min(3)].to_string()
        }
        _ => spinner_frame(elapsed_ms, "dots"),
    }
}

/// Filled progress bar using Unicode block elements.
pub fn progress_bar(fraction: f32, width: u32, style: &str) -> String {
    let w = width.max(1) as usize;
    let filled = ((fraction.clamp(0.0, 1.0)) * w as f32) as usize;
    let empty = w - filled;

    match style {
        "filled" => {
            let bar: String = "█".repeat(filled) + &"░".repeat(empty);
            format!("[{}]", bar)
        }
        "smooth" => {
            let mut bar = "█".repeat(filled);
            let remainder = (fraction.clamp(0.0, 1.0) * w as f32) - filled as f32;
            let partial = match (remainder * 8.0) as usize {
                0 => " ",
                1 => "▏",
                2 => "▎",
                3 => "▍",
                4 => "▌",
                5 => "▋",
                6 => "▊",
                7 => "▉",
                _ => "█",
            };
            bar.push_str(partial);
            let remaining = w.saturating_sub(filled + 1);
            bar.push_str(&" ".repeat(remaining));
            format!("[{}]", bar)
        }
        "minimal" => {
            let bar: String = "=".repeat(filled) + if empty > 0 { ">" } else { "" }
                + &" ".repeat(empty.saturating_sub(1));
            format!("[{}]", bar)
        }
        _ => progress_bar(fraction, width as u32, "filled"),
    }
}

/// Braille sparkline for time-series data (token usage, cost, etc).
pub fn sparkline(values: &[f64], width: usize) -> String {
    if values.is_empty() || width == 0 {
        return String::new();
    }

    let max = values.iter().cloned().fold(f64::NEG_INFINITY, f64::max).max(0.001);
    let min = values.iter().cloned().fold(f64::INFINITY, f64::min);
    let range = (max - min).max(0.001);

    // Each braille character encodes 2 data points (top half + bottom half)
    let chars_needed = (width + 1) / 2;
    let step = values.len() as f64 / chars_needed as f64;

    let mut result = String::new();
    for i in 0..chars_needed {
        let idx1 = ((i as f64) * step) as usize;
        let idx2 = (((i as f64) + 0.5) * step) as usize;
        let v1 = values.get(idx1.min(values.len() - 1)).copied().unwrap_or(0.0);
        let v2 = values.get(idx2.min(values.len() - 1)).copied().unwrap_or(0.0);

        let top = ((v1 - min) / range * 3.0).clamp(0.0, 3.0) as u8;
        let bot = ((v2 - min) / range * 3.0).clamp(0.0, 3.0) as u8;

        // Braille dots: base U+2800, bits: column-major
        // Top row: dots 1,2,3 (bits 0,1,2), Bottom row: dots 4,5,6 (bits 3,4,5)
        let offset = top | (bot << 3);
        result.push(char::from_u32(0x2800 + offset as u32).unwrap_or(' '));
    }
    result
}

/// Warp ripple effect from ratty systems.rs (adapted for progress visualization).
/// Returns a value in [-1, 1] representing the warp displacement.
pub fn warp_displacement(local_x: f32, local_y: f32, warp_amount: f32, elapsed_secs: f32) -> f32 {
    if warp_amount <= 0.0 {
        return 0.0;
    }
    let pulse = warp_amount * (0.96 + 0.04 * (elapsed_secs * 2.2).sin());
    let radius = (local_x * local_x + local_y * local_y).sqrt();
    let core = (-radius * 9.0).exp();
    let ring = (-(radius - 0.22).powi(2) * 18.0).exp();
    -(core * 360.0 + ring * 72.0) * pulse / 432.0 // normalize to roughly [-1, 1]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ease_in_out() {
        assert!((ease_in_out(0.0) - 0.0).abs() < 0.001);
        assert!((ease_in_out(0.5) - 0.5).abs() < 0.001);
        assert!((ease_in_out(1.0) - 1.0).abs() < 0.001);
    }

    #[test]
    fn test_pulse_alpha() {
        let v = pulse_alpha(0, 1000);
        assert!(v >= 0.0 && v <= 1.0);
        let v2 = pulse_alpha(500, 1000);
        assert!(v2 >= 0.0 && v2 <= 1.0);
    }

    #[test]
    fn test_spinner_frame() {
        let f = spinner_frame(0, "dots");
        assert!(!f.is_empty());
        let f2 = spinner_frame(0, "unknown");
        assert!(!f2.is_empty());
    }

    #[test]
    fn test_progress_bar() {
        let bar = progress_bar(0.5, 10, "filled");
        assert!(bar.contains('█'));
        assert!(bar.contains('░'));
        let bar2 = progress_bar(0.5, 10, "smooth");
        assert!(!bar2.is_empty());
        let bar3 = progress_bar(0.5, 10, "minimal");
        assert!(bar3.contains('='));
    }

    #[test]
    fn test_sparkline() {
        let values = vec![0.0, 0.5, 1.0, 0.5, 0.0];
        let spark = sparkline(&values, 10);
        assert!(!spark.is_empty());
    }

    #[test]
    fn test_warp_displacement() {
        let w = warp_displacement(0.0, 0.0, 0.0, 0.0);
        assert!(w.abs() < 0.001);
        let w2 = warp_displacement(0.5, 0.5, 1.0, 1.0);
        assert!(w2.abs() <= 1.0);
    }
}
