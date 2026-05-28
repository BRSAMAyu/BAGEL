import re

def target(value):
    """Convert to lowercase, remove non-alpha chars, convert spaces to hyphens."""
    value = str(value).lower().strip()
    value = re.sub(r'[^\w\s-]', '', value)
    value = re.sub(r'[-\s]+', '-', value)
    return value
