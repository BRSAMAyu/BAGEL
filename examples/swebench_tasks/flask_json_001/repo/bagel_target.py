def target(data, status=200):
    """Create a JSON response tuple (body, status, headers)."""
    import json
    body = json.dumps(data)
    headers = {"Content-Type": "text/html"}
    return (body, status, headers)
