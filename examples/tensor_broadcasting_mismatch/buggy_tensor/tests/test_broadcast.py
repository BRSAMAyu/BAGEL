from bagel_target import add_broadcast


def test_equal_lengths():
    assert add_broadcast([1, 2], [10, 20]) == [11, 22]


def test_singleton_rhs_broadcasts():
    assert add_broadcast([1, 2, 3], [10]) == [11, 12, 13]
