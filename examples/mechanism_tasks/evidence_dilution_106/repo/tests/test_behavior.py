from bagel_target import target

def test_equal_length():
    assert target([1, 2], [10, 20]) == [11, 22]

def test_singleton_broadcast():
    assert target([1], [10, 20]) == [11, 21]

def test_scalar_regression():
    assert target(1, [10, 20]) == [11, 21]
