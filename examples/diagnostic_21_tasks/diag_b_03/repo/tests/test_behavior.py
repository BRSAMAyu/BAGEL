from bagel_target import array_arithmetic


def test_numeric_array():
    assert array_arithmetic([1, 2, 3]) == [2, 4, 6]


def test_float_array():
    assert array_arithmetic([1.5, 2.5]) == [3.0, 5.0]


def test_mixed_object_array():
    result = array_arithmetic([1, "hello", 3])
    assert result[0] == 2
    assert result[1] == "hellohello"
    assert result[2] == 6


def test_string_array():
    result = array_arithmetic(["a", "bb"])
    assert result == ["aa", "bbbb"]
