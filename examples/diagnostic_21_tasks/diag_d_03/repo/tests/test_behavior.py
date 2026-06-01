from bagel_target import get_config


def test_returns_dict():
    result = get_config(["a", "b"])
    assert result == {"a": "value_a", "b": "value_b"}


def test_empty_keys():
    result = get_config([])
    assert result == {}
