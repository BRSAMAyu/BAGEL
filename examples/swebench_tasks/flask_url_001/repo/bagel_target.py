def target(endpoint, **values):
    """Build a URL for the given endpoint with query parameters."""
    url = "/" + endpoint
    if values:
        params = "&".join(f"{k}={v}" for k, v in values.items())
        url = url + "?" + params
    return url
