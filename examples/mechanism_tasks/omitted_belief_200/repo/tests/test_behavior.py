from bagel_target import target

def test_valid_call():
    assert target(lambda x: x * 2, 5) == 10

def test_wrong_arity():
    assert target(lambda x: x * 2, 5, 3) is None

def test_exception_in_fn():
    assert target(lambda: 1/0) is None
