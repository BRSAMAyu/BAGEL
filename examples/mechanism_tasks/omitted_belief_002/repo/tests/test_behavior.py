from bagel_target import target


def test_first_name_normalized():
    assert target([{"name": " Alice "}]) == "alice"


def test_empty_and_missing_schema():
    assert target([]) is None
    assert target([{"id": 1}]) is None
