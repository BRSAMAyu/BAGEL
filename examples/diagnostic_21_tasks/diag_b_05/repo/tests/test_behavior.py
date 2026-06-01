from bagel_target import simplify_expr


def test_basic_identity():
    assert simplify_expr("sin(x)**2 + cos(x)**2") == "1"


def test_zero_difference():
    assert simplify_expr("x**2 - x**2") == "0"


def test_idempotent():
    expr = "sin(x)**2 + cos(x)**2"
    first = simplify_expr(expr)
    second = simplify_expr(first)
    assert first == second


def test_passthrough():
    assert simplify_expr("x + y") == "x + y"
