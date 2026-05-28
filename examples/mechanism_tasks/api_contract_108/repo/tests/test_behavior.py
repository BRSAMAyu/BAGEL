from bagel_target import target

def test_int_value():
    assert target(5) == 10

def test_float_value():
    assert target(3.5) == 7.0

def test_string_value():
    assert target('7') == 14
