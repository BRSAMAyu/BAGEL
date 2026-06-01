from bagel_target import group_values


def test_string_key():
    data = [{"cat": "a", "val": 1}, {"cat": "b", "val": 2}, {"cat": "a", "val": 3}]
    result = group_values(data, "cat")
    assert len(result["a"]) == 2
    assert len(result["b"]) == 1


def test_callable_key():
    data = [{"val": -1}, {"val": 5}, {"val": -3}, {"val": 7}]
    result = group_values(data, lambda x: x["val"] > 0)
    assert len(result[True]) == 2
    assert len(result[False]) == 2


def test_numeric_key():
    data = [{"id": 1, "v": "a"}, {"id": 1, "v": "b"}, {"id": 2, "v": "c"}]
    result = group_values(data, "id")
    assert len(result[1]) == 2
