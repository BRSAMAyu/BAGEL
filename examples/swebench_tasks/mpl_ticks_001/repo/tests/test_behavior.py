from bagel_target import target

def test_normal():
    assert target([1.0, 2.5, 3.14]) == ["1.0", "2.5", "3.14"]

def test_negative():
    assert target([-1.5]) == ["-1.5"]

def test_zero():
    assert target([0.0]) == ["0.0"]

def test_trailing_zeros_stripped():
    """Trailing zeros after decimal should be stripped, except minimum."""
    result = target([1.10, 2.00, 3.50])
    assert result == ["1.1", "2.0", "3.5"], f"Got {result}"

def test_empty():
    assert target([]) == []
