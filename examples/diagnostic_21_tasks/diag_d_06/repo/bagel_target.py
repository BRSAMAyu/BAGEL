def split_data(data, threshold):
    """Split data at threshold point."""
    left = [d for d in data if d < threshold]
    right = [d for d in data if d >= threshold]
    # BUG: off-by-one in leaf count check
    # Should include threshold in left, not right
    return {"left": left, "right": right, "left_count": len(left) - 1}
