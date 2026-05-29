from bagel_target import target


def test_normal_rows():
    assert target([[1, 2], [3, 4]]) == [3, 7]


def test_singleton_and_empty_rows():
    assert target([[5], [], [2, 8]]) == [5, 0, 10]
