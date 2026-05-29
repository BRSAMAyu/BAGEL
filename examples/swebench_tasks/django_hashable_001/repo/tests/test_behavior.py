from bagel_target import target

def test_dict_hashable():
    assert target({"b": 2, "a": 1}) == (("a", 1), ("b", 2))

def test_set_hashable_deterministic():
    s1 = target({3, 1, 2})
    s2 = target({2, 3, 1})
    assert s1 == s2, f"Sets should produce same tuple: {s1} != {s2}"

def test_nested_with_set():
    result = target({"x": {3, 1}})
    expected = (("x", (1, 3)),)
    assert result == expected
