from bagel_target import match_cookie_domain


def test_exact_match():
    assert match_cookie_domain("example.com", "example.com") is True


def test_subdomain_match():
    assert match_cookie_domain("example.com", "sub.example.com") is True


def test_parent_domain_no_leak():
    assert match_cookie_domain("sub.example.com", "example.com") is False


def test_unrelated_domain():
    assert match_cookie_domain("evil.com", "example.com") is False


def test_dotted_prefix():
    assert match_cookie_domain(".example.com", "sub.example.com") is True
