def handle_request(request):
    """Handle WSGI request assuming body is always bytes."""
    # BUG: Assumes request.body is always bytes, never a file-like stream
    body = request["body"]
    if isinstance(body, bytes):
        content = body
    else:
        content = body  # This fails for file-like objects
    return {"status": 200, "content_length": len(content)}
