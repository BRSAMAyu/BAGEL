def infer_header(lines):
    """Infer CSV header row assuming it finds the correct row."""
    # BUG: Assumes header inference always finds the correct row
    # Returns first non-empty line as header
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            return stripped.split(",")
    return []
