def register_route(blueprint_name, view_func, endpoints):
    """Register view function assuming unique names across blueprints."""
    # BUG: Assumes view function names are unique across blueprints
    endpoint = view_func.__name__
    endpoints[endpoint] = view_func
    return endpoints
