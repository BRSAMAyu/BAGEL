from bagel_target import target

def test_nonempty_list():
    assert target([1, 2, 3]) == 1

def test_empty_list():
    assert target([]) is None
