from bagel_target import target

def test_simple_endpoint():
    assert target("home") == "/home"

def test_with_params():
    assert target("search", q="hello") == "/search?q=hello"

def test_multiple_params():
    result = target("search", q="hello", page="2")
    assert "q=hello" in result
    assert "page=2" in result
    assert result.startswith("/search?")

def test_empty_values():
    result = target("home")
    assert "?" not in result

def test_none_value():
    """None values should be skipped."""
    result = target("search", q="test", page=None)
    assert "q=test" in result
    assert "page=None" not in result
    assert result == "/search?q=test"
