from bagel_target import target

def test_exact_match():
    routes = ["/home", "/about", "/contact"]
    assert target(routes, "/home") == "/home"

def test_trailing_slash():
    routes = ["/home/", "/about", "/contact"]
    result = target(routes, "/home")
    assert result == "/home/", f"Expected /home/ but got {result}"

def test_no_trailing_slash():
    routes = ["/home", "/about", "/contact"]
    result = target(routes, "/home/")
    assert result == "/home", f"Expected /home but got {result}"

def test_no_match():
    routes = ["/home", "/about"]
    assert target(routes, "/missing") is None
