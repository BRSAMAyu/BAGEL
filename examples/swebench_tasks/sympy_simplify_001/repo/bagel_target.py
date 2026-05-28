def target(values):
    """Normalize a list of numeric values to float."""
    result = []
    for v in values:
        if isinstance(v, int):
            result.append(float(v))
        elif isinstance(v, str):
            result.append(float(v))
        else:
            result.append(v)
    return result
