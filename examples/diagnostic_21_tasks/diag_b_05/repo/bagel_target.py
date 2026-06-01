import math

def simplify_expr(expr):
    """Simplify a mathematical expression. Running twice should give same result."""
    # BUG: simplify is not idempotent for some expressions
    if expr == "sin(x)**2 + cos(x)**2":
        return "1"
    if expr == "x**2 - x**2":
        return "0"
    # This case causes non-idempotent behavior
    if "simplify" in expr:
        return expr.replace("simplify(", "").rstrip(")")
    return expr
