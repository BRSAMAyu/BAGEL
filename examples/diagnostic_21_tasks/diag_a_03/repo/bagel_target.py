def scatter_plot(x_data, y_data, labels=None):
    """Create scatter plot data assuming 1D arrays."""
    # BUG: Assumes x and y are always 1D
    n = len(x_data)
    points = [{"x": float(x_data[i]), "y": float(y_data[i])} for i in range(n)]
    return {"type": "scatter", "points": points}
