import os
from bagel_target import target

def test_config_without_env():
    os.environ.pop("TEST_HOST", None)
    result = target({"host": "localhost", "port": 80}, {})
    assert result == {"host": "localhost", "port": 80}

def test_env_override():
    os.environ["TEST_HOST"] = "example.com"
    result = target({"host": "localhost"}, {"host": "TEST_HOST"})
    assert result["host"] == "example.com"
    del os.environ["TEST_HOST"]

def test_env_with_empty_string():
    """Empty env var should override config."""
    os.environ["TEST_HOST"] = ""
    result = target({"host": "localhost"}, {"host": "TEST_HOST"})
    assert result["host"] == ""
    del os.environ["TEST_HOST"]

def test_missing_env_keeps_default():
    os.environ.pop("TEST_MISSING", None)
    result = target({"host": "localhost"}, {"host": "TEST_MISSING"})
    assert result["host"] == "localhost"
