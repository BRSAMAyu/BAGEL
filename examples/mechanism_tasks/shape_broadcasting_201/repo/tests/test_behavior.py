from bagel_target import target

def test_flat_rows():
    assert target([[1, 2, 3], [4, 5]]) == [6, 9]

def test_nested_rows_with_none():
    assert target([[1, None, 3], [None]]) == [4, 0]

def test_empty_batch():
    assert target([]) == []
