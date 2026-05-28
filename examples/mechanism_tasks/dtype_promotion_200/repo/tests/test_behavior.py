from bagel_target import target

def test_int_matrix():
    assert target([[1, 2, 3], [4, 5, 6]]) == [2.0, 5.0]

def test_mixed_dtype():
    assert target([[1.5, 2.5], [3]]) == [2.0, 3.0]

def test_empty_row():
    assert target([[], [1]]) == [0.0, 1.0]
