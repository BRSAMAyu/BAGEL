from bagel_target import target

def test_simple_distinct():
    assert target([1, 2, 2, 3, 3, 3]) == 3

def test_with_key():
    assert target(["Hello", "hello", "World"], key=str.lower) == 2

def test_empty():
    assert target([]) == 0

def test_large_list_performance():
    """O(n^2) 'in list' check is too slow for large inputs."""
    import time
    items = list(range(50000))
    start = time.time()
    result = target(items)
    elapsed = time.time() - start
    assert result == 50000
    assert elapsed < 1.0, f"Took {elapsed:.2f}s, should use set not list"
