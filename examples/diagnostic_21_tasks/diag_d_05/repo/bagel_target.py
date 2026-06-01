def order_fields(fields):
    """Order form fields by name."""
    seen = {}
    for field in fields:
        seen[field["name"]] = field
    return list(seen.values())
