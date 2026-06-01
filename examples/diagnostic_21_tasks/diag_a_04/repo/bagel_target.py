def group_values(data, key):
    """Group data by key assuming key is a hashable column name."""
    # BUG: Assumes key is always a hashable column name, not callable
    groups = {}
    for item in data:
        k = item[key]
        groups.setdefault(k, []).append(item)
    return groups
