from bagel_target import infer_header


def test_simple_header():
    lines = ["name,age,city", "Alice,30,NYC"]
    result = infer_header(lines)
    assert result == ["name", "age", "city"]


def test_trailing_comments():
    lines = ["name,age", "# This is a comment", "Bob,25"]
    result = infer_header(lines)
    assert result == ["name", "age"]


def test_leading_comments():
    lines = ["# Config file", "# Version 1", "x,y,z", "1,2,3"]
    result = infer_header(lines)
    assert result == ["x", "y", "z"]


def test_empty():
    lines = []
    result = infer_header(lines)
    assert result == []
