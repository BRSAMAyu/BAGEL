from bagel_target import format_log_ticks


def test_positive_values():
    result = format_log_ticks([1, 10, 100])
    assert result == ["0.0", "1.0", "2.0"]


def test_zero_value():
    result = format_log_ticks([0])
    assert result[0] == "NaN"


def test_negative_values():
    result = format_log_ticks([-1, -10])
    assert all(r == "NaN" for r in result)


def test_mixed_values():
    result = format_log_ticks([1, 0, -1, 100])
    assert result[0] == "0.0"
    assert result[1] == "NaN"
    assert result[2] == "NaN"
    assert result[3] == "2.0"
