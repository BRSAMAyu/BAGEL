from bagel_target import target

def test_integers():
    assert target([1, 0, 2, 0]) == [1, 3]

def test_floats():
    assert target([1.0, 0.0, 2.0]) == [1]

def test_near_zero():
    """Very small floats should be treated as zero."""
    assert target([1e-15, 1.0, 1e-14]) == [0, 2]

def test_negative_near_zero():
    assert target([-1e-15]) == [0]

def test_no_zeros():
    assert target([1, 2, 3]) == []

def test_empty():
    assert target([]) == []
