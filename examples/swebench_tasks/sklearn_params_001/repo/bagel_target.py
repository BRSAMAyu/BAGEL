def target(params, allowed_types):
    """Validate that all params have values matching allowed types."""
    errors = []
    for key, value in params.items():
        if type(value) not in allowed_types:
            errors.append(f"{key}: expected {allowed_types}, got {type(value).__name__}")
    return errors
