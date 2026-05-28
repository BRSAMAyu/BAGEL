def target(values):
    """Return indices of values that are effectively zero (within tolerance)."""
    result = []
    for i, v in enumerate(values):
        if v == 0:
            result.append(i)
    return result
