def target(X, ensure_2d=True):
    """Validate input array X."""
    if X is None:
        raise ValueError("X cannot be None")
    if ensure_2d and len(X.shape) != 2:
        raise ValueError(f"Expected 2D array, got {len(X.shape)}D")
    return X
