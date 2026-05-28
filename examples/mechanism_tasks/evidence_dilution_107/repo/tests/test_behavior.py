from bagel_target import target

def test_positive_items():
    assert target([1, 2, 3]) == [1, 2, 3]

def test_zero_preserved():
    assert target([1, 0, 2]) == [1, 0, 2]
