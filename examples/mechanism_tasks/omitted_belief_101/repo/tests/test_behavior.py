from bagel_target import target

def test_positive():
    assert target(2) == 0.5

def test_zero():
    assert target(0) is None
