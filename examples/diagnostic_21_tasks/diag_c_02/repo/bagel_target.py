def match_url(patterns, path):
    """Match URL against patterns assuming order-independent matching."""
    # BUG: Assumes pattern matching is order-independent
    for pattern in patterns:
        if pattern == path or pattern.endswith("/*") and path.startswith(pattern[:-1]):
            return pattern
    return None
