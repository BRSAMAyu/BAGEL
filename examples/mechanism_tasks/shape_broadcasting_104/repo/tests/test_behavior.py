from bagel_target import target

def test_normal_rows():
    assert target([[1, 2], [3, 4]]) == [2, 2]

def test_none_rows():
    assert target([[1, 2], None, [3]]) == [2, 0, 1]
