def target(items, key=None):
    """Return count of distinct items, optionally using a key function."""
    seen = []
    for item in items:
        k = key(item) if key else item
        if k not in seen:
            seen.append(k)
    return len(seen)
