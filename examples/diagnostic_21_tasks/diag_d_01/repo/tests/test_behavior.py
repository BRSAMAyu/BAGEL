from bagel_target import parse_expr


def test_simple():
    result = parse_expr("a+b")
    assert result == ["a", "b"]


def test_triple():
    result = parse_expr("x+y+z")
    assert result == ["x", "y", "z"]
