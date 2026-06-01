from bagel_target import split_data


def test_basic_split():
    data = [1, 2, 3, 4, 5]
    result = split_data(data, 3)
    assert 3 in result["left"]
    assert 4 in result["right"]


def test_boundary():
    data = [1, 2, 3]
    result = split_data(data, 2)
    assert result["left_count"] == 2


def test_all_below():
    data = [1, 1, 1]
    result = split_data(data, 5)
    assert len(result["left"]) == 3
    assert len(result["right"]) == 0
