def target(date_strings):
    """Parse a list of ISO datetime strings. Return list of parsed dicts."""
    result = []
    for s in date_strings:
        parts = s.split("T")
        date_part = parts[0]
        time_part = parts[1] if len(parts) > 1 else "00:00"
        result.append({"date": date_part, "time": time_part})
    return result
