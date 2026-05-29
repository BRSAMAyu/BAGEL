from bagel_target import target


def test_float_percentages():
    assert target([1.0, 3.0]) == [25.0, 75.0]


def test_integer_inputs_preserve_fractional_percentages():
    assert target([1, 2, 3]) == [16.666666666666664, 33.33333333333333, 50.0]


def test_zero_total_is_stable():
    assert target([0, 0]) == [0.0, 0.0]
