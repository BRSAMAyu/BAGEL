def target(routes, path):
    """Match a request path against registered routes."""
    for route in routes:
        if path == route:
            return route
    return None
