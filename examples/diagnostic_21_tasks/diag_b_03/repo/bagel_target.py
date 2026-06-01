def array_arithmetic(arr):
    """Perform arithmetic on array assuming uniform dtype support."""
    # BUG: Assumes all dtypes support arithmetic uniformly
    result = [x * 2 for x in arr]
    return result
