from bagel_target import order_fields


def test_unique_names():
    fields = [{"name": "email"}, {"name": "password"}]
    result = order_fields(fields)
    assert len(result) == 2


def test_duplicate_names():
    fields = [{"name": "choice"}, {"name": "choice"}, {"name": "choice"}]
    result = order_fields(fields)
    assert len(result) == 3


def test_preserves_order():
    fields = [{"name": "z"}, {"name": "a"}, {"name": "m"}]
    result = order_fields(fields)
    assert [f["name"] for f in result] == ["z", "a", "m"]
