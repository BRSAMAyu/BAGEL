from bagel_target import target

def test_valid_params():
    errors = target({"a": 1, "b": "hello"}, {int, str})
    assert errors == []

def test_invalid_param():
    errors = target({"a": "wrong"}, {int})
    assert len(errors) == 1
    assert "a" in errors[0]

def test_bool_is_int():
    """bool is a subclass of int and should be accepted when int is allowed."""
    errors = target({"flag": True}, {int})
    assert errors == [], f"bool should be accepted as int: {errors}"

def test_none_not_accepted():
    errors = target({"x": None}, {int, str})
    assert len(errors) == 1

def test_float_not_int():
    errors = target({"x": 1.5}, {int})
    assert len(errors) == 1
