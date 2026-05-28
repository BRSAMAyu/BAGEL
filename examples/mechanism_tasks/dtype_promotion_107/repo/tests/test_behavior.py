from bagel_target import target

def test_int_addition():
    assert target(3, 4) == 7

def test_string_inputs_parsed():
    assert target('3', '4') == 7
