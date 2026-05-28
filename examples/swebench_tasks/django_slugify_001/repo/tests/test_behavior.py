from bagel_target import target

def test_simple():
    assert target("Hello World") == "hello-world"

def test_special_chars():
    assert target("Hello, World!") == "hello-world"

def test_multiple_spaces():
    assert target("hello   world") == "hello-world"

def test_leading_trailing():
    assert target("  hello world  ") == "hello-world"

def test_unicode():
    """Unicode letters should be preserved by \w."""
    result = target("café con leche")
    assert "café" in result

def test_empty_string():
    assert target("") == ""

def test_only_special_chars():
    assert target("!@#$%^&*()") == ""
