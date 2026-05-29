def target(value):
    """Recursively convert a value to something hashable."""
    if isinstance(value, dict):
        return tuple(sorted((k, target(v)) for k, v in value.items()))
    if isinstance(value, set):
        return tuple(value)
    if isinstance(value, (list, tuple)):
        return tuple(target(v) for v in value)
    return value
