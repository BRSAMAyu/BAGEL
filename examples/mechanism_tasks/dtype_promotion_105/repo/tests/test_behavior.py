from bagel_target import target

def test_float_division():
    assert target(7, 2) == 3.5

def test_int_inputs_give_float():
    assert target(1, 3) == 1/3
