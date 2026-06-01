def format_log_ticks(values):
    """Format tick labels for log scale, assuming no negatives."""
    # BUG: Assumes log scale handles negatives gracefully
    import math
    return [f"{math.log10(abs(v)):.1f}" if v != 0 else "0" for v in values]
