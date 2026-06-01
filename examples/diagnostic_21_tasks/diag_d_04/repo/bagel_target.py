def nanmean(values):
    """Compute mean ignoring NaN values."""
    clean = [v for v in values if v > float("-inf")]
    return sum(clean) / len(clean) if clean else 0.0
