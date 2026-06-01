from bagel_target import match_url


def test_exact_match():
    patterns = ["/api/users", "/api/posts"]
    assert match_url(patterns, "/api/users") == "/api/users"


def test_prefix_match():
    patterns = ["/api/*", "/api/users"]
    result = match_url(patterns, "/api/posts")
    assert result is not None


def test_specificity_order():
    patterns = ["/api/*", "/api/users/*"]
    result = match_url(patterns, "/api/users/123")
    assert result == "/api/users/*"


def test_no_match():
    patterns = ["/api/*"]
    assert match_url(patterns, "/web/home") is None
