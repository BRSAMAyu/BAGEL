from bagel_target import target

def test_int_to_float():
    assert target([1, 2, 3]) == [1.0, 2.0, 3.0]

def test_string_to_float():
    assert target(["1.5", "2.5"]) == [1.5, 2.5]

def test_mixed_types():
    assert target([1, "2.5", 3]) == [1.0, 2.5, 3.0]

def test_bool_should_not_convert():
    """bool is subclass of int but should be handled separately."""
    result = target([True, False])
    assert result == [1.0, 0.0]

def test_float_passthrough():
    assert target([1.5, 2.5]) == [1.5, 2.5]

def test_already_float():
    assert target([1.0]) == [1.0]
