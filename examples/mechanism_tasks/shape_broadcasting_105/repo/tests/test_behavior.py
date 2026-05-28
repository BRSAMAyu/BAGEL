from bagel_target import target

def test_three_element_rows():
    assert target([[1, 2, 3], [4, 5, 6]]) == [6, 15]

def test_short_rows():
    assert target([[1, 2], [3]]) == [3, 3]
