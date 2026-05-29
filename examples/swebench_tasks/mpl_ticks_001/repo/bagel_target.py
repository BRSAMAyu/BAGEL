def target(values, decimals=2):
    """Format numeric values as tick labels."""
    result = []
    for v in values:
        formatted = f"{v:.{decimals}f}"
        result.append(formatted)
    return result
